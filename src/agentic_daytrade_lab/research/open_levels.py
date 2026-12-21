"""Do the open's ±0.5…2 % levels make the price react more than other levels? (#157, E5).

The event study, in four steps:

1. **Levels.** Each UTC day, the open (the sigma store's `open`, else the open of the 5-minute
   candle at 00:00 UTC) and the eight % levels the chart draws (`data.sigma.open_pct_levels`).
   **Control:** for every % level, `controls` random levels on the same side of the open, at a
   distance from it drawn uniformly 0.10-0.25 % away from the % level (so ±0.5 % gets controls
   in 0.25-0.40 % and 0.60-0.75 %): matched for the distance from the open, never on the level
   itself. Seeded, so a run can be repeated exactly.
2. **Touches.** A 5-minute candle touches a level when the close before it is on one side and
   the candle's high (from below) or low (from above) reaches it. The touch is then followed,
   candle by candle, until one of:
   - **reversal**: a later candle goes back the other way by at least the day's range
     half-width (the walls row known at the touch: its call width for a touch from below, its
     put width from above (#166); else the day type's default), measured from the level;
   - **break**: a 5-minute close beyond the level (the touch candle's own close counts);
   - the end of the UTC day: **unresolved**, counted but left out of the rates.
   A candle's high and low come before its close, so a candle that reaches the reversal and
   then closes beyond counts as a reversal. The touch candle's own extreme on the far side may
   have come *before* the touch, so it never counts as a reversal.
   The next touch of the same level is looked for after the outcome.
3. **Context, known at the touch only (no look-ahead):** the walls row stamped before the touch
   candle opened (its nearest of the six ranked walls, its regime and half-width); the day's
   sigma only if its IV was taken before the touch candle opened (a late sigma, #119, is not
   used before `iv_at`); the hour of the candle (UTC).
4. **Report.** The reaction rate (reversals / resolved touches) of the % levels against the
   control's, per bucket, with a 95 % confidence interval for the difference (normal
   approximation) and "too few cases to conclude" below 30 resolved touches on either side.

Run it read-only against a data root (nothing is written there):

    python -m agentic_daytrade_lab.research.open_levels --root /app/data \\
        --report docs/research/open-percent-levels.md
"""

import argparse
import math
import random
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np

from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.sigma import PRICE_STEP, SigmaRow, open_pct_levels
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE, half_width_pct
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research.store import Bars

FIVE_MIN = timedelta(minutes=5)
THIRTY_S = timedelta(seconds=30)
CONTROL_MIN_PCT = 0.10
"""A control level is at least this far (percentage points) from its % level..."""
CONTROL_MAX_PCT = 0.25
"""...and at most this far: half the 0.5 % grid, so it never comes closer to the next % level."""
MIN_CASES = 30
"""Below this many resolved touches on either side, a bucket is "too few cases to conclude"."""
Z95 = 1.959964
TOO_FEW = "too few cases to conclude"
RESULTS_START = "<!-- results:start -->"
RESULTS_END = "<!-- results:end -->"


@dataclass(frozen=True)
class Level:
    """A price to test: one of the % levels, or one of its matched controls."""

    pct: float  # the distance from the open, signed, in %
    price: float
    band: float  # the % level it stands for: the level itself, or the one a control matches
    control: bool


@dataclass(frozen=True)
class DayData:
    day: date
    candles: list[Candle]  # 5-minute, oldest first
    walls: list[WallRow]  # oldest first
    sigma: SigmaRow | None
    open: float


@dataclass(frozen=True)
class Touch:
    """One touch of a level and what came of it; the context is what was known at the touch."""

    day: date
    time: datetime  # the touch candle's start, UTC
    level: Level
    side: str  # "below" (the price came up to the level) or "above"
    outcome: str  # "reversal", "break" or "unresolved"
    resolved_at: datetime | None  # the start of the candle that decided it
    half_width_pct: float
    wall_distance_pct: float | None  # to the nearest ranked wall, in % of the level
    regime: str | None
    sigma_position: float | None  # (level - open) / sd


# --- 1. levels ---------------------------------------------------------------------------------


def grid_pcts(levels: Sequence[float]) -> tuple[float, ...]:
    """The signed % levels of a symmetric grid, top to bottom: (0, 1) → (1, 0, -1); 0 = the open,
    once."""
    out = {0.0} if any(p == 0 for p in levels) else set()
    out |= {s * abs(p) for p in levels if p != 0 for s in (1.0, -1.0)}
    return tuple(sorted(out, reverse=True))


