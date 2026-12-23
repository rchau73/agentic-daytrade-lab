"""Stable rank-1 walls (#249): who holds the rank, and when a challenger may take it.

Today's walls (`gexlevels.walls`, #104) rank each side's strikes by gamma exposure every minute.
On a 0DTE, gamma near the money moves with every tick of the price while open interest barely
moves, so two strikes with similar GEX swap places minute by minute (most switches go straight
back). This module keeps a **holder** per side and lets a challenger take the rank only under a
rule (`StableRule`), alone or combined:

1. **Hysteresis** (`hysteresis_pct`): the challenger's score must exceed the holder's by x %.
2. **A minimum time held** (`min_hold_min`): the challenger must lead (and pass the hysteresis)
   for N consecutive minutes; it takes the rank at the N-th.
3. **Smoothing** (`ema_min`): the score is an EMA of each strike's GEX (N-minute span).
4. **An OI floor** (`oi_floor_pct`): a strike with less than y % of its side's 0DTE open interest
   is not a wall.
5. **OI ranking** (`rank_by="oi"`): the score is the open interest (the baseline before #104).
6. **A crossing buffer** (`cross_buffer_pct`, added by the study): the holder stays the wall while
   the price is past it by at most b % (a call wall a little below the price, a put wall a little
   above), so a price that sits on a strike does not swap the wall to the next strike and back.
   Its score is this minute's when the caller passes it, else the last one seen.

Otherwise the rules never hold a wall that is no longer one: when the holder leaves the
candidates (the price crossed it, it fell under the OI floor, or it is not in the list any more)
the best candidate takes the rank at once. **The expiry roll** (08:00 UTC, the chain becomes
the next day's): a new expiry resets the side, and the new chain's leader takes the rank at once,
with no hysteresis, hold, smoothing or buffer carried across the roll.

Pure: no clock, no I/O. The caller feeds one observation a minute per side, oldest first.

**The shadow record** (`StableShadow`): the walls recorder keeps one ranker per side for each of
the study's two finalists (`SHADOW_RULES`: `strong` and `safe`), feeds them every strike of the
live chain each minute, and writes their walls beside today's (`stable_strong_call_walls`, ...).
Nothing the bot trades reads them.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal

from agentic_daytrade_lab.data.gexlevels import StrikeRow
from agentic_daytrade_lab.data.wall_range import wall_range
from agentic_daytrade_lab.data.walls import RankedWall, StableWalls

RankBy = Literal["gex", "oi"]
Side = Literal["call", "put"]
MINUTE = timedelta(minutes=1)
GAP_RESET = timedelta(minutes=5)
"""A gap in the observations longer than this restarts a challenger's count and the EMA's
memory of a strike it has not seen: a hold is consecutive minutes, not minutes spread out."""


@dataclass(frozen=True)
class Candidate:
    """One strike of a side that could be its wall: its gamma exposure (USD) and open interest
    (BTC) on that side. Without a `spot` the caller passes only the strikes on the side's side
    of the price; with one, the ranker keeps those itself (and the holder within the buffer)."""

    strike: float
    gex: float
    oi: float


@dataclass(frozen=True)
class StableRule:
    """How a challenger takes the rank. The defaults are today's rule (the GEX leader, every
    minute)."""

    name: str = "today (GEX leader)"
    rank_by: RankBy = "gex"
    hysteresis_pct: float = 0.0
    min_hold_min: int = 0
    ema_min: int = 0
    oi_floor_pct: float = 0.0
    cross_buffer_pct: float = 0.0

    def __post_init__(self) -> None:
        if min(self.hysteresis_pct, self.min_hold_min, self.ema_min, self.cross_buffer_pct) < 0:
            raise ValueError("hysteresis, hold, smoothing and the buffer cannot be negative")
        if not 0 <= self.oi_floor_pct < 100:
            raise ValueError("the OI floor is a percent in [0, 100)")


TODAY = StableRule()


@dataclass
class SideState:
    """One side's memory between minutes."""

    expiry: datetime | None = None
    holder: float | None = None
    holder_seen: Candidate | None = None  # the holder's last observation (the buffer's score)
    challenger: float | None = None
    challenger_since: datetime | None = None
    last_time: datetime | None = None
    ema: dict[float, float] = field(default_factory=dict)
    ema_seen: dict[float, datetime] = field(default_factory=dict)


def ema_alpha(span_min: int, minutes: float) -> float:
    """The EMA's weight on a new value `minutes` after the last one (span N: 2 / (N + 1) a
    minute, compounded over the gap)."""
    per_minute = 2.0 / (span_min + 1)
    return 1.0 - float((1.0 - per_minute) ** max(minutes, 0.0))


