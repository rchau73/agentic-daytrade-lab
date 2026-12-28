"""The flow state every second, in shadow (#325): for us, neutral, turning or against.

The owner (27/12): "All of them should be a flow reading, not a static rule… If it goes against
the trade, increasing with price move, not only aggression, it should stop the trade… The TT
and DOM should be the clear indicator to keep the trade direction or release it, also taking
into consideration the current risk/return."

The flow gate (`entries.flow_gate`) reads only a decayed buy-versus-sell total. It passed on a
0.2 % tie (trade 5994517), and in trade 5994544 sellers hit the bid while the price rose, which is
absorption against the short, and the gate read it as go. This module reads the same one-second
rows (`data/flow.FlowRow`) together with the price and the DOM:

- **Effective aggression** over a window (5, 15, 30 s): the net aggression (buy minus sell,
  USD) times the price response, the price change in the aggression's direction scaled to
  [-1, 1] by `full_move_pts`. Buying that lifts the price counts for the buyers; buying that
  meets a falling price counts for the sellers (its sign flips); buying with no price progress
  counts for nobody, and is **absorption**: the other side held the price.
- **Absorption** for a direction: our side's net aggression of at least `min_net_usd` with the
  price not progressing `progress_pts` our way (the tape), or, when the DOM is known, our
  aggressor volume absorbed at the touch (`bid_absorption` for a seller, `ask_absorption` for a
  buyer) for at least `absorb_share` of it with no progress.
- **DOM liquidity**: liquidity pulled in front of us and added behind us (for a short: bids
  pulled, asks added) against the reverse, as a bias in [-1, 1], read only when the book was
  known for the window and enough size moved.
- **Against and growing**: the opposing effective flow per second rising from 30 s to 15 s to
  5 s, on most of the last 5 seconds, with the price moving against the trade.
- **The state**, a score in [-1, 1] from those parts with the evidence strings that made it:
  `against` (the score at or below `against_score`, or against and growing), `turning` (at or
  below `turning_score`, or absorption against us), `for` (at or above `for_score` with no
  absorption against us) or `neutral`. A **spike** (one second holding most of the window's net,
  with no follow-through) is held at `turning`: it is not yet a trend.
- **Risk/return left** (`risk_return`): the distance to the next target against the distance to
  the stop.

Every threshold is a named setting in `FlowStateSettings`. They are initial guesses, to be
calibrated in E5 M3 on the recorded days (`research/flow_state_replay.py`); no rule reads the
state: it is journaled and shown, in shadow, and changes no order, gate or exit.

Pure: no clock, no I/O. `FlowStateTracker` is fed one second at a time (`add`, or `add_rows` with
the rows a caller already read) and keeps rolling sums over at most 31 seconds per window, so a
second costs the same however long the day has run. A missing second is kept missing: its
volumes are not zeros, and a window with too few known seconds gives no reading.
"""

import math
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.trading.entries import Direction

EVENT = "flow state"
"""The journal's event for a change of the open trade's flow state (`bot/journal.py`)."""

State = Literal["for", "neutral", "turning", "against"]
STATES: tuple[State, ...] = ("for", "neutral", "turning", "against")
SECOND = timedelta(seconds=1)
EPSILON = 1e-9


