"""The range edge as the first target for pullback entries, in shadow (E4 §6, PRD v3.43): pure.

Shadow only (tier 2, decision 2026-12-28, `docs/product/decisions/2026-12-28-first-exit-edge-
shadow.md`): nothing here places or changes an order. The live journaling is
`first_exit_edge_live.py`. No clock, no I/O: the bot's tick and the tests read the same code.

**What it is.** A copy of one live trade's exits, identical to the live one but for the first
exit's target: `ExitSettings.first_exit_target="edge"` (the replay's option of PR #357, so the
shadow and the study use one definition), with the scope "far" and no front-run. The first exit
rests at the entry range's far edge on the target side (a short's range bottom, a long's range
top) when that edge pays the slice's fees and is nearer than the live first exit; after it,
everything is today's rule: the break-even stop that pays the fees, the next exits, X5's 30 s
exception, the runner. The pure functions are the live exits' own (`exits.on_touch`,
`exits.on_close_30s`, `exits.on_close_5m`, `exits.aim`).

**What it follows.** The live trade's fills: each live slice that fills joins the shadow at its
fill price and its stop. While neither the live trade nor the shadow has taken an exit, the
shadow's stops are the live ones; after, each keeps its own (a re-entered slice, `own_stops`,
always takes its live stop). A live slice filling after the shadow's first exit is left out
(`left_out`), except a re-entered one: an exit ends the build (today's rule), so the shadow's
build ended there. A live close-all or playbook close (`OpenTrade.closes`) closes the shadow too;
the live exits and stops do not: the shadow has its own.

**The exchange, as the replay plays it** (`research/playbook_replay.py`, its assumptions):

- each 30 s bar, the stops first: a bar whose adverse extreme reaches a slice's stop closes it
  at the stop (or the gapped open) a tick worse, taker fee; a bar that stops a slice fills no
  exit;
- otherwise the resting exits (the plan of the last 5-minute close, `exits.resting_exits`) fill
  when the bar trades one tick through their limit, at the limit, maker fee; an exit on the
  wrong side of the previous close is not placed (the guard);
- at the close: X5 and the range after it from the walls known then (`exits.aim`), X5's 30 s
  exception, then at a 5-minute close `exits.on_close_5m` (the break-even moves, the runner);
  those exits and a live close are market: the bar's close a tick worse, taker fee.

The result is net of every fee: the entries' taker fees (as the live and the replay count them)
and each exit's. The bar on which the shadow starts reads no fill: the live slices filled in it.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build

Side = Literal["long", "short"]
EPSILON = 1e-9
SETUP = "edge first exit"
"""The shadow setup's name in the journal (`setup`) and on the monitor."""
FIRST = "first exit"
LATER = "exit"
STOP = "stop"
BREAK_EVEN = "break-even"
X5_SIGNAL = "X5 signal"
RUNNER_EXIT = "runner exit"
LIVE_CLOSE = "live close"
"""The exit labels: the first resting exit (the edge, or the ladder's when the edge does not
apply), a later resting exit, a stop at full risk, a stop after the first exit (break-even that
pays the fees), X5's 30 s exception, the runner, and the live trade's close-all."""


@dataclass(frozen=True)
class EdgeShadowSettings:
    """The shadow's switch and the first exit's research options (`ExitSettings`)."""

    enabled: bool = True
    pullbacks_only: bool = True
    """Only the continuation pullbacks (the decision); False: every live trade (tests)."""
    scope: Literal["far", "all"] = "far"
    front_atr: float = 0.0


DEFAULT_EDGE_SHADOW = EdgeShadowSettings()


def shadow_rules(
    live: exits.ExitSettings, s: EdgeShadowSettings = DEFAULT_EDGE_SHADOW
) -> exits.ExitSettings:
    """The live exits' settings (the quoted taker fee included) with the first exit at the edge."""
    return replace(
        live, first_exit_target="edge", first_exit_scope=s.scope, first_exit_front_atr=s.front_atr
    )


def applies(build: Build, s: EdgeShadowSettings = DEFAULT_EDGE_SHADOW) -> bool:
    """The trade's entry rule is a continuation pullback (`Rule.PULLBACK`: its build's
    `continuation`), or the settings take every trade."""
    return build.continuation or not s.pullbacks_only


def sign_of(side: Side) -> int:
    return 1 if side == "long" else -1


@dataclass(frozen=True)
class EdgeExit:
    time: datetime
    label: str
    step: int | None
    levels: tuple[str, ...]
    price: float
    allocations: tuple[tuple[str, float], ...]  # (slice label, USD)
    pnl_btc: float  # net of this exit's fee
    fee_btc: float
    reason: str