def eligible(
    candidates: Sequence[Candidate], rule: StableRule, side_oi: float | None
) -> list[Candidate]:
    """The candidates that can be a wall: a positive score, and at least the OI floor's share of
    `side_oi` (the side's 0DTE open interest; None: the candidates' own total)."""
    pool = [c for c in candidates if (c.gex if rule.rank_by == "gex" else c.oi) > 0]
    if rule.oi_floor_pct <= 0:
        return pool
    total = side_oi if side_oi is not None else sum(c.oi for c in candidates)
    if total <= 0:
        return pool
    floor = total * rule.oi_floor_pct / 100
    return [c for c in pool if c.oi >= floor]


class StableRanker:
    """One side's stable rank 1 under `rule`. `update` once a minute, oldest first."""

    def __init__(self, rule: StableRule = TODAY, side: Side = "call") -> None:
        self.rule = rule
        self.side = side
        self.state = SideState()

    def reset(self) -> None:
        self.state = SideState()

    def update(
        self,
        time: datetime,
        expiry: datetime | None,
        candidates: Sequence[Candidate],
        side_oi: float | None = None,
        spot: float | None = None,
    ) -> float | None:
        """The holder after this minute's observation (None: the side has no wall). With
        `spot`, only the strikes on the side's side of it compete, and the holder may stay
        within the crossing buffer past it."""
        rule, st = self.rule, self.state
        if expiry != st.expiry:  # the roll: a new chain starts with no memory
            self.state = st = SideState(expiry=expiry)
        gap = (time - st.last_time) if st.last_time is not None else None  # None: a new chain
        st.last_time = time
        pool = eligible(candidates, rule, side_oi)
        if spot is not None:
            pool = self._sided(pool, spot)
        before = st.holder
        holder = self._decide(time, gap, pool)
        seen = next((c for c in pool if c.strike == holder), None)
        st.holder_seen = seen or (st.holder_seen if holder == before else None)
        return holder

    def _decide(
        self, time: datetime, gap: timedelta | None, pool: Sequence[Candidate]
    ) -> float | None:
        rule, st = self.rule, self.state
        scores = self._scores(time, gap, pool)
        if not scores:
            st.holder = st.challenger = st.challenger_since = None
            return None
        leader = min(scores, key=lambda s: (-scores[s], s))  # a tie goes to the lowest strike
        if st.holder is None or st.holder not in scores:
            return self._take(leader)
        if leader == st.holder:
            st.challenger = st.challenger_since = None
            return st.holder
        if scores[leader] < scores[st.holder] * (1 + rule.hysteresis_pct / 100):
            st.challenger = st.challenger_since = None
            return st.holder
        if st.challenger != leader or (gap is not None and gap > GAP_RESET):
            st.challenger, st.challenger_since = leader, time
        assert st.challenger_since is not None
        led = (time - st.challenger_since) + MINUTE  # this minute counts
        if led >= MINUTE * max(rule.min_hold_min, 1):
            return self._take(leader)
        return st.holder

    def _take(self, strike: float) -> float:
        st = self.state
        st.holder = strike
        st.challenger = st.challenger_since = None
        return strike

    def _on_side(self, strike: float, spot: float) -> bool:
        return strike > spot if self.side == "call" else strike < spot

    def _sided(self, pool: Sequence[Candidate], spot: float) -> list[Candidate]:
        """The strikes on the side's side of `spot`, and the holder past it within the buffer
        (this minute's observation, else its last one)."""
        st, buffer = self.state, self.rule.cross_buffer_pct / 100
        out = [c for c in pool if self._on_side(c.strike, spot)]
        holder = st.holder
        if holder is None or buffer <= 0 or self._on_side(holder, spot):
            return out
        within = (
            spot <= holder * (1 + buffer) if self.side == "call" else spot >= holder * (1 - buffer)
        )
        if not within:
            return out
        now = next((c for c in pool if c.strike == holder), None)
        kept = now or st.holder_seen
        return [*out, kept] if kept is not None else out

    def _scores(
        self, time: datetime, gap: timedelta | None, pool: Sequence[Candidate]
    ) -> dict[float, float]:
        rule, st = self.rule, self.state
        if rule.rank_by == "oi":
            return {c.strike: c.oi for c in pool}
        if rule.ema_min <= 0:
            return {c.strike: c.gex for c in pool}
        now = {c.strike: c.gex for c in pool}
        span = timedelta(minutes=3 * rule.ema_min)
        for strike in list(st.ema):  # forget strikes long gone
            if time - st.ema_seen[strike] > span:
                del st.ema[strike], st.ema_seen[strike]
        for strike in set(st.ema) | set(now):
            value = now.get(strike, 0.0)  # an absent strike decays to 0
            seen = st.ema_seen.get(strike)
            if strike not in st.ema or seen is None or time - seen > GAP_RESET:
                if strike in now:
                    st.ema[strike] = value  # a new strike starts at its value
                    st.ema_seen[strike] = time
                continue
            minutes = (gap or MINUTE) / MINUTE
            a = ema_alpha(rule.ema_min, minutes)
            st.ema[strike] = st.ema[strike] + a * (value - st.ema[strike])
            if strike in now:
                st.ema_seen[strike] = time
        return {s: st.ema[s] for s in now if s in st.ema}