class FlowStateSettings(BaseModel, frozen=True):
    """The flow state's thresholds (#325). **Initial guesses to calibrate (E5 M3)** on the
    recorded flow days with `adl-research flow-state`; none is a rule, nothing trades on them.

    Volumes are USD (the perpetual's amount, as the flow rows), prices in index points."""

    windows_s: tuple[int, int, int] = (5, 15, 30)
    """The rolling windows, shortest first: the growth test compares the three."""
    main_window_s: int = Field(default=15, ge=1)
    """The window the score reads (one of `windows_s`)."""
    min_net_usd: float = Field(default=100_000.0, gt=0)
    """Net aggression over the main window below this is no push, a tie (5994517's 0.2 %): about
    the 75th percentile of |net| over 15 s on 27/12 (52-69k median, 92-122k p75)."""
    full_net_usd: float = Field(default=250_000.0, gt=0)
    """Effective aggression over the main window that counts in full: about the 97th percentile
    of |net| over 15 s on 27/12 (175-259k)."""
    progress_pts: float = Field(default=3.0, ge=0)
    """A price move under this many points is no progress (six ticks of 0.5)."""
    full_move_pts: float = Field(default=20.0, gt=0)
    """The price response that counts in full: aggression that moved the price this far (about
    the 90th percentile of the 15 s move on 27/12, 18-21 points; the median is 5.5-8)."""
    absorb_share: float = Field(default=0.5, gt=0, le=1)
    """DOM absorption: at least this share of our aggressor volume traded into a level that did
    not drop by as much (`FlowRow.bid_absorption` / `ask_absorption`)."""
    dom_min_usd: float = Field(default=300_000.0, ge=0)
    """Liquidity added plus pulled over the main window below this: the DOM bias reads 0."""
    min_coverage: float = Field(default=0.8, gt=0, le=1)
    """A window needs this share of its seconds known (rows present) to be read."""
    spike_share: float = Field(default=0.6, gt=0, le=1)
    """One second holding at least this share of its side's one-second deltas in the main window
    is a spike."""
    growing_min_seconds: int = Field(default=3, ge=1)
    """Against and growing needs the opposing side's aggression on this many of the last 5 s."""
    for_score: float = 0.3
    turning_score: float = -0.15
    against_score: float = -0.5
    weight_effective: float = Field(default=0.45, ge=0)
    weight_price: float = Field(default=0.25, ge=0)
    weight_dom: float = Field(default=0.15, ge=0)
    weight_absorption: float = Field(default=0.15, ge=0)
    confirm_s: int = Field(default=3, ge=1)
    """A new state must read this many seconds in a row before it replaces the last one: the
    journal gets one line per change, not one per flicker."""
    max_age: timedelta = timedelta(milliseconds=1500)  # C10's flow limit (1.5 s since 2026-12-28)
    """C10: a reading whose newest second ended longer ago than this is stale."""


DEFAULT_FLOW_STATE = FlowStateSettings()


# --- the input: one second ---------------------------------------------------------------------


@dataclass(frozen=True)
class BookSecond:
    """What the DOM did in one second (USD), when the book was known for the whole second."""

    bid_added: float
    bid_pulled: float
    ask_added: float
    ask_pulled: float
    bid_absorption: float
    ask_absorption: float


@dataclass(frozen=True)
class Second:
    """One second [time, time + 1 s) as the state reads it.

    `known` False is a second with no row (a gap): no volume, no price, never zeros read as a
    quiet market. `price` is the price at the second's end: the middle of the top of book for
    a recorded row, the last trade for 1 s bars rebuilt from trades (research)."""

    time: datetime
    buy_usd: float = 0.0
    sell_usd: float = 0.0
    price: float | None = None
    book: BookSecond | None = None
    known: bool = True

    @property
    def end(self) -> datetime:
        return self.time + SECOND

    @property
    def delta(self) -> float:
        return self.buy_usd - self.sell_usd


def row_price(row: FlowRow) -> float | None:
    """The middle of the top of book at the row's end; one side alone when only one is known."""
    bid, ask = row.best_bid, row.best_ask
    if bid is not None and ask is not None:
        return (bid + ask) / 2
    return bid if bid is not None else ask


def second_from_row(row: FlowRow) -> Second:
    """A recorded flow row as the state reads it: the DOM only when `book_ok`."""
    book = (
        BookSecond(
            row.bid_added,
            row.bid_pulled,
            row.ask_added,
            row.ask_pulled,
            row.bid_absorption,
            row.ask_absorption,
        )
        if row.book_ok
        else None
    )
    return Second(row.time, row.buy_volume, row.sell_volume, row_price(row), book)


def missing(time: datetime) -> Second:
    return Second(time, known=False)


# --- the rolling windows -----------------------------------------------------------------------


@dataclass(frozen=True)
class WindowStats:
    """One window's sums at the newest second (USD, points)."""

    seconds: int
    known: int
    buy_usd: float
    sell_usd: float
    price_change: float | None
    """The newest price minus the price at the window's start (the second before it); None
    when either is unknown or the window is not full."""
    book_known: int
    bid_added: float
    bid_pulled: float
    ask_added: float
    ask_pulled: float
    bid_absorption: float
    ask_absorption: float
    buy_seconds: int  # seconds whose delta > 0
    sell_seconds: int
    max_buy_delta: float  # the biggest one-second buy delta (USD, >= 0)
    max_sell_delta: float  # the biggest one-second sell delta (USD, >= 0)
    buy_delta_total: float  # the sum of the one-second buy deltas (USD, >= 0)
    sell_delta_total: float  # the sum of the one-second sell deltas (USD, >= 0)

    @property
    def net_usd(self) -> float:
        return self.buy_usd - self.sell_usd

    @property
    def coverage(self) -> float:
        return self.known / self.seconds if self.seconds else 0.0

    @property
    def book_coverage(self) -> float:
        return self.book_known / self.seconds if self.seconds else 0.0


