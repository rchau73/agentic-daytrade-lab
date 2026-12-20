"""The defended-levels detector (E4 §8, #178): pure, no clock, no I/O, closed data only.

**Levels** (`candidate_levels`), each known by the time of the decision:
- the 5-minute swings of `swing_fractal` candles on each side, only once their right side has
  closed (`known_swings`), pivots at most `swing_lookback_hours` old;
- the previous UTC day's high and low (its 5-minute candles);
- the day's open and its ±0.5…2 % levels (`sigma.open_pct_levels`);
- the day's sigma levels ±1 and ±2 (`SigmaRow.levels`, once the row was recorded);
- round numbers: the multiples of `round_step` (500 USD) just below and above the price.

Levels within `merge_pct` of each other are one level with both names (confluence).

**Tests** (`level_tests`), on the 30-second candles of the last `test_window_minutes`, since the
level last broke (a close beyond it by more than the tolerance, `touch_pct`):
- a candle *touches* a support when its low comes within the tolerance of it (a resistance:
  its high); touching candles separated by fewer than `retest_gap_candles` that do not touch are
  one test;
- a test is *rejected* when one of its candles closed back away beyond the tolerance with a
  lower wick (a resistance: an upper wick) of at least `wick_min_fraction` of its range.

**Flow signs** (`flow_signs`), read in the rejection candle's own seconds (the recorded
`FlowRow`s, Times & Trades and the DOM), for a support (a resistance mirrors it):
- *absorption*: the sell aggression into the level is at least `absorption_volume_ratio` times
  the window's average 30 s sell volume, the bids absorbed at least `absorption_min_share` of it,
  and the low made no new extreme beyond the earlier tests' by more than the tolerance;
- *DOM refill*: the resting bids at the level (within the tolerance) were at least
  `dom_min_size`, dropped by at least `dom_hit_fraction` (hit), and came back to at least
  `dom_refill_fraction` of their size before the close;
- *delta turning*: the delta of the candle's seconds before its last `delta_turn_seconds` was
  at most -`delta_turn_min_usd` (sellers), and of those last seconds at least +that (buyers).

**Defended** (`detect`): the last closed candle is a level's first rejection in its test, the
level has at least `min_tests` rejected tests with it, at least one flow sign is present and the
score reaches `min_score`. The score (0-100) adds the tests (`weight_tests`), the confluence and
each flow sign's weight; the reason names the level, the tests and each sign with its numbers.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import NEGATIVE
from agentic_daytrade_lab.data.indicators import SwingKind, known_swings, swings
from agentic_daytrade_lab.data.sigma import open_pct_levels, pct_key
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.trading.playbook import ranked_walls

Kind = Literal["support", "resistance"]
Side = Literal["buy", "sell"]
SignName = Literal["absorption", "dom refill", "delta turning"]
FIVE_MIN = timedelta(minutes=5)
ONE_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Level:
    price: float
    names: tuple[str, ...]

    @property
    def label(self) -> str:
        return " + ".join(self.names)


@dataclass(frozen=True)
class Test:
    """One test of a level: its touching candles' span, its extreme and whether it rejected."""

    start: datetime
    end: datetime
    extreme: float
    rejected: bool
    first_rejection: datetime | None = None
    """The end of the test's first rejecting candle."""


@dataclass(frozen=True)
class FlowSign:
    name: SignName
    text: str
    points: float


@dataclass(frozen=True)
class Signal:
    """A defended level on a 30 s close: what the shadow trade starts from."""

    time: datetime
    """The rejection candle's end: when the signal was known."""
    kind: Kind
    level: Level
    tests: tuple[Test, ...]
    """The rejected tests since the level last broke, oldest first; the last is this one."""
    extreme: float
    """The defended extreme: the lowest low of the tests (a resistance: the highest high)."""
    rejection: Candle
    signs: tuple[FlowSign, ...]
    score: float
    reason: str
    inside_wall_range: bool
    against_gamma: bool
    regime: str | None

    @property
    def side(self) -> Side:
        return "buy" if self.kind == "support" else "sell"

    @property
    def id(self) -> str:
        """Unique per close and level: `S-<close, s since 1970>-<level x 10>`."""
        return f"S-{int(self.time.timestamp())}-{round(self.level.price * 10)}"


# --- the levels ---------------------------------------------------------------------------------