def pct_prices(open_price: float, levels: Sequence[float] | None = None) -> dict[float, float]:
    """Signed % → price for the symmetric grid `levels` (None: #157's ±0.5…2 %), rounded to 0.1
    USD half up as `data.sigma.open_pct_levels`."""
    if levels is None:
        return open_pct_levels(open_price)
    base = Decimal(str(open_price))
    return {
        pct: float((base * (1 + Decimal(str(pct)) / 100)).quantize(PRICE_STEP, ROUND_HALF_UP))
        for pct in grid_pcts(levels)
    }


def day_levels(
    open_price: float,
    rng: random.Random,
    controls: int,
    levels: Sequence[float] | None = None,
    control_range: tuple[float, float] = (CONTROL_MIN_PCT, CONTROL_MAX_PCT),
) -> list[Level]:
    """The % levels (`levels`, a symmetric grid in %, 0 = the open; None: #157's eight) and, per
    level, `controls` matched random levels `control_range` points from it on a random side (see
    the docstring); the open's controls fall on both sides."""
    out: list[Level] = []
    lo, hi = control_range
    for pct, price in pct_prices(open_price, levels).items():
        out.append(Level(pct, price, pct, control=False))
        sign = 1.0 if pct > 0 else -1.0
        for _ in range(controls):
            offset = rng.uniform(lo, hi) * rng.choice((-1.0, 1.0))
            c_pct = pct + sign * offset
            out.append(Level(c_pct, open_price * (1 + c_pct / 100), pct, control=True))
    return out


def days_from_bars(five: Bars) -> list[DayData]:
    """The research store's 5-minute bars (#189-#194: the owner's 2-year export) as `DayData`:
    complete UTC days only, the open of the 00:00 bar, no walls and no sigma rows (the reversal
    then uses the half-width given to `touches`)."""
    out: list[DayData] = []
    day = five.t // 86400
    for d in np.unique(day):
        idx = np.flatnonzero(day == d)
        if len(idx) != 288:
            continue
        candles = [
            Candle(
                start=datetime.fromtimestamp(int(five.t[k]), tz=UTC),
                interval=FIVE_MIN,
                open=float(five.o[k]),
                high=float(five.h[k]),
                low=float(five.low[k]),
                close=float(five.c[k]),
                buy_volume=float(five.v[k]),
                sell_volume=0.0,
                trades=1,
            )
            for k in idx
        ]
        start = candles[0].start
        out.append(DayData(start.date(), candles, [], None, candles[0].open))
    return out


# --- 2. touches ---------------------------------------------------------------------------------


def touches(
    day: DayData, levels: Iterable[Level], fallback_half_width: float | None = None
) -> list[Touch]:
    """Every touch of every level in the day, in time order per level."""
    fallback = (
        half_width_pct(day.day, DEFAULT_RANGE_RULE)
        if fallback_half_width is None
        else fallback_half_width
    )
    out: list[Touch] = []
    for level in levels:
        out.extend(_level_touches(day, level, fallback))
    return out


def _level_touches(day: DayData, level: Level, fallback: float) -> list[Touch]:
    candles = day.candles
    out: list[Touch] = []
    i = 0
    while i < len(candles):
        side = _touch_side(candles, i, level.price)
        if side is None:
            i += 1
            continue
        c = candles[i]
        row = known_walls(day.walls, c.start)
        # a level reached from below is met like a call range, from above like a put range (#166)
        known = row.width_pct("call" if side == "below" else "put") if row else None
        width = known or fallback
        outcome, j = resolve(candles, i, level.price, side, level.price * width / 100)
        out.append(
            Touch(
                day=day.day,
                time=c.start,
                level=level,
                side=side,
                outcome=outcome,
                resolved_at=candles[j].start if j is not None else None,
                half_width_pct=width,
                wall_distance_pct=wall_distance_pct(row, level.price),
                regime=row.regime if row else None,
                sigma_position=sigma_position(day.sigma, level.price, c.start),
            )
        )
        if j is None:
            break
        i = j + 1
    return out


def _touch_side(candles: Sequence[Candle], i: int, price: float) -> str | None:
    """ "below" or "above" when candle i touches `price` coming from that side, else None."""
    c = candles[i]
    contiguous = i > 0 and c.start - candles[i - 1].start == FIVE_MIN
    before = candles[i - 1].close if contiguous else c.open
    if before < price <= c.high:
        return "below"
    if before > price >= c.low:
        return "above"
    return None


def resolve(
    candles: Sequence[Candle], i: int, price: float, side: str, reversal: float
) -> tuple[str, int | None]:
    """(outcome, the index of the candle that decided it) for a touch at candle i."""
    beyond: Callable[[float], bool] = (
        (lambda x: x > price) if side == "below" else (lambda x: x < price)
    )
    if beyond(candles[i].close):
        return "break", i
    for j in range(i + 1, len(candles)):
        c = candles[j]
        back = price - c.low if side == "below" else c.high - price
        if back >= reversal:
            return "reversal", j
        if beyond(c.close):
            return "break", j
    return "unresolved", None