_SUMS = (
    "buy_usd",
    "sell_usd",
    "known",
    "book_known",
    "bid_added",
    "bid_pulled",
    "ask_added",
    "ask_pulled",
    "bid_absorption",
    "ask_absorption",
    "buy_seconds",
    "sell_seconds",
)


def _parts(s: Second) -> tuple[float, ...]:
    b = s.book
    return (
        s.buy_usd,
        s.sell_usd,
        1.0 if s.known else 0.0,
        1.0 if b is not None else 0.0,
        b.bid_added if b else 0.0,
        b.bid_pulled if b else 0.0,
        b.ask_added if b else 0.0,
        b.ask_pulled if b else 0.0,
        b.bid_absorption if b else 0.0,
        b.ask_absorption if b else 0.0,
        1.0 if s.delta > 0 else 0.0,
        1.0 if s.delta < 0 else 0.0,
    )


class _Window:
    """The last `size` seconds' running sums, plus the second before them (its price is the
    window's start). Adding a second is O(1): its parts in, the oldest one's out."""

    def __init__(self, size: int) -> None:
        self.size = size
        self._items: deque[Second] = deque()
        self._sums = [0.0] * len(_SUMS)

    def clear(self) -> None:
        self._items.clear()
        self._sums = [0.0] * len(_SUMS)

    def push(self, second: Second) -> None:
        if len(self._items) == self.size + 1:
            self._items.popleft()  # already out of the sums: it was the window's start
        self._items.append(second)
        self._move(second, 1.0)
        if len(self._items) == self.size + 1:
            self._move(self._items[0], -1.0)  # now the second before the window

    def _move(self, second: Second, sign: float) -> None:
        for i, value in enumerate(_parts(second)):
            self._sums[i] += sign * value

    def stats(self) -> WindowStats:
        items = self._items
        inside = list(items)[1:] if len(items) == self.size + 1 else list(items)
        sums = dict(zip(_SUMS, self._sums, strict=True))
        change = None
        if len(items) == self.size + 1:
            first, last = items[0].price, items[-1].price
            if first is not None and last is not None:
                change = last - first
        deltas = [s.delta for s in inside if s.known]  # at most `size`: bounded
        return WindowStats(
            seconds=self.size,
            known=round(sums["known"]),
            buy_usd=max(0.0, sums["buy_usd"]),
            sell_usd=max(0.0, sums["sell_usd"]),
            price_change=change,
            book_known=round(sums["book_known"]),
            bid_added=max(0.0, sums["bid_added"]),
            bid_pulled=max(0.0, sums["bid_pulled"]),
            ask_added=max(0.0, sums["ask_added"]),
            ask_pulled=max(0.0, sums["ask_pulled"]),
            bid_absorption=max(0.0, sums["bid_absorption"]),
            ask_absorption=max(0.0, sums["ask_absorption"]),
            buy_seconds=round(sums["buy_seconds"]),
            sell_seconds=round(sums["sell_seconds"]),
            max_buy_delta=max([d for d in deltas if d > 0], default=0.0),
            max_sell_delta=max([-d for d in deltas if d < 0], default=0.0),
            buy_delta_total=sum(d for d in deltas if d > 0),
            sell_delta_total=sum(-d for d in deltas if d < 0),
        )


# --- the reading --------------------------------------------------------------------------------