def _midnight(time: datetime) -> datetime:
    return time.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def structural_levels(
    candles_5m: Sequence[Candle],
    now: datetime,
    settings: DefendedSettings,
    *,
    day_open: float | None = None,
    sigma_levels: Mapping[int, float] | None = None,
) -> list[tuple[float, str]]:
    """The levels that change only at a 5-minute close: (price, name), from closed data.

    `candles_5m` should start before the previous UTC day; candles not closed by `now` are
    ignored. `day_open` is the day's recorded open (the sigma row's), else today's first
    5-minute candle's open; `sigma_levels` the day's sigma levels (-2..2, 0 is the open).
    """
    closed = [c for c in candles_5m if c.end <= now]
    out: list[tuple[float, str]] = []
    oldest = now - timedelta(hours=settings.swing_lookback_hours)
    fractal = settings.swing_fractal
    for swing in known_swings(swings(closed, fractal, fractal), now):
        if swing.time >= oldest:
            kind = "high" if swing.kind is SwingKind.HIGH else "low"
            out.append((swing.price, f"5m swing {kind} {swing.time:%H:%M}"))
    today = _midnight(now)
    yesterday = [c for c in closed if today - ONE_DAY <= c.start < today]
    if yesterday:
        out.append((max(c.high for c in yesterday), "previous day high"))
        out.append((min(c.low for c in yesterday), "previous day low"))
    if day_open is None:
        first = [c for c in closed if c.start == today]
        day_open = first[0].open if first else None
    if day_open is not None:
        out.append((day_open, "day open"))
        out.extend(
            (price, f"open {pct_key(pct)} %") for pct, price in open_pct_levels(day_open).items()
        )
    for k, price in sorted((sigma_levels or {}).items()):
        if k != 0:
            out.append((price, f"sigma {k:+d}"))
    return out


def round_levels(price: float, step: float) -> list[tuple[float, str]]:
    """The round numbers just below and above `price` (`price` itself when it is one)."""
    below = math.floor(price / step) * step
    above = below + step
    return [(below, f"round {below:,.0f}"), (above, f"round {above:,.0f}")]


def merge(raw: Iterable[tuple[float, str]], merge_pct: float) -> list[Level]:
    """One level per cluster closer than `merge_pct` %: the cluster's mean, every name kept."""
    ordered = sorted(raw)
    out: list[Level] = []
    cluster: list[tuple[float, str]] = []
    for price, name in ordered:
        if cluster and price - cluster[0][0] > cluster[0][0] * merge_pct / 100:
            out.append(_level(cluster))
            cluster = []
        cluster.append((price, name))
    if cluster:
        out.append(_level(cluster))
    return out


def _level(cluster: Sequence[tuple[float, str]]) -> Level:
    names = tuple(dict.fromkeys(name for _, name in cluster))
    price = sum(p for p, _ in cluster) / len(cluster)
    return Level(round(price * 2) / 2, names)


def candidate_levels(
    structural: Iterable[tuple[float, str]], price: float, settings: DefendedSettings
) -> list[Level]:
    """The structural levels and the round numbers around `price`, merged."""
    return merge([*structural, *round_levels(price, settings.round_step)], settings.merge_pct)


# --- the tests ----------------------------------------------------------------------------------


def tolerance(level: float, settings: DefendedSettings) -> float:
    return level * settings.touch_pct / 100


def _touches(c: Candle, level: float, tol: float, kind: Kind) -> bool:
    return c.low <= level + tol if kind == "support" else c.high >= level - tol


def _broke(c: Candle, level: float, tol: float, kind: Kind) -> bool:
    return c.close < level - tol if kind == "support" else c.close > level + tol


def _rejects(c: Candle, level: float, tol: float, kind: Kind, wick_min: float) -> bool:
    span = c.high - c.low
    if span <= 0 or not _touches(c, level, tol, kind):
        return False
    if kind == "support":
        return c.close >= level + tol and min(c.open, c.close) - c.low >= wick_min * span
    return c.close <= level - tol and c.high - max(c.open, c.close) >= wick_min * span