# --- 3. context, known at the touch ---------------------------------------------------------------


def known_walls(rows: Sequence[WallRow], at: datetime) -> WallRow | None:
    """The newest walls row stamped before `at`: one stamped at or after it is not known yet."""
    known = [r for r in rows if r.time < at]
    return max(known, key=lambda r: r.time) if known else None


def wall_distance_pct(row: WallRow | None, price: float) -> float | None:
    """The distance from `price` to the row's nearest ranked wall, in % of the price."""
    if row is None:
        return None
    strikes = [w.strike for w in [*row.call_walls, *row.put_walls]]
    strikes += [s for s in (row.call_wall, row.put_wall) if s is not None]
    if not strikes:
        return None
    return min(abs(s - price) for s in strikes) / price * 100


def sigma_position(sigma: SigmaRow | None, price: float, at: datetime) -> float | None:
    """The level's place in the day's sigma, or None when the sigma was not known at `at`."""
    if sigma is None or sigma.sd <= 0:
        return None
    taken = sigma.iv_at if sigma.late and sigma.iv_at else sigma.time
    if taken >= at:
        return None
    return (price - sigma.open) / sigma.sd


# --- 4. report -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Rate:
    reversals: int
    breaks: int
    unresolved: int

    @property
    def resolved(self) -> int:
        return self.reversals + self.breaks

    @property
    def rate(self) -> float | None:
        return self.reversals / self.resolved if self.resolved else None


def rate(cases: Iterable[Touch]) -> Rate:
    outcomes = [t.outcome for t in cases]
    return Rate(outcomes.count("reversal"), outcomes.count("break"), outcomes.count("unresolved"))


def difference_ci(a: Rate, b: Rate) -> tuple[float, float, float] | None:
    """(a - b, low, high): the reaction-rate difference and its 95 % interval (normal approx.)."""
    if a.rate is None or b.rate is None:
        return None
    p1, p2 = a.rate, b.rate
    se = math.sqrt(p1 * (1 - p1) / a.resolved + p2 * (1 - p2) / b.resolved)
    diff = p1 - p2
    return diff, diff - Z95 * se, diff + Z95 * se


def verdict(a: Rate, b: Rate) -> str:
    if a.resolved < MIN_CASES or b.resolved < MIN_CASES:
        return TOO_FEW
    ci = difference_ci(a, b)
    assert ci is not None  # both have resolved touches
    if ci[1] > 0:
        return "the % levels react more"
    if ci[2] < 0:
        return "the % levels react less"
    return "no difference shown"


def _wall_bucket(t: Touch) -> str:
    d = t.wall_distance_pct
    if d is None:
        return "no walls known"
    return "< 0.25 %" if d < 0.25 else "0.25-0.5 %" if d < 0.5 else "≥ 0.5 %"


def _sigma_bucket(t: Touch) -> str:
    s = t.sigma_position
    if s is None:
        return "no sigma known"
    return "inside 1 sigma" if abs(s) < 1 else "1 sigma or beyond"


def _session(t: Touch) -> str:
    h = t.time.hour
    if h < 8:
        return "00-08 UTC (Asia)"
    if h < 13:
        return "08-13 UTC (Europe)"
    if h < 21:
        return "13-21 UTC (US)"
    return "21-24 UTC (late US)"


BUCKETS: list[tuple[str, Callable[[Touch], str]]] = [
    ("All touches", lambda t: "all"),
    ("Level", lambda t: f"±{abs(t.level.band):.1f} %"),
    ("Side", lambda t: "from below" if t.side == "below" else "from above"),
    ("Nearest wall", _wall_bucket),
    ("sigma position", _sigma_bucket),
    ("Regime", lambda t: t.regime or "unknown"),
    ("Time of day", _session),
]


# Buckets with a natural order; the others sort by name.
ORDER = [
    "< 0.25 %",
    "0.25-0.5 %",
    "≥ 0.5 %",
    "no walls known",
    "inside 1 sigma",
    "1 sigma or beyond",
]


def _order(name: str) -> tuple[int, str]:
    return (ORDER.index(name) if name in ORDER else len(ORDER), name)


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f} %"