@dataclass(frozen=True)
class FlowState:
    """The flow state for one direction at the end of the newest second read."""

    direction: Direction
    state: State
    score: float
    evidence: tuple[str, ...]
    at: datetime
    """The end of the newest second read."""
    effective_usd: tuple[float, float, float]
    """Effective aggression over the 5, 15 and 30 s windows, signed for `direction` (> 0: for
    us)."""
    net_usd: float  # the main window's net aggression, buy minus sell
    price_change: float  # the main window's price change, points
    absorption: bool  # our side's aggression absorbed (against us)
    dom_bias: float | None  # [-1, 1] for us; None when the book was not known
    against_growing: bool
    spike: bool

    def stale(self, now: datetime, settings: FlowStateSettings = DEFAULT_FLOW_STATE) -> bool:
        """C10: the newest second ended longer than `max_age` before `now`."""
        return now - self.at > settings.max_age

    def data(self) -> dict[str, Any]:
        """The journal's and the monitor's fields."""
        return {
            "direction": self.direction,
            "state": self.state,
            "score": round(self.score, 3),
            "evidence": list(self.evidence),
            "at": self.at,
            "effective_usd": [round(v) for v in self.effective_usd],
            "net_usd": round(self.net_usd),
            "price_change": round(self.price_change, 2),
            "absorption": self.absorption,
            "dom_bias": None if self.dom_bias is None else round(self.dom_bias, 3),
            "against_growing": self.against_growing,
            "spike": self.spike,
        }


def _clip(value: float) -> float:
    return max(-1.0, min(1.0, value))


def _k(usd: float) -> str:
    """12,345,678 -> "12.3M", 412,000 -> "412k"."""
    a = abs(usd)
    if a >= 1e6:
        return f"{usd / 1e6:.1f}M"
    if a >= 1e3:
        return f"{usd / 1e3:.0f}k"
    return f"{usd:.0f}"


def effective(stats: WindowStats, settings: FlowStateSettings) -> float | None:
    """The window's net aggression times its price response (USD, > 0 for the buyers).

    The response is the price change in the aggression's direction over the full move for the
    window's length, clipped to [-1, 1]: aggression that moved the price counts for its side,
    aggression the price went against counts for the other side, aggression with no move counts
    for nobody. The full move is `full_move_pts` for the main window, scaled by the square root
    of the length (a random walk's), so 5, 15 and 30 s read on one scale."""
    if stats.price_change is None:
        return None
    net = stats.net_usd
    if abs(net) < EPSILON:
        return 0.0
    direction = 1.0 if net > 0 else -1.0
    full = settings.full_move_pts * math.sqrt(stats.seconds / settings.main_window_s)
    response = _clip(direction * stats.price_change / full)
    return net * response


def dom_bias(stats: WindowStats, sign: float, settings: FlowStateSettings) -> float | None:
    """Liquidity pulled in front of us and added behind us, against the reverse, in [-1, 1].

    For a short (sign -1) the price must go down through the bids: bids pulled and asks added
    are for it, bids added and asks pulled against it. None when the book was not known for
    `min_coverage` of the window; 0 when less than `dom_min_usd` moved."""
    if stats.book_coverage < settings.min_coverage:
        return None
    if sign > 0:
        favour = stats.ask_pulled + stats.bid_added
        against = stats.ask_added + stats.bid_pulled
    else:
        favour = stats.bid_pulled + stats.ask_added
        against = stats.bid_added + stats.ask_pulled
    total = favour + against
    if total < max(settings.dom_min_usd, EPSILON):
        return 0.0
    return (favour - against) / total