Line = tuple[str, dict[str, Any]]
"""("update" or "exit", the line's fields): the live module writes them."""
UPDATE, EXIT = "update", "exit"


@dataclass
class EdgeShadow:
    """One live trade's exits in shadow."""

    number: int
    side: Side
    decided_at: datetime
    since: datetime
    position: exits.Position
    joined: set[str] = field(default_factory=set)
    left_out: set[str] = field(default_factory=set)
    closes_seen: set[str] = field(default_factory=set)
    entry_fees_btc: float = 0.0
    realised_btc: float = 0.0  # the exits' P&L, net of their fees
    exit_fees_btc: float = 0.0
    risk_btc: float = 0.0
    filled_usd: float = 0.0
    initial_stop: float | None = None
    first_exit: tuple[float, tuple[str, ...]] | None = None  # the shadow's first exit, planned
    live_first: tuple[float, tuple[str, ...]] | None = None  # the live's, at the same plan
    first_filled_at: datetime | None = None
    first_fill_price: float | None = None
    break_even_at: datetime | None = None
    last: float | None = None  # the previous 30 s close: the guard
    resumed: bool = False
    done: bool = False
    exits_taken: int = 0

    @property
    def id(self) -> str:
        return f"E-{self.number}"

    # --- following the live trade -------------------------------------------------------------

    def join(self, live: exits.Position, taker_fee: float) -> tuple[list[str], list[str]]:
        """New live fills join (labels joined, labels left out); the stops follow the live ones
        while neither took an exit, a re-entered slice's always."""
        slices = list(self.position.slices)
        own = set(self.position.own_stops)
        joined: list[str] = []
        left: list[str] = []
        for s in live.slices:
            if s.label in self.joined or s.filled <= EPSILON:
                continue
            self.joined.add(s.label)
            if self.position.steps_taken > 0 and s.label not in live.own_stops:
                self.left_out.add(s.label)  # the shadow's exit ended its build
                left.append(s.label)
                continue
            slices.append(exits.Slice(s.label, s.fill_price, s.filled, s.filled, s.stop))
            if s.label in live.own_stops:
                own.add(s.label)
            self.entry_fees_btc += s.filled * taker_fee / s.fill_price
            self.risk_btc += s.filled * abs(1 / s.fill_price - 1 / s.stop) + (
                2 * s.filled * taker_fee / s.fill_price
            )
            self.filled_usd += s.filled
            if self.initial_stop is None:
                self.initial_stop = s.stop
            joined.append(s.label)
        untouched = live.steps_taken == 0 and self.position.steps_taken == 0
        by_label = {s.label: s for s in live.slices}
        for i, s in enumerate(slices):
            other = by_label.get(s.label)
            if other is None or s.size <= EPSILON or other.size <= EPSILON:
                continue
            if untouched or s.label in own:
                slices[i] = replace(s, stop=other.stop)
        self.position = replace(self.position, slices=tuple(slices), own_stops=frozenset(own))
        return joined, left

    # --- one 30 s bar ---------------------------------------------------------------------------

    def bar(
        self,
        candle: Candle,
        market: exits.Market5m | None,
        ranges: Sequence[tuple[float, float]] | None,
        recent: Sequence[Candle],
        rules: exits.ExitSettings,
        *,
        fills: bool = True,
    ) -> list[Line]:
        """The exchange in the bar (stops, then the resting exits), then the close: X5 aimed,
        its 30 s exception, and at a 5-minute close `on_close_5m`. `ranges`: the wall ranges on
        the trade's side (None: no walls known); `recent`: the last 30 s candles, this one last.
        `fills` False: the bar the live slices filled in reads no fill."""
        out: list[EdgeExit] = []
        lines: list[Line] = []
        if fills and self.position.size > EPSILON:
            stopped = self._stops(candle, rules)
            out += stopped
            if not stopped and market is not None:
                out += self._touch(candle, market, rules, lines)
        if self.position.size > EPSILON and ranges is not None:
            own = self.position.entry_range
            self.position = exits.aim(self.position, ranges, own, candle.close)
            if len(recent) >= 3:
                d = exits.on_close_30s(self.position, recent[-3:], ranges, rules, own)
                out += self._market_steps(d, candle, rules, X5_SIGNAL, lines)
        five = market is not None and market.time == candle.end
        if five and market is not None and self.position.size > EPSILON:
            d = exits.on_close_5m(self.position, market, rules)
            out += self._market_steps(d, candle, rules, RUNNER_EXIT, lines)
        self.last = candle.close
        return self._exit_lines(out) + lines

    def live_closes(
        self,
        closes: Mapping[str, str],
        stop_closed: Mapping[str, str],
        candle: Candle,
        rules: exits.ExitSettings,
    ) -> list[Line]:
        """The live trade's close-alls and playbook closes (`OpenTrade.closes`, close label ->
        reason) not seen yet: the shadow closes what it holds at market. A C7 close of one slice
        whose stop could not be placed (`stop_closed`, entry label -> close label) closes that
        slice only."""
        out: list[EdgeExit] = []
        by_close = {close: entry for entry, close in stop_closed.items()}
        for label, reason in closes.items():
            if label in self.closes_seen:
                continue
            self.closes_seen.add(label)
            one = by_close.get(label)
            slices = [s for s in self.position.open_slices if one is None or s.label == one]
            if not slices:
                continue
            price = candle.close - sign_of(self.side) * self.position.instrument.tick_size
            allocations = tuple((s.label, s.size) for s in slices)
            out.append(
                self._close(
                    candle.end,
                    LIVE_CLOSE,
                    None,
                    (),
                    price,
                    allocations,
                    rules.taker_fee,
                    f"the live trade closed: {reason}",
                )
            )
            self._take(allocations)
        return self._exit_lines(out)

    def plan(
        self,
        market: exits.Market5m | None,
        rules: exits.ExitSettings,
        live: exits.Position | None,
        live_rules: exits.ExitSettings,
    ) -> Line | None:
        """The shadow's first exit as it rests now, beside the live's: a line when it changed."""
        if market is None or self.position.steps_taken > 0 or self.position.size <= EPSILON:
            return None
        mine = _first(self.position, market, rules)
        theirs = (
            _first(live, market, live_rules)
            if live is not None and live.steps_taken == 0 and live.size > EPSILON
            else self.live_first
        )
        if mine == self.first_exit and theirs == self.live_first:
            return None
        self.first_exit, self.live_first = mine, theirs
        what = "no first exit rests" if mine is None else f"at {_say(mine)}"
        live_what = "none" if theirs is None else _say(theirs)
        return UPDATE, {
            "first_exit": None if mine is None else mine[0],
            "first_exit_levels": None if mine is None else list(mine[1]),
            "live_first_exit": None if theirs is None else theirs[0],
            "reason": f"the shadow's first exit {what} (the live's: {live_what})",
        }

    # --- the parts ------------------------------------------------------------------------------

    def _stops(self, candle: Candle, rules: exits.ExitSettings) -> list[EdgeExit]:
        side = self.side
        tick = self.position.instrument.tick_size
        adverse = candle.low if side == "long" else candle.high
        hit = [
            s
            for s in self.position.open_slices
            if (adverse <= s.stop + EPSILON if side == "long" else adverse >= s.stop - EPSILON)
        ]
        out: list[EdgeExit] = []
        for stop in sorted({s.stop for s in hit}):
            group = [s for s in hit if s.stop == stop]
            base = min(stop, candle.open) if side == "long" else max(stop, candle.open)
            price = base - sign_of(side) * tick
            after_first = self.position.steps_taken >= 1
            label = (
                BREAK_EVEN
                if after_first and group[0].label not in self.position.own_stops
                else STOP
            )
            allocations = tuple((s.label, s.size) for s in group)
            out.append(
                self._close(
                    candle.end,
                    label,
                    None,
                    (),
                    price,
                    allocations,
                    rules.taker_fee,
                    f"the stop {stop:,.1f} traded",
                )
            )
            self._take(allocations)
        return out

    def _touch(
        self, candle: Candle, market: exits.Market5m, rules: exits.ExitSettings, lines: list[Line]
    ) -> list[EdgeExit]:
        tick = self.position.instrument.tick_size
        fav = candle.high if self.side == "long" else candle.low
        through = fav - sign_of(self.side) * tick  # a resting limit fills a tick through it
        before = self.position
        d = exits.on_touch(before, market, through, candle.end, rules, last=self.last)
        out: list[EdgeExit] = []
        for step in d.steps:
            first = self.first_filled_at is None and step.step == 1
            if first:
                self.first_filled_at, self.first_fill_price = candle.end, step.price
            out.append(
                self._close(
                    candle.end,
                    FIRST if first else LATER,
                    step.step,
                    step.levels,
                    step.price,
                    step.allocations,
                    rules.maker_fee,
                    step.reason,
                    before,
                )
            )
        self.position = d.position
        self._moved(d, candle, lines)
        return out

    def _market_steps(
        self,
        d: exits.ExitDecision,
        candle: Candle,
        rules: exits.ExitSettings,
        label: str,
        lines: list[Line],
    ) -> list[EdgeExit]:
        """X5's 30 s exception or the runner: market at the bar's close, a tick worse."""
        before = self.position
        price = candle.close - sign_of(self.side) * before.instrument.tick_size
        out = [
            self._close(
                candle.end,
                label,
                s.step,
                s.levels,
                price,
                s.allocations,
                rules.taker_fee,
                s.reason,
                before,
            )
            for s in d.steps
            if s.allocations
        ]
        self.position = d.position
        self._moved(d, candle, lines)
        return out

    def _moved(self, d: exits.ExitDecision, candle: Candle, lines: list[Line]) -> None:
        moves = [m for m in d.stop_moves if "break-even" in m.reason]
        if not moves or self.break_even_at is not None:
            return
        self.break_even_at = candle.end
        new = moves[0].new
        lines.append(
            (
                UPDATE,
                {
                    "break_even": new,
                    "reason": f"the stops moved to the break-even that pays the fees, {new:,.1f}",
                },
            )
        )

    def _take(self, allocations: Iterable[tuple[str, float]]) -> None:
        taken = dict(allocations)
        slices = tuple(
            replace(s, size=max(s.size - taken.get(s.label, 0.0), 0.0))
            for s in self.position.slices
        )
        self.position = replace(self.position, slices=slices)

    def _close(
        self,
        at: datetime,
        label: str,
        step: int | None,
        levels: tuple[str, ...],
        price: float,
        allocations: tuple[tuple[str, float], ...],
        rate: float,
        reason: str,
        before: exits.Position | None = None,
    ) -> EdgeExit:
        fills = {s.label: s.fill_price for s in (before or self.position).slices}
        sign = sign_of(self.side)
        gross = sum(sign * usd * (1 / fills[lab] - 1 / price) for lab, usd in allocations)
        fee = sum(usd * rate / price for _, usd in allocations)
        self.realised_btc += gross - fee
        self.exit_fees_btc += fee
        self.exits_taken += 1
        return EdgeExit(at, label, step, levels, price, allocations, gross - fee, fee, reason)

    def _exit_lines(self, out: list[EdgeExit]) -> list[Line]:
        lines: list[Line] = []
        for n, e in enumerate(out):
            final = n == len(out) - 1 and self.position.size <= EPSILON and not self.done
            usd = sum(u for _, u in e.allocations)
            result = self.realised_btc - self.entry_fees_btc
            lines.append(
                (
                    EXIT,
                    {
                        "exit": e.label,
                        "label": e.label,
                        "step": e.step,
                        "levels": list(e.levels),
                        "price": round(e.price, 2),
                        "fraction": round(usd / self.filled_usd, 4) if self.filled_usd > 0 else 0.0,
                        "slices": [{"label": lab, "size": u} for lab, u in e.allocations],
                        "runner": e.label == RUNNER_EXIT,
                        "pnl_btc": e.pnl_btc,
                        "fee_btc": e.fee_btc,
                        "r": round(e.pnl_btc / self.risk_btc, 3) if self.risk_btc > 0 else 0.0,
                        "note": e.reason,
                        "final": final,
                        "result_btc": result if final else None,
                        "result_r": round(result / self.risk_btc, 3)
                        if final and self.risk_btc > 0
                        else None,
                        "fees_btc": self.entry_fees_btc + self.exit_fees_btc if final else None,
                    },
                )
            )
            if final:
                self.done = True
        return lines

    # --- the journal's state, and a restart ------------------------------------------------------

    def state(self) -> dict[str, Any]:
        p = self.position
        open_ = p.open_slices
        entered = p.entered
        average = p.average_entry if entered else 0.0
        stops = [s.stop for s in open_]
        stop = (
            (min(stops) if self.side == "long" else max(stops))
            if stops
            else (self.initial_stop or 0.0)
        )
        initial = self.initial_stop if self.initial_stop is not None else stop
        return {
            "setup": SETUP,
            "side": "buy" if self.side == "long" else "sell",
            "signal_time": self.decided_at,
            "entry_time": self.since,
            "entry": round(average, 2),
            "stop": stop,
            "initial_stop": initial,
            "risk": round(abs(average - initial), 2) if entered else 0.0,
            "amount_usd": self.filled_usd,
            "size_note": f"live trade {self.number}'s fills: never an order",
            "score": 0.0,
            "target": None if self.first_exit is None else self.first_exit[0],
            "runner": exits.runner_phase(p) and bool(open_),
            "first_exit": None if self.first_exit is None else self.first_exit[0],
            "first_exit_levels": None if self.first_exit is None else list(self.first_exit[1]),
            "live_first_exit": None if self.live_first is None else self.live_first[0],
            "first_exit_at": self.first_filled_at,
            "first_exit_fill": self.first_fill_price,
            "break_even_at": self.break_even_at,
            "left_out": sorted(self.left_out),
            "resumed": self.resumed,
            "memory": self._memory(),
        }

    def _memory(self) -> dict[str, Any]:
        """What a restart takes back (`restore`)."""
        p = self.position
        return {
            "slices": [[s.label, s.fill_price, s.filled, s.size, s.stop] for s in p.slices],
            "steps_taken": p.steps_taken,
            "base": p.base,
            "exited": p.exited,
            "used": sorted(p.used),
            "runner_target": p.runner_target,
            "current": list(p.current),
            "closing": [[lab, n, list(levels)] for lab, n, levels in p.closing],
            "x5": p.x5,
            "beyond_x5": p.beyond_x5,
            "entry_range": p.entry_range,
            "own_stops": sorted(p.own_stops),
            "joined": sorted(self.joined),
            "entry_fees_btc": self.entry_fees_btc,
            "realised_btc": self.realised_btc,
            "exit_fees_btc": self.exit_fees_btc,
            "risk_btc": self.risk_btc,
            "filled_usd": self.filled_usd,
            "exits_taken": self.exits_taken,
            "live_first": None if self.live_first is None else self.live_first[0],
        }