def report(cases: Sequence[Touch], days: Sequence[date], seed: int, controls: int) -> str:
    """The results section of `docs/research/open-percent-levels.md`, as Markdown."""
    real = [t for t in cases if not t.level.control]
    ctrl = [t for t in cases if t.level.control]
    span = f"{min(days)} to {max(days)}" if days else "none"
    lines = [
        f"Days studied: **{len(days)}** ({span}). Seed {seed}, {controls} controls per % level.",
        f"Touches: **{len(real)}** of the % levels, **{len(ctrl)}** of the controls "
        "(resolved ones count in the rates; unresolved ones ended with the day).",
        "",
    ]
    for title, key in BUCKETS:
        names = sorted({key(t) for t in cases}, key=_order)
        lines += [
            f"**{title}**",
            "",
            "| Bucket | % levels: reversals / breaks (open) | Rate | Control: reversals / breaks "
            "(open) | Rate | Difference [95 % CI] | Verdict |",
            "|---|---|---|---|---|---|---|",
        ]
        for name in names:
            a = rate(t for t in real if key(t) == name)
            b = rate(t for t in ctrl if key(t) == name)
            ci = difference_ci(a, b)
            diff = (
                "-"
                if ci is None
                else f"{ci[0] * 100:+.1f} pts [{ci[1] * 100:+.1f}, {ci[2] * 100:+.1f}]"
            )
            lines.append(
                f"| {name} | {a.reversals} / {a.breaks} ({a.unresolved}) | {_pct(a.rate)} "
                f"| {b.reversals} / {b.breaks} ({b.unresolved}) | {_pct(b.rate)} | {diff} "
                f"| {verdict(a, b)} |"
            )
        lines.append("")
    overall = verdict(rate(real), rate(ctrl))
    lines.append(f"**Conclusion so far:** {overall}.")
    return "\n".join(lines)


def replace_results(document: str, results: str) -> str:
    """The document with the text between the results markers replaced."""
    start = document.index(RESULTS_START) + len(RESULTS_START)
    end = document.index(RESULTS_END)
    return f"{document[:start]}\n{results}\n{document[end:]}"


# --- reading the stores (read-only) ------------------------------------------------------------


def day_open(sigma: SigmaRow | None, candles: Sequence[Candle], day: date) -> float | None:
    """The sigma store's open, else the open of the candle starting at 00:00 UTC."""
    if sigma is not None:
        return sigma.open
    midnight = datetime.combine(day, time(0), UTC)
    first = candles[0] if candles else None
    return first.open if first is not None and first.start == midnight else None


def five_minute(store: CandleStore, instrument: str, day: date) -> list[Candle]:
    """The day's 5-minute candles: the 5-minute files, completed from the 30 s ones."""
    start = datetime.combine(day, time(0), UTC)
    end = start + timedelta(days=1)
    by_start = {
        c.start: c for c in aggregate(store.read(instrument, THIRTY_S, start, end), FIVE_MIN)
    }
    by_start.update({c.start: c for c in store.read(instrument, FIVE_MIN, start, end)})
    return [by_start[s] for s in sorted(by_start)]


def load_days(root: Path, asset: str, instrument: str) -> list[DayData]:
    candles, walls, sigmas = CandleStore(root), WallStore(root), SigmaStore(root)
    on_disk = candles.days(instrument)
    days = sorted({d for i in (FIVE_MIN, THIRTY_S) for d in on_disk.get(i, [])})
    wall_days = walls.days(asset)
    out = []
    for day in days:
        bars = five_minute(candles, instrument, day)
        sigma = sigmas.read(asset, day)
        open_price = day_open(sigma, bars, day)
        if not bars or open_price is None:
            continue
        rows = [
            row
            for interval, ds in wall_days.items()
            if day in ds
            for row in walls.read(asset, day, interval)
        ]
        out.append(DayData(day, bars, sorted(rows, key=lambda r: r.time), sigma, open_price))
    return out


def study(days: Sequence[DayData], seed: int, controls: int) -> list[Touch]:
    rng = random.Random(seed)
    cases: list[Touch] = []
    for d in days:
        cases.extend(touches(d, day_levels(d.open, rng, controls)))
    return cases


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, required=True, help="the data root (read only)")
    parser.add_argument("--asset", default="BTC")
    parser.add_argument("--instrument", default="BTC-PERPETUAL")
    parser.add_argument("--seed", type=int, default=157)
    parser.add_argument("--controls", type=int, default=4, help="control levels per % level")
    parser.add_argument("--report", type=Path, help="write the results into this Markdown file")
    args = parser.parse_args(argv)
    days = load_days(args.root, args.asset, args.instrument)
    results = report(
        study(days, args.seed, args.controls), [d.day for d in days], args.seed, args.controls
    )
    if args.report:
        args.report.write_text(replace_results(args.report.read_text(), results))
    else:
        print(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
