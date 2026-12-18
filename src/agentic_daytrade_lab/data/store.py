"""Candles on disk: Parquet partitioned by instrument and UTC day, queried with DuckDB.

Layout: `<root>/candles/interval=30s/instrument=BTC-PERPETUAL/date=2026-12-17/part.parquet`.
Writing a day again replaces it, so a backfill can be re-run safely.
"""

import shutil
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.walls import WALL_SCHEMA, WallRow

SCHEMA = pa.schema(
    [
        ("start", pa.timestamp("ms", tz="UTC")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("buy_volume", pa.float64()),
        ("sell_volume", pa.float64()),
        ("trades", pa.int64()),
        ("off_book_volume", pa.float64()),
    ]
)


class CandleStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, instrument: str, candles: Sequence[Candle]) -> list[Path]:
        """Write candles, one file per UTC day; returns the files written."""
        by_day: dict[tuple[date, timedelta], list[Candle]] = {}
        for candle in candles:
            by_day.setdefault((candle.start.date(), candle.interval), []).append(candle)
        written = []
        for (day, interval), group in sorted(by_day.items()):
            path = self._dir(instrument, interval, day) / "part.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(_table(group), path)
            written.append(path)
        return written

    def read(
        self, instrument: str, interval: timedelta, start: datetime, end: datetime
    ) -> list[Candle]:
        """Candles that start in [start, end), oldest first."""
        pattern = self._dir(instrument, interval, None) / "date=*" / "*.parquet"
        if not any(pattern.parent.parent.glob("date=*/*.parquet")):
            return []
        columns = ", ".join(SCHEMA.names)
        with duckdb.connect() as db:
            rows = db.execute(
                f"SELECT {columns} FROM read_parquet($path, hive_partitioning = false) "
                "WHERE start >= $start AND start < $end ORDER BY start",
                {"path": str(pattern), "start": start, "end": end},
            ).fetchall()
        return [
            Candle(s.astimezone(UTC), interval, o, h, low, c, b, sv, n, bv)
            for s, o, h, low, c, b, sv, n, bv in rows
        ]

    def instruments(self) -> list[str]:
        """Every instrument with at least one candle file, sorted."""
        found = {p.name.removeprefix("instrument=") for p in self._glob("instrument=*")}
        return sorted(found)

    def days(self, instrument: str) -> dict[timedelta, list[date]]:
        """The UTC days on disk per interval, oldest first: what retention plans from."""
        out: dict[timedelta, list[date]] = {}
        for path in self._glob(f"instrument={instrument}/date=*"):
            interval = _parse_label(path.parent.parent.name.removeprefix("interval="))
            day = date.fromisoformat(path.name.removeprefix("date="))
            out.setdefault(interval, []).append(day)
        return {interval: sorted(days) for interval, days in out.items()}

    def delete_day(self, instrument: str, interval: timedelta, day: date) -> None:
        """Remove one day's files at one interval (a day that is not there is fine).

        Refuses a path that resolves outside `<root>/candles`: `instrument` is a free string, and
        a value like "x/../../.." must never make this delete something else.
        """
        target = self._dir(instrument, interval, day).resolve()
        base = (self.root / "candles").resolve()
        if target == base or not target.is_relative_to(base):
            raise ValueError(f"{target} is outside the candle store")
        shutil.rmtree(target, ignore_errors=True)

    def _glob(self, pattern: str) -> list[Path]:
        return sorted((self.root / "candles").glob(f"interval=*/{pattern}"))

    def _dir(self, instrument: str, interval: timedelta, day: date | None) -> Path:
        base = self.root / "candles" / f"interval={_label(interval)}" / f"instrument={instrument}"
        return base if day is None else base / f"date={day.isoformat()}"


def _label(interval: timedelta) -> str:
    seconds = int(interval.total_seconds())
    return f"{seconds // 60}m" if seconds % 60 == 0 else f"{seconds}s"


def _parse_label(label: str) -> timedelta:
    """The inverse of `_label`: '30s' → 30 seconds, '15m' → 15 minutes."""
    number, unit = int(label[:-1]), label[-1]
    return timedelta(seconds=number) if unit == "s" else timedelta(minutes=number)


def _table(candles: Sequence[Candle]) -> pa.Table:
    return pa.Table.from_pylist(
        [
            {
                "start": c.start,
                "open": c.open,
                "high": c.high,
                "low": c.low,
                "close": c.close,
                "buy_volume": c.buy_volume,
                "sell_volume": c.sell_volume,
                "trades": c.trades,
                "off_book_volume": c.off_book_volume,
            }
            for c in candles
        ],
        schema=SCHEMA,
    )


class WallStore:
    """One wall row per minute, one Parquet file per asset and UTC day.

    Layout: `<root>/walls/BTC/2026-12-17.parquet`. The asset is part of the path so two bots (one
    asset each) can never write into each other's files.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date) -> Path:
        return self.root / "walls" / asset / f"{day.isoformat()}.parquet"

    def append(self, row: WallRow) -> Path:
        """Add a row to its day's file, in time order.

        The whole (small) day is rewritten, as the candle store does, so a crash can never leave
        half a file. A row for a minute already stored replaces it, so a retry adds no duplicate.
        """
        path = self.path(row.asset, row.time.date())
        by_time = {existing.time: existing for existing in self.read(row.asset, row.time.date())}
        by_time[row.time] = row
        ordered = [by_time[time] for time in sorted(by_time)]
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist([asdict(r) for r in ordered], schema=WALL_SCHEMA), path)
        return path

    def read(self, asset: str, day: date) -> list[WallRow]:
        """The day's rows, oldest first; empty when nothing was recorded that day."""
        path = self.path(asset, day)
        if not path.exists():
            return []
        return [WallRow(**raw) for raw in pq.read_table(path).to_pylist()]
