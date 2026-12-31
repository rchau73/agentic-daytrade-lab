"""Walls rebuilt from the copied hourly option chains (#198), with the system's own code.

`adl-history import` copied optionsBot's hourly chain snapshots into
`research-data/options_chain/asset=BTC/date=YYYY-MM-DD/part.parquet` (one row per option per
snapshot). Each snapshot is turned back into the payload Deribit's `get_book_summary_by_currency`
returns (instrument name, open interest, mark IV in percent, underlying price) and handed to the
live recorder's `data.walls.snapshot` through a fake `get`, so the walls are made by exactly the
code the bot reads them from: the 0DTE chain (`zero_dte`), per-strike GEX (`gex`), the flip,
regime and the three walls a side ranked by gamma exposure (`gexlevels`, #104), the ranges by
type of day (`wall_range`). The row is stamped with the snapshot's own time, so it is usable only
from then on (the bot's `walls_at` rule: the newest row with `time <= now`).

**What differs from the live walls** (each one stated in the report):
- *Hourly, not per minute.* A row is up to an hour old when it is read.
- *No same-day expiry.* The copied snapshots never hold the expiry of their own UTC day (checked
  on every day file): before 08:00 UTC the live recorder's 0DTE chain is the one expiring at
  08:00 that morning; here it is the next day's, 24-32 h out. From 08:00 on they are the same.
- *The IV is the source's `iv` column,* read as Deribit's mark IV (fractional, x 100 for the
  payload), and the source writes the expiry as a date (08:00 UTC is added on import).

**Repriced walls** (`Chain`, `reprice`): the live recorder recomputes the walls every minute with
the price of that minute, and a strike near the price changes side (a call wall above the price,
a put wall below it) as the price crosses it. An hourly row freezes that side at the snapshot's
price. So the replay can also recompute the walls at each 5-minute close from the last snapshot's
0DTE chain (open interest and IVs as of the snapshot) at the price known at the close: the
underlying = the bar's close + the basis measured at the snapshot (the chain's underlying - the
bar close known by then). Nothing after the close is read.

Saved as a research walls store in the live schema (`data.store.WallStore` under the research
root, interval 60 m): `research-data/walls/BTC/60m/YYYY-MM-DD.parquet`.
"""

import logging
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE, RangeSettings
from agentic_daytrade_lab.data.walls import WALL_SCHEMA, RankedWall, WallRow, snapshot

log = logging.getLogger(__name__)

HOURLY = timedelta(hours=1)
CHAIN_COLUMNS = ("time", "instrument", "underlying_price", "expiry", "iv", "open_interest")


def chain_path(root: Path, asset: str, day: date) -> Path:
    return root / "options_chain" / f"asset={asset}" / f"date={day.isoformat()}" / "part.parquet"


def chain_days(root: Path, asset: str) -> list[date]:
    base = root / "options_chain" / f"asset={asset}"
    return sorted(
        date.fromisoformat(p.parent.name.removeprefix("date="))
        for p in base.glob("date=*/part.parquet")
    )


def read_chain(path: Path) -> list[dict[str, Any]]:
    """The day's rows (only the columns the walls need), as dicts."""
    table = pq.read_table(path, columns=list(CHAIN_COLUMNS))
    rows: list[dict[str, Any]] = table.to_pylist()
    return rows


def snapshots(rows: Sequence[Mapping[str, Any]]) -> dict[datetime, list[Mapping[str, Any]]]:
    """The rows grouped by snapshot time, oldest first."""
    out: dict[datetime, list[Mapping[str, Any]]] = {}
    for row in rows:
        out.setdefault(row["time"], []).append(row)
    return dict(sorted(out.items()))


