"""How the price met each wall in a UTC day (#104): the data the owner judges the walls with.

For each wall of the day, keyed by (side, rank, strike), from the day's 30 s candles:

- `minutes_listed`: how long it was a wall at that rank (its candles x 30 s);
- `minutes_inside`: how long the 30 s closes spent inside its range [low, high];
- `entries`: separate entries into the range (a close inside after one that was not);
- `max_past_pct` / `max_past_sigma`: the furthest the price went past the wall (above a call
  wall, below a put wall), from the candles' highs and lows, in % of the wall and in the day's
  sigma (#85; None without a sigma). Negative: the price stayed that far short of the wall.
- `sigma_late`: whether that sigma was recorded late, its IV taken after 00:00 UTC (#119); None
  without a sigma or in records before #119.

Each candle is judged against the walls known when it closed: the newest wall row stamped before
the close, never one stamped at or after it (as `retention.walls_at_close`), so no look-ahead.
`wall_touches` is pure; the stores read and write the files.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date

import pyarrow as pa

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.walls import RankedWall, WallRow

Key = tuple[str, int, float]  # (side, rank, strike)


@dataclass(frozen=True)
class WallTouch:
    """One wall's day: see the module docstring for each field."""

    day: date
    asset: str
    side: str  # "call" | "put"
    rank: int
    strike: float
    minutes_listed: float
    minutes_inside: float
    entries: int
    max_past_pct: float
    max_past_sigma: float | None
    sigma_late: bool | None = None


TOUCH_SCHEMA = pa.schema(
    [
        ("day", pa.date32()),
        ("asset", pa.string()),
        ("side", pa.string()),
        ("rank", pa.int64()),
        ("strike", pa.float64()),
        ("minutes_listed", pa.float64()),
        ("minutes_inside", pa.float64()),
        ("entries", pa.int64()),
        ("max_past_pct", pa.float64()),
        ("max_past_sigma", pa.float64()),
        ("sigma_late", pa.bool_()),
    ]
)


@dataclass
class _Tally:
    listed: float = 0.0
    inside: float = 0.0
    entries: int = 0
    past_usd: float = float("-inf")
    past_pct: float = float("-inf")


def _walls_of(row: WallRow) -> Iterator[tuple[str, RankedWall]]:
    """The row's ranked walls; a row written before #84 has only its main walls (rank 1)."""
    for side, ranked, main, low, high in (
        ("call", row.call_walls, row.call_wall, row.call_low, row.call_high),
        ("put", row.put_walls, row.put_wall, row.put_low, row.put_high),
    ):
        if ranked:
            yield from ((side, wall) for wall in ranked)
        elif main is not None and low is not None and high is not None:
            yield side, RankedWall(1, main, low, high)


def wall_touches(
    asset: str,
    day: date,
    candles: Sequence[Candle],
    rows: Sequence[WallRow],
    sigma_sd: float | None = None,
    sigma_late: bool | None = None,
) -> list[WallTouch]:
    """The day's touch record per wall, sorted by side (call first), rank and strike. Pure.

    `candles` are the day's 30 s candles and `rows` the day's wall rows, in any order. A candle
    with no wall row before its close (or a row with no chain) counts for no wall.
    """
    ordered = sorted(rows, key=lambda r: r.time)
    tallies: dict[Key, _Tally] = {}
    was_inside: set[Key] = set()
    current: WallRow | None = None
    next_row = 0
    for candle in sorted((c for c in candles if c.start.date() == day), key=lambda c: c.start):
        while next_row < len(ordered) and ordered[next_row].time < candle.end:
            current = ordered[next_row]
            next_row += 1
        minutes = candle.interval.total_seconds() / 60
        inside_now: set[Key] = set()
        for side, wall in _walls_of(current) if current is not None else ():
            key = (side, wall.rank, wall.strike)
            tally = tallies.setdefault(key, _Tally())
            tally.listed += minutes
            if wall.low <= candle.close <= wall.high:
                tally.inside += minutes
                if key not in was_inside:  # outside (or not this wall) on the previous close
                    tally.entries += 1
                inside_now.add(key)
            past = candle.high - wall.strike if side == "call" else wall.strike - candle.low
            if past > tally.past_usd:
                tally.past_usd, tally.past_pct = past, past / wall.strike * 100
        was_inside = inside_now
    return [
        WallTouch(
            day=day,
            asset=asset,
            side=side,
            rank=rank,
            strike=strike,
            minutes_listed=tally.listed,
            minutes_inside=tally.inside,
            entries=tally.entries,
            max_past_pct=tally.past_pct,
            max_past_sigma=tally.past_usd / sigma_sd if sigma_sd else None,
            sigma_late=sigma_late if sigma_sd else None,
        )
        for (side, rank, strike), tally in sorted(
            tallies.items(), key=lambda item: (item[0][0] != "call", item[0][1], item[0][2])
        )
    ]


def table(touches: Sequence[WallTouch]) -> str:
    """The records as a plain-text table, one line per wall (what `adl-walls touches` prints)."""
    head = (
        f"{'day':<10}  {'side':<4}  {'rank':>4}  {'strike':>9}  {'listed':>7}  {'inside':>7}  "
        f"{'entries':>7}  {'past %':>7}  {'past sd':>7}"
    )
    lines = [head, "-" * len(head)]
    for t in touches:
        sigma = "-" if t.max_past_sigma is None else f"{t.max_past_sigma:+.2f}"
        lines.append(
            f"{t.day.isoformat():<10}  {t.side:<4}  {t.rank:>4}  {t.strike:>9,.0f}  "
            f"{t.minutes_listed:>7.1f}  {t.minutes_inside:>7.1f}  {t.entries:>7}  "
            f"{t.max_past_pct:>+7.2f}  {sigma:>7}"
        )
    return "\n".join(lines)