def level_tests(
    candles: Sequence[Candle], level: float, kind: Kind, settings: DefendedSettings
) -> list[Test]:
    """The tests of `level` since it last broke, oldest first (see the module's definitions)."""
    tol = tolerance(level, settings)
    tests: list[Test] = []
    gap = settings.retest_gap_candles  # candles since the last touch
    for c in candles:
        if _broke(c, level, tol, kind):
            tests, gap = [], settings.retest_gap_candles
            continue
        if not _touches(c, level, tol, kind):
            gap += 1
            continue
        extreme = c.low if kind == "support" else c.high
        rejects = _rejects(c, level, tol, kind, settings.wick_min_fraction)
        if tests and gap < settings.retest_gap_candles:  # the same test goes on
            last = tests[-1]
            better = min if kind == "support" else max
            tests[-1] = Test(
                last.start,
                c.end,
                better(last.extreme, extreme),
                last.rejected or rejects,
                last.first_rejection or (c.end if rejects else None),
            )
        else:
            tests.append(Test(c.start, c.end, extreme, rejects, c.end if rejects else None))
        gap = 0
    return tests


def new_rejection(
    window: Sequence[Candle], level: float, kind: Kind, settings: DefendedSettings
) -> list[Test] | None:
    """The rejected tests of `level` (oldest first) when the last candle of `window` is the
    first rejection of its test, as `detect` reads it before any flow sign; None otherwise."""
    if not window:
        return None
    last = window[-1]
    if not _rejects(last, level, tolerance(level, settings), kind, settings.wick_min_fraction):
        return None
    tests = level_tests(window, level, kind, settings)
    if not tests or tests[-1].first_rejection != last.end:
        return None
    return [t for t in tests if t.rejected]


def broke(candle: Candle, level: float, kind: Kind, settings: DefendedSettings) -> bool:
    """The candle closed beyond the level by more than the tolerance: its tests start again."""
    return _broke(candle, level, tolerance(level, settings), kind)


# --- the flow signs -----------------------------------------------------------------------------


def _size_at(row: FlowRow, level: float, tol: float, kind: Kind) -> float:
    prices, sizes = (
        (row.bid_prices, row.bid_sizes) if kind == "support" else (row.ask_prices, row.ask_sizes)
    )
    return sum(s for p, s in zip(prices, sizes, strict=False) if abs(p - level) <= tol)


def _usd(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.0f}k"
    return f"{value:.0f}"


def flow_signs(
    kind: Kind,
    level: float,
    rejection: Candle,
    rows: Sequence[FlowRow],
    window: Sequence[Candle],
    earlier: Sequence[Test],
    settings: DefendedSettings,
) -> list[FlowSign]:
    """The flow signs of the rejection candle's seconds (the module's definitions)."""
    tol = tolerance(level, settings)
    seconds = sorted(
        (r for r in rows if rejection.start <= r.time < rejection.end), key=lambda r: r.time
    )
    if not seconds:
        return []
    out: list[FlowSign] = []
    support = kind == "support"
    word = "sold into" if support else "bought into"
    into = sum(r.sell_volume if support else r.buy_volume for r in seconds)
    absorbed = sum(r.bid_absorption if support else r.ask_absorption for r in seconds)
    side_volumes = [c.sell_volume if support else c.buy_volume for c in window]
    average = sum(side_volumes) / len(side_volumes) if side_volumes else 0.0
    extreme = rejection.low if support else rejection.high
    prior = [t.extreme for t in earlier]
    if not prior:
        new_extreme = False
    elif support:
        new_extreme = extreme < min(prior) - tol
    else:
        new_extreme = extreme > max(prior) + tol
    if (
        average > 0
        and into >= settings.absorption_volume_ratio * average
        and into > 0
        and absorbed >= settings.absorption_min_share * into
        and not new_extreme
    ):
        out.append(
            FlowSign(
                "absorption",
                f"absorption: {_usd(into)} USD {word} {level:,.1f} ({into / average:.1f}x the "
                f"30 s average), {_usd(absorbed)} absorbed, no new {'low' if support else 'high'}",
                settings.weight_absorption,
            )
        )
    book = [r for r in seconds if r.book_ok]
    if len(book) >= 2:
        sizes = [_size_at(r, level, tol, kind) for r in book]
        start = sizes[0]
        low_at = min(range(len(sizes)), key=lambda i: sizes[i])
        after = max(sizes[low_at:])
        if (
            start >= settings.dom_min_size
            and start > 0
            and sizes[low_at] <= (1 - settings.dom_hit_fraction) * start
            and after >= settings.dom_refill_fraction * start
        ):
            side = "bids" if support else "asks"
            out.append(
                FlowSign(
                    "dom refill",
                    f"DOM refill: {side} at {level:,.1f} {_usd(start)} -> {_usd(sizes[low_at])} "
                    f"-> {_usd(after)} USD",
                    settings.weight_refill,
                )
            )
    n = settings.delta_turn_seconds
    sign = 1.0 if support else -1.0
    head = [r for r in seconds if r.time < rejection.end - timedelta(seconds=n)]
    tail = [r for r in seconds if r.time >= rejection.end - timedelta(seconds=n)]
    before = sign * sum(r.delta for r in head)
    last = sign * sum(r.delta for r in tail)
    if (
        head
        and tail
        and before <= -settings.delta_turn_min_usd
        and last >= settings.delta_turn_min_usd
    ):
        who = ("sellers", "buyers") if support else ("buyers", "sellers")
        out.append(
            FlowSign(
                "delta turning",
                f"delta turning: {who[0]} {_usd(abs(before))} USD, then {who[1]} {_usd(last)} USD "
                f"in the last {n} s",
                settings.weight_delta,
            )
        )
    return out