def book_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One snapshot as Deribit's `get_book_summary_by_currency` payload (mark IV in percent).

    Rows with no IV or no open interest are left out: the exchange would not quote them either,
    and a missing value is not a made-up 0."""
    result = [
        {
            "instrument_name": row["instrument"],
            "open_interest": float(row["open_interest"]),
            "mark_iv": float(row["iv"]) * 100,
            "underlying_price": float(row["underlying_price"]),
        }
        for row in rows
        if row.get("iv") is not None
        and row.get("open_interest") is not None
        and row.get("underlying_price") is not None
    ]
    return {"result": result}


def rebuild_snapshot(
    asset: str,
    at: datetime,
    rows: Sequence[Mapping[str, Any]],
    rule: RangeSettings = DEFAULT_RANGE_RULE,
) -> WallRow:
    """The walls row the live recorder would have written from this snapshot, stamped `at`."""
    payload = book_summary(rows)
    return snapshot(asset, at.astimezone(UTC), lambda _url: payload, rule)


def rebuild_day(
    rows: Sequence[Mapping[str, Any]], asset: str, rule: RangeSettings = DEFAULT_RANGE_RULE
) -> list[WallRow]:
    return [rebuild_snapshot(asset, at, snap, rule) for at, snap in snapshots(rows).items()]


@dataclass(frozen=True)
class RebuildSummary:
    days: int
    rows: int
    no_chain: int
    first: date | None
    last: date | None
    per_day: dict[str, int]

    def __str__(self) -> str:
        return (
            f"{self.days} days, {self.rows} wall rows ({self.no_chain} without a chain), "
            f"{self.first} to {self.last}"
        )


def rebuild(
    root: Path, asset: str = "BTC", rule: RangeSettings = DEFAULT_RANGE_RULE
) -> RebuildSummary:
    """Every copied day → `WallStore(root)` at 60 m. Safe to run again (a day is replaced)."""
    store = WallStore(root)
    days = chain_days(root, asset)
    total = missing = 0
    per_day: dict[str, int] = {}
    for day in days:
        walls = rebuild_day(read_chain(chain_path(root, asset, day)), asset, rule)
        store.write_day(asset, day, walls, HOURLY)
        total += len(walls)
        missing += sum(1 for w in walls if w.reason is not None)
        per_day[day.isoformat()] = len(walls)
        log.info("%s: %d wall rows", day, len(walls))
    return RebuildSummary(
        len(days), total, missing, days[0] if days else None, days[-1] if days else None, per_day
    )


def load(root: Path, asset: str = "BTC") -> list[WallRow]:
    """Every rebuilt row, oldest first."""
    store = WallStore(root)
    out: list[WallRow] = []
    for day in store.days(asset).get(HOURLY, []):
        out += store.read(asset, day, HOURLY)
    return sorted(out, key=lambda w: w.time)


class WallsAt:
    """The bot's `walls_at` over the rebuilt rows: the newest row stamped at or before `now`.

    Never a row from after `now` (no look-ahead); `max_age` is how old a row may be and still
    count as fresh for C10 (the live limit is 2 minutes; hourly rows need about an hour)."""

    def __init__(self, rows: Sequence[WallRow], max_age: timedelta = timedelta(minutes=90)):
        self.rows = sorted(rows, key=lambda w: w.time)
        self.times = [w.time for w in self.rows]
        self.max_age = max_age

    def at(self, now: datetime) -> WallRow | None:
        k = bisect_right(self.times, now) - 1
        return self.rows[k] if k >= 0 else None

    def fresh(self, row: WallRow | None, now: datetime) -> bool:
        return row is not None and row.reason is None and now - row.time <= self.max_age


def shifted(row: WallRow, delta: float) -> WallRow:
    """The row with every price moved by `delta` (USD): the walls in another market's terms
    (Binance spot = the options' underlying - the basis measured at the snapshot)."""

    def mv(x: float | None) -> float | None:
        return None if x is None else x + delta

    def ranked(ws: list[RankedWall]) -> list[RankedWall]:
        return [replace(w, strike=w.strike + delta, low=w.low + delta, high=w.high + delta)
                for w in ws]  # fmt: skip

    return replace(
        row,
        spot=mv(row.spot),
        call_wall=mv(row.call_wall),
        put_wall=mv(row.put_wall),
        call_low=mv(row.call_low),
        call_high=mv(row.call_high),
        put_low=mv(row.put_low),
        put_high=mv(row.put_high),
        flip=mv(row.flip),
        call_walls=ranked(row.call_walls),
        put_walls=ranked(row.put_walls),
    )


@dataclass(frozen=True)
class Chain:
    """One snapshot's 0DTE chain as payload rows (the expiry `zero_dte` would pick at the
    snapshot), and the chain's underlying then (the last row's, as `zero_dte`)."""

    time: datetime
    expiry: datetime
    rows: tuple[dict[str, Any], ...]
    underlying: float


def next_expiry(at: datetime) -> datetime:
    """The first 08:00 UTC strictly after `at`: the live bot's 0DTE expiry (`data.zero_dte`)."""
    eight = at.astimezone(UTC).replace(hour=8, minute=0, second=0, microsecond=0)
    return eight if eight > at else eight + timedelta(days=1)


def chains(rows: Sequence[Mapping[str, Any]], dte: int = 0) -> list[Chain]:
    """The day's snapshots, each cut to one expiry.

    `dte=0`: the nearest expiry after the snapshot (the walls the replay has always used; before
    08:00 UTC that is already the next day's, the module docstring's "no same-day expiry").
    `dte=1` (research, the 1DTE study): exactly the live bot's 0DTE expiry + 1 day
    (`next_expiry(at) + 1 day`); a snapshot without it is skipped.
    """
    if dte not in (0, 1):
        raise ValueError(f"dte must be 0 or 1, not {dte}")
    out = []
    for at, snap in snapshots(rows).items():
        payload = book_summary(snap)["result"]
        expiries = [r["expiry"] for r in snap if r["expiry"] > at]
        if not payload or not expiries:
            continue
        nearest = min(expiries) if dte == 0 else next_expiry(at) + timedelta(days=1)
        names = {r["instrument"] for r in snap if r["expiry"] == nearest}
        kept = tuple(p for p in payload if p["instrument_name"] in names)
        if kept:
            out.append(Chain(at, nearest, kept, float(kept[-1]["underlying_price"])))
    return out


def load_chains(root: Path, asset: str = "BTC", dte: int = 0) -> list[Chain]:
    out: list[Chain] = []
    for day in chain_days(root, asset):
        out += chains(read_chain(chain_path(root, asset, day)), dte)
    return sorted(out, key=lambda c: c.time)


def reprice(
    chain: Chain,
    now: datetime,
    underlying: float,
    asset: str = "BTC",
    rule: RangeSettings = DEFAULT_RANGE_RULE,
) -> WallRow:
    """The live recorder's row at `now` from `chain` (as of its snapshot) at `underlying`: the
    gamma, the flip, the regime and each strike's side read at that price and time to expiry."""
    if now < chain.time:
        raise ValueError("a chain cannot be read before its snapshot")
    payload = {"result": [{**r, "underlying_price": underlying} for r in chain.rows]}
    return snapshot(asset, now, lambda _url: payload, rule)


def table_of(rows: Sequence[WallRow]) -> pa.Table:
    """For tests and ad-hoc reads: the rows in the live schema."""
    return pa.Table.from_pylist([asdict(r) for r in rows], schema=WALL_SCHEMA)
