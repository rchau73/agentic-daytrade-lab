"""Candles on disk: Parquet partitioned by instrument and UTC day, queried with DuckDB.

Layout: `<root>/candles/interval=30s/instrument=BTC-PERPETUAL/date=2026-12-17/part.parquet`.
Writing a day again replaces it, so a backfill can be re-run safely.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.data.candles import Candle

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

    def _dir(self, instrument: str, interval: timedelta, day: date | None) -> Path:
        base = self.root / "candles" / f"interval={_label(interval)}" / f"instrument={instrument}"
        return base if day is None else base / f"date={day.isoformat()}"


def _label(interval: timedelta) -> str:
    seconds = int(interval.total_seconds())
    return f"{seconds // 60}m" if seconds % 60 == 0 else f"{seconds}s"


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