def assess(
    stats: Sequence[WindowStats],
    direction: Direction,
    at: datetime,
    settings: FlowStateSettings = DEFAULT_FLOW_STATE,
) -> FlowState | None:
    """The state for `direction` from the windows' stats (in `settings.windows_s` order), or
    None when the main window is not read: too few known seconds, or no price at either end."""
    by_size = dict(zip(settings.windows_s, stats, strict=True))
    main = by_size[settings.main_window_s]
    if main.coverage < settings.min_coverage or main.price_change is None:
        return None
    sign = 1.0 if direction == "buy" else -1.0
    ours, theirs = ("buy", "sell") if direction == "buy" else ("sell", "buy")
    w = settings.main_window_s
    evidence: list[str] = []

    eff = [effective(s, settings) for s in stats]
    signed = tuple(0.0 if e is None else sign * e for e in eff)
    main_eff = signed[settings.windows_s.index(w)]
    net, move = main.net_usd, main.price_change
    our_net, our_move = sign * net, sign * move

    # absorption: our aggression without progress (the tape), or held at the touch (the DOM)
    tape_absorbed = our_net >= settings.min_net_usd and our_move < settings.progress_pts
    their_absorbed = -our_net >= settings.min_net_usd and -our_move < settings.progress_pts
    our_volume = main.buy_usd if direction == "buy" else main.sell_usd
    held = main.ask_absorption if direction == "buy" else main.bid_absorption
    touch = "asks" if direction == "buy" else "bids"
    book_absorbed = (
        main.book_coverage >= settings.min_coverage
        and our_volume >= settings.min_net_usd
        and held >= settings.absorb_share * our_volume
        and our_move < settings.progress_pts
    )
    absorption = tape_absorbed or book_absorbed
    if abs(net) < settings.min_net_usd:
        evidence.append(f"no push: net {_k(net)} USD in {w} s, under {_k(settings.min_net_usd)}")
    if tape_absorbed:
        evidence.append(
            f"absorption: net {ours} {_k(abs(net))} USD in {w} s with price {move:+.1f}"
        )
    if book_absorbed:
        evidence.append(f"absorption: {touch} held {_k(held)} of {_k(our_volume)} {ours}s")
    if their_absorbed:
        evidence.append(f"{theirs}ers absorbed: net {_k(abs(net))} USD, price {move:+.1f}")
    if abs(main_eff) >= settings.min_net_usd:
        side = "for us" if main_eff > 0 else "against us"
        evidence.append(f"effective aggression {side}: {_k(main_eff)} USD in {w} s")

    bias = dom_bias(main, sign, settings)
    if bias is not None and abs(bias) >= 0.2:
        front, behind = ("asks", "bids") if direction == "buy" else ("bids", "asks")
        word = "for us" if bias > 0 else "against us"
        evidence.append(f"DOM {word} ({bias:+.2f}): {front} in front, {behind} behind, {w} s")

    # a spike: one second holds most of its side's flow, nothing followed it
    biggest = main.max_buy_delta if net > 0 else main.max_sell_delta
    total = main.buy_delta_total if net > 0 else main.sell_delta_total
    spike = abs(net) >= settings.min_net_usd and biggest >= settings.spike_share * total > 0
    if spike:
        evidence.append(
            f"spike: one second holds {biggest / total:.0%} of the {w} s "
            f"{'buying' if net > 0 else 'selling'}, no follow-through yet"
        )

    # against and growing: the opposing effective flow per second rising 30 s -> 15 s -> 5 s
    rates = [-signed[i] / size for i, size in enumerate(settings.windows_s)]
    short = by_size[settings.windows_s[0]]
    opposing_seconds = short.sell_seconds if direction == "buy" else short.buy_seconds
    growing = (
        all(e is not None for e in eff)
        and rates[0] >= rates[1] >= rates[2] > 0
        and -main_eff >= settings.min_net_usd
        and opposing_seconds >= settings.growing_min_seconds
        and our_move <= -settings.progress_pts
    )
    if growing:
        evidence.append(
            "against and growing: "
            + " ≥ ".join(
                f"{_k(r)}/s ({s} s)" for r, s in zip(rates, settings.windows_s, strict=True)
            )
            + f", price {move:+.1f}"
        )

    score = (
        settings.weight_effective * _clip(main_eff / settings.full_net_usd)
        + settings.weight_price * _clip(our_move / settings.full_move_pts)
        + settings.weight_dom * (bias or 0.0)
        + settings.weight_absorption
        * ((1.0 if their_absorbed else 0.0) - (1.0 if absorption else 0.0))
    )
    if growing or (score <= settings.against_score and not spike):
        state: State = "against"
    elif score <= settings.turning_score or absorption:
        state = "turning"
    elif score >= settings.for_score:
        state = "for"
    else:
        state = "neutral"
    evidence.insert(0, f"price {move:+.1f} in {w} s, net {_k(net)} USD")
    return FlowState(
        direction=direction,
        state=state,
        score=score,
        evidence=tuple(evidence),
        at=at,
        effective_usd=(signed[0], signed[1], signed[2]),
        net_usd=net,
        price_change=move,
        absorption=absorption,
        dom_bias=bias,
        against_growing=growing,
        spike=spike,
    )


# --- the tracker -------------------------------------------------------------------------------


@dataclass
class _Latch:
    """The confirmed state of one direction, and the candidate that may replace it."""

    current: FlowState | None = None
    candidate: State | None = None
    streak: int = 0