def restore(record: Mapping[str, Any]) -> EdgeShadow:
    """The shadow as its last journal line left it (a restart); raises KeyError, TypeError or
    ValueError on a line it cannot read."""
    state = record["state"]
    m = state["memory"]

    def pair(x: Any) -> tuple[float, float] | None:
        return None if x is None else (float(x[0]), float(x[1]))

    side: Side = "long" if state["side"] == "buy" else "short"
    position = exits.Position(
        side=side,
        slices=tuple(
            exits.Slice(str(a), float(b), float(c), float(d), float(e))
            for a, b, c, d, e in m["slices"]
        ),
        steps_taken=int(m["steps_taken"]),
        base=m["base"],
        exited=float(m["exited"]),
        used=frozenset(m["used"]),
        runner_target=pair(m["runner_target"]),
        current=tuple(m["current"]),
        closing=tuple((str(a), int(b), tuple(c)) for a, b, c in m["closing"]),
        x5=pair(m["x5"]),
        beyond_x5=pair(m["beyond_x5"]),
        entry_range=pair(m["entry_range"]),
        own_stops=frozenset(m["own_stops"]),
    )
    first = state.get("first_exit")
    levels = tuple(state.get("first_exit_levels") or ())
    live_first = m.get("live_first")
    return EdgeShadow(
        number=int(record["live_trade"]),
        side=side,
        decided_at=_time(state["signal_time"]),
        since=_time(state["entry_time"]),
        position=position,
        joined=set(m["joined"]) | set(state.get("left_out") or ()),
        left_out=set(state.get("left_out") or ()),
        entry_fees_btc=float(m["entry_fees_btc"]),
        realised_btc=float(m["realised_btc"]),
        exit_fees_btc=float(m["exit_fees_btc"]),
        risk_btc=float(m["risk_btc"]),
        filled_usd=float(m["filled_usd"]),
        initial_stop=float(state["initial_stop"]),
        first_exit=None if first is None else (float(first), levels),
        live_first=None if live_first is None else (float(live_first), ()),
        first_filled_at=_time(state["first_exit_at"]) if state.get("first_exit_at") else None,
        first_fill_price=state.get("first_exit_fill"),
        break_even_at=_time(state["break_even_at"]) if state.get("break_even_at") else None,
        resumed=True,
        exits_taken=int(m["exits_taken"]),
    )


def _time(x: Any) -> datetime:
    return x if isinstance(x, datetime) else datetime.fromisoformat(str(x))


def _first(
    position: exits.Position, market: exits.Market5m, rules: exits.ExitSettings
) -> tuple[float, tuple[str, ...]] | None:
    """The first exit's limit and levels as it rests now (`exits.resting_exits`), or None."""
    step = position.steps_taken + 1
    plan = exits.resting_exits(position, market, rules)
    found = next((o for o in plan if o.step == step), None)
    return None if found is None else (found.price, found.levels)


def _say(x: tuple[float, tuple[str, ...]]) -> str:
    return f"{'+'.join(x[1]) or '?'} {x[0]:,.1f}"