# --- the signal ---------------------------------------------------------------------------------


def score(tests: int, names: int, signs: Sequence[FlowSign], settings: DefendedSettings) -> float:
    """The tests (2/3 of their weight at `min_tests`, all of it 2 tests later), the confluence
    (half its weight per other name) and the flow signs' weights, at most 100."""
    extra = max(0, tests - settings.min_tests)
    tests_part = settings.weight_tests * min(1.0, (2 + 0.5 * extra) / 3)
    confluence = min(settings.weight_confluence, settings.weight_confluence / 2 * (names - 1))
    total = tests_part + confluence + sum(s.points for s in signs)
    return round(min(100.0, total), 1)


def _inside_wall_range(walls: WallRow | None, price: float) -> bool:
    return any(
        w.low <= price <= w.high for side in ("call", "put") for w in ranked_walls(walls, side)
    )


def detect(
    window: Sequence[Candle],
    levels: Sequence[Level],
    rows: Sequence[FlowRow],
    walls: WallRow | None,
    settings: DefendedSettings,
) -> Signal | None:
    """The best defended level on the last closed candle of `window`, or None.

    `window` is the 30 s candles closed in the last `test_window_minutes`, oldest first; `rows`
    the flow seconds closed by then (only the last candle's are read); `walls` the walls row
    known then (the gamma regime and the ranges)."""
    if not window:
        return None
    last = window[-1]
    found: list[Signal] = []
    for level in levels:
        tol = tolerance(level.price, settings)
        for kind in ("support", "resistance"):
            if not _rejects(last, level.price, tol, kind, settings.wick_min_fraction):
                continue
            tests = level_tests(window, level.price, kind, settings)
            if not tests or tests[-1].first_rejection != last.end:
                continue  # this test already signalled at an earlier candle
            rejected = [t for t in tests if t.rejected]
            if len(rejected) < settings.min_tests:
                continue
            signs = flow_signs(kind, level.price, last, rows, window, rejected[:-1], settings)
            if not signs:
                continue
            points = score(len(rejected), len(level.names), signs, settings)
            if points < settings.min_score:
                continue
            found.append(_signal(last, kind, level, rejected, signs, points, walls, settings))
    if not found:
        return None
    return max(found, key=lambda s: (s.score, -abs(s.level.price - last.close)))


def _signal(
    last: Candle,
    kind: Kind,
    level: Level,
    rejected: Sequence[Test],
    signs: Sequence[FlowSign],
    points: float,
    walls: WallRow | None,
    settings: DefendedSettings,
) -> Signal:
    support = kind == "support"
    extreme = min(t.extreme for t in rejected) if support else max(t.extreme for t in rejected)
    regime = walls.regime if walls is not None else None
    inside = _inside_wall_range(walls, level.price)
    against = support and regime == NEGATIVE
    times = ", ".join(f"{t.start:%H:%M:%S}" for t in rejected)
    where = "inside a wall range" if inside else "outside the wall ranges"
    gamma = "; against the gamma rule (a buy in negative gamma)" if against else ""
    reason = (
        f"{kind} {level.price:,.1f} ({level.label}) defended: {len(rejected)} rejected tests "
        f"({times}), extreme {extreme:,.1f}; "
        + "; ".join(s.text for s in signs)
        + f"; {where}{gamma}; score {points:.0f}"
    )
    return Signal(
        time=last.end,
        kind=kind,
        level=level,
        tests=tuple(rejected),
        extreme=extreme,
        rejection=last,
        signs=tuple(signs),
        score=points,
        reason=reason,
        inside_wall_range=inside,
        against_gamma=against,
        regime=regime,
    )