@dataclass
class FlowStateTracker:
    """The rolling windows, fed one second at a time, and both directions' confirmed states.

    `add` takes the next second; a gap (seconds missing between two rows) is pushed as missing
    seconds, at most one window's worth, after which the windows simply start again. Each
    `add` costs O(1): three windows of at most 31 seconds."""

    settings: FlowStateSettings = DEFAULT_FLOW_STATE
    last: datetime | None = None
    """The start of the newest second added."""
    _windows: list[_Window] = field(default_factory=list)
    _latches: dict[str, _Latch] = field(default_factory=dict)
    _raw: dict[str, FlowState | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._windows = [_Window(size) for size in self.settings.windows_s]
        self._latches = {"buy": _Latch(), "sell": _Latch()}
        self._raw = {"buy": None, "sell": None}

    def add_rows(self, rows: Iterable[FlowRow]) -> int:
        """The rows newer than the last second added, oldest first; returns how many were new.
        A caller passes the rows it already read (the bot's tick, the monitor's recent file)."""
        added = 0
        for row in sorted(rows, key=lambda r: r.time):
            if self.last is None or row.time > self.last:
                self.add(second_from_row(row))
                added += 1
        return added

    def add(self, second: Second) -> None:
        if self.last is not None and second.time <= self.last:
            return  # already read
        if self.last is not None:
            gap = round((second.time - self.last) / SECOND) - 1
            if gap > max(self.settings.windows_s):
                for window in self._windows:
                    window.clear()
                for latch in self._latches.values():
                    latch.candidate, latch.streak = None, 0
            else:
                for k in range(gap):
                    self._push(missing(self.last + (k + 1) * SECOND))
        self._push(second)
        self.last = second.time
        stats = [w.stats() for w in self._windows]
        for direction in ("buy", "sell"):
            raw = assess(stats, direction, second.end, self.settings)
            self._raw[direction] = raw
            self._confirm(self._latches[direction], raw)

    def _push(self, second: Second) -> None:
        for window in self._windows:
            window.push(second)

    def _confirm(self, latch: _Latch, raw: FlowState | None) -> None:
        if raw is None:
            latch.candidate, latch.streak = None, 0
            return
        current = latch.current
        if current is None or raw.state == current.state:
            latch.current, latch.candidate, latch.streak = raw, None, 0
            return
        if raw.state == latch.candidate:
            latch.streak += 1
        else:
            latch.candidate, latch.streak = raw.state, 1
        if latch.streak >= self.settings.confirm_s:
            latch.current, latch.candidate, latch.streak = raw, None, 0

    def state(self, direction: Direction) -> FlowState | None:
        """The confirmed state (a change held `confirm_s` seconds); None before any reading or
        after a gap that emptied the windows until they are read again."""
        latch = self._latches[direction]
        raw = self._raw[direction]
        if raw is None:
            return None
        return latch.current

    def raw(self, direction: Direction) -> FlowState | None:
        """This second's reading, before the confirmation."""
        return self._raw[direction]


# --- risk/return left ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RiskReturn:
    """The distance to the next target against the distance to the stop, in points."""

    price: float
    target: float | None
    stop: float | None
    reward_pts: float | None
    risk_pts: float | None

    @property
    def ratio(self) -> float | None:
        if self.reward_pts is None or self.risk_pts is None or self.risk_pts <= EPSILON:
            return None
        return self.reward_pts / self.risk_pts

    def data(self) -> dict[str, Any]:
        ratio = self.ratio
        return {
            "price": self.price,
            "target": self.target,
            "stop": self.stop,
            "reward_pts": None if self.reward_pts is None else round(self.reward_pts, 2),
            "risk_pts": None if self.risk_pts is None else round(self.risk_pts, 2),
            "rr": None if ratio is None else round(ratio, 2),
        }


def risk_return(
    price: float, direction: Direction, targets: Iterable[float], stop: float | None
) -> RiskReturn:
    """The next target is the nearest one still ahead of `price` (above it for a long). The
    risk is the distance to the stop while the stop is on the losing side, 0 past it (a stop
    that already locks a gain). None for what is not known: never an invented level."""
    sign = 1.0 if direction == "buy" else -1.0
    ahead = [t for t in targets if sign * (t - price) > EPSILON]
    target = min(ahead, key=lambda t: abs(t - price)) if ahead else None
    reward = None if target is None else abs(target - price)
    risk = None if stop is None else max(0.0, sign * (price - stop))
    return RiskReturn(price, target, stop, reward, risk)