def stable_ranked(
    ranked: Sequence[RankedWall],
    holder: float | None,
    candidates: Sequence[Candidate],
    width_pct: float | None,
) -> list[RankedWall]:
    """Today's ranked walls of a side with `holder` as rank 1 and the others after it in their
    order (at most as many as there were; at least the holder). The holder's range uses the
    side's half-width; a holder not in the list gets its gex and oi from `candidates`."""
    if holder is None:
        return []
    rest = [w for w in ranked if w.strike != holder]
    own = next((w for w in ranked if w.strike == holder), None)
    if own is None:
        if width_pct is None:
            raise ValueError("a holder outside today's walls needs the side's half-width")
        cand = next((c for c in candidates if c.strike == holder), None)
        low, high = wall_range(holder, width_pct)
        own = RankedWall(
            1, holder, low, high, gex=cand.gex if cand else None, oi=cand.oi if cand else None
        )
    n = max(len(ranked), 1)
    out = [own, *rest][:n]
    return [replace(w, rank=i) for i, w in enumerate(out, 1)]


def candidates_of(ranked: Sequence[RankedWall]) -> list[Candidate]:
    """A recorded row's ranked walls as candidates (the top three a side: the strikes ranked
    lower are not on file). A wall with no recorded gex (before #104) has no candidate."""
    return [
        Candidate(w.strike, w.gex, w.oi if w.oi is not None else 0.0)
        for w in ranked
        if w.gex is not None
    ]


STRONG = StableRule(
    "buffer 0.25 % + hyst 20 % + held 5", cross_buffer_pct=0.25, hysteresis_pct=20, min_hold_min=5
)
"""The study's best (82 % fewer switches on both samples; misses 10-14 % of lasting changes)."""
SAFE = StableRule("buffer 0.25 % + held 3", cross_buffer_pct=0.25, min_hold_min=3)
"""The study's runner-up (68-72 % fewer switches, lag p90 4-8 min, misses <= 1 %)."""
SHADOW_RULES: dict[str, StableRule] = {"strong": STRONG, "safe": SAFE}


def chain_candidates(strikes: Sequence[StrikeRow], side: Side) -> list[Candidate]:
    """Every strike of the chain as a candidate of `side` (its side's GEX and OI): the ranker
    keeps those on the side's side of the price itself."""
    if side == "call":
        return [Candidate(s.strike, s.gex_call, s.call_oi) for s in strikes]
    return [Candidate(s.strike, s.gex_put, s.put_oi) for s in strikes]


class StableShadow:
    """The walls recorder's stable walls in shadow (#249): a `StableRanker` per side for each of
    `rules` (by default `strong` and `safe`), fed the whole live chain once a minute.

    The rankers' state lives in memory only. **On a restart they start fresh**: the first minute
    takes each side's leader at once (no hysteresis or hold yet), as after the expiry roll, which
    resets them too (`StableRanker.update`). So the shadow walls of the minutes after a restart
    can differ from what an uninterrupted recorder would have written.
    """

    def __init__(self, rules: dict[str, StableRule] | None = None) -> None:
        self.rankers = {
            name: (StableRanker(rule, "call"), StableRanker(rule, "put"))
            for name, rule in (rules or SHADOW_RULES).items()
        }

    def reset(self) -> None:
        """Every ranker starts fresh (after a failed minute: no half-updated state is kept)."""
        for call, put in self.rankers.values():
            call.reset()
            put.reset()

    def update(
        self,
        time: datetime,
        expiry: datetime | None,
        spot: float,
        strikes: Sequence[StrikeRow],
        today: tuple[Sequence[RankedWall], Sequence[RankedWall]],
        widths: tuple[float, float],
    ) -> dict[str, StableWalls]:
        """Each rule's (call walls, put walls) after this minute: its holder as rank 1, then
        today's others (`stable_ranked`), with the ranges as wide as today's (`widths`: the call
        and put half-widths)."""
        calls, puts = chain_candidates(strikes, "call"), chain_candidates(strikes, "put")
        call_oi, put_oi = sum(c.oi for c in calls), sum(c.oi for c in puts)
        out: dict[str, StableWalls] = {}
        for name, (call, put) in self.rankers.items():
            call_holder = call.update(time, expiry, calls, call_oi, spot)
            put_holder = put.update(time, expiry, puts, put_oi, spot)
            out[name] = StableWalls(
                call=stable_ranked(today[0], call_holder, calls, widths[0]),
                put=stable_ranked(today[1], put_holder, puts, widths[1]),
            )
        return out
