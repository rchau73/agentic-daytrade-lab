"""Market data on disk: Parquet partitioned by instrument and UTC day, queried with DuckDB.

Candles, walls, the walls' touch records, the day's sigma, flow and the account's equity
snapshots (#155) each have their own store below.

Layout: `<root>/candles/interval=30s/instrument=BTC-PERPETUAL/date=2026-12-17/part.parquet`.
Writing a day again replaces it, so a backfill can be re-run safely. Every write is atomic
(`atomic.py`, #176): a temporary file beside the target, then `os.replace`, so the bot, the
monitor and the books, reading while a recorder writes, see the old file or the new one.
"""

import contextlib
import json
import shutil
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa

from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import (
    FLOW_SCHEMA,
    FlowRow,
    flow_age,
    row_from_dict,
    row_to_dict,
)
from agentic_daytrade_lab.data.sigma import SIGMA_SCHEMA, SigmaRow
from agentic_daytrade_lab.data.touches import TOUCH_SCHEMA, WallTouch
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
            atomic.write_parquet(path, _table(group))  # readers never see half a file (#176)
            written.append(path)
        return written

    def read(
        self, instrument: str, interval: timedelta, start: datetime, end: datetime
    ) -> list[Candle]:
        """Candles that start in [start, end), oldest first.

        Only the days that can hold them are read, each through one open file
        (`atomic.read_parquet`): a recorder replacing today's file mid-read never mixes two
        versions of it (#176).
        """
        tables = []
        first, last = start.astimezone(UTC).date(), end.astimezone(UTC).date()
        for folder in sorted(self._dir(instrument, interval, None).glob("date=*")):
            try:
                day = date.fromisoformat(folder.name.removeprefix("date="))
            except ValueError:
                continue
            if not first <= day <= last:
                continue
            for path in sorted(folder.glob("*.parquet")):
                with contextlib.suppress(FileNotFoundError):  # retention removed it meanwhile
                    tables.append(atomic.read_parquet(path, SCHEMA.names).cast(SCHEMA))
        if not tables:
            return []
        candles = pa.concat_tables(tables)  # noqa: F841  (the name duckdb's query reads)
        columns = ", ".join(SCHEMA.names)
        with duckdb.connect() as db:
            rows = db.execute(
                f"SELECT {columns} FROM candles "
                "WHERE start >= $start AND start < $end ORDER BY start",
                {"start": start, "end": end},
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


ONE_MINUTE = timedelta(minutes=1)


class WallStore:
    """Wall rows, one Parquet file per asset, interval and UTC day.

    Layout: `<root>/walls/BTC/2026-12-17.parquet` for the recorder's 1-minute rows, and
    `<root>/walls/BTC/5m/2026-12-17.parquet` (also `15m`, `60m`) for the coarser rows retention
    rolls up. The asset is part of the path so two bots (one asset each) can never write into
    each other's files.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date, interval: timedelta = ONE_MINUTE) -> Path:
        base = self.root / "walls" / asset
        if interval != ONE_MINUTE:
            base = base / _label(interval)
        return base / f"{day.isoformat()}.parquet"

    def append(self, row: WallRow) -> Path:
        """Add a row to its day's 1-minute file, in time order.

        The whole (small) day is rewritten, as the candle store does, so a crash can never leave
        half a file. A row for a minute already stored replaces it, so a retry adds no duplicate.
        """
        by_time = {existing.time: existing for existing in self.read(row.asset, row.time.date())}
        by_time[row.time] = row
        return self.write_day(row.asset, row.time.date(), [by_time[t] for t in sorted(by_time)])

    def write_day(
        self, asset: str, day: date, rows: Sequence[WallRow], interval: timedelta = ONE_MINUTE
    ) -> Path:
        """Replace one day's file at one interval with `rows` (written whole, then renamed)."""
        path = self.path(asset, day, interval)
        atomic.write_parquet(
            path, pa.Table.from_pylist([asdict(r) for r in rows], schema=WALL_SCHEMA)
        )
        return path

    def read(self, asset: str, day: date, interval: timedelta = ONE_MINUTE) -> list[WallRow]:
        """The day's rows, oldest first; empty when nothing was recorded that day.

        A file written before #84 has no ranked-wall columns: its rows read with empty lists.
        """
        path = self.path(asset, day, interval)
        if not path.exists():
            return []
        return [WallRow.from_dict(raw) for raw in atomic.read_parquet(path).to_pylist()]

    def assets(self) -> list[str]:
        """Every asset with a walls folder, sorted."""
        return sorted(p.name for p in (self.root / "walls").glob("*") if p.is_dir())

    def days(self, asset: str) -> dict[timedelta, list[date]]:
        """The UTC days on disk per interval, oldest first: what retention plans from."""
        base = self.root / "walls" / asset
        out: dict[timedelta, list[date]] = {}
        for path in base.glob("*.parquet"):
            out.setdefault(ONE_MINUTE, []).append(date.fromisoformat(path.stem))
        for folder in base.glob("*/"):
            for path in folder.glob("*.parquet"):
                interval = _parse_label(folder.name)
                out.setdefault(interval, []).append(date.fromisoformat(path.stem))
        return {interval: sorted(days) for interval, days in out.items()}

    def delete_day(self, asset: str, interval: timedelta, day: date) -> None:
        """Remove one day's file at one interval (a day that is not there is fine).

        Refuses a path that resolves outside `<root>/walls`, as the candle store does.
        """
        target = self.path(asset, day, interval).resolve()
        base = (self.root / "walls").resolve()
        if not target.is_relative_to(base) or target.parent == base:
            raise ValueError(f"{target} is outside the wall store")
        target.unlink(missing_ok=True)


class TouchStore:
    """The walls' touch records (#104): one file per asset and UTC day, written once the day ended.

    Layout: `<root>/wall_touches/BTC/2026-12-18.parquet`. Writing a day again replaces it.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date) -> Path:
        return self.root / "wall_touches" / asset / f"{day.isoformat()}.parquet"

    def write(self, asset: str, day: date, touches: Sequence[WallTouch]) -> Path:
        path = self.path(asset, day)
        table = pa.Table.from_pylist([asdict(t) for t in touches], schema=TOUCH_SCHEMA)
        atomic.write_parquet(path, table)
        return path

    def read(self, asset: str, day: date) -> list[WallTouch] | None:
        """The day's records, or None when the day was never written (an empty day is [])."""
        path = self.path(asset, day)
        if not path.exists():
            return None
        return [WallTouch(**raw) for raw in atomic.read_parquet(path).to_pylist()]


class SigmaStore:
    """The day's sigma (#85): one row per asset and UTC day, written once (at 00:00, or late, #119).

    Layout: `<root>/sigma/BTC/2026-12-18.parquet`. A day with no IV has no file.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date) -> Path:
        return self.root / "sigma" / asset / f"{day.isoformat()}.parquet"

    def write(self, row: SigmaRow) -> Path:
        """Write the day's row (writing it again replaces it), via a temporary name."""
        path = self.path(row.asset, row.day)
        atomic.write_parquet(path, pa.Table.from_pylist([asdict(row)], schema=SIGMA_SCHEMA))
        return path

    def read(self, asset: str, day: date) -> SigmaRow | None:
        """The day's sigma, or None when none was recorded (no IV, or the recorder was down)."""
        path = self.path(asset, day)
        if not path.exists():
            return None
        raw = atomic.read_parquet(path).to_pylist()[0]
        iv_at = raw.get("iv_at")  # rows before #119 have neither `late` nor `iv_at`
        return SigmaRow(
            **{
                **raw,
                "time": raw["time"].astimezone(UTC),
                "late": bool(raw.get("late") or False),
                "iv_at": iv_at.astimezone(UTC) if iv_at is not None else None,
            }
        )


RAW_FLOW_SCHEMA = pa.schema(
    [
        ("received_at", pa.timestamp("us", tz="UTC")),
        ("channel", pa.string()),
        ("data", pa.string()),  # the message's `params.data`, as JSON
    ]
)


@dataclass(frozen=True)
class RawMessage:
    received_at: datetime
    channel: str
    data: str


class FlowStore:
    """Raw flow messages and per-second flow features, Parquet per instrument and UTC day.

    Layout:
    - `<root>/flow/raw/instrument=BTC-PERPETUAL/date=2026-12-18/part-<HHMMSSffffff>.parquet`
    - `<root>/flow/features/instrument=BTC-PERPETUAL/date=2026-12-18/part-<...>.parquet`
    - `<root>/flow/features/instrument=BTC-PERPETUAL/latest.json`: the last row's end, rewritten
      every second, so another process can read the flow's age for C10.
    - `<root>/flow/features/instrument=BTC-PERPETUAL/recent.parquet`: the last `RECENT` rows,
      rewritten every second with `latest.json`, so the bot (#109) reads the flow of the 30 s
      before a close as soon as it closed; the day's parts arrive only once a minute.

    A day is many small files because Parquet cannot be appended to: the recorder writes one part
    per flush (a minute) instead of rewriting a day that grows to millions of book messages. Each
    part is written to a temporary name and renamed, so a reader never sees half a file.
    """

    KINDS = ("raw", "features")

    def __init__(self, root: Path) -> None:
        self.root = root

    def write_raw(self, instrument: str, messages: Sequence[RawMessage]) -> list[Path]:
        by_day: dict[date, list[dict[str, object]]] = {}
        for m in messages:
            by_day.setdefault(m.received_at.date(), []).append(asdict(m))
        return [
            self._write_part(instrument, "raw", day, pa.Table.from_pylist(rows, RAW_FLOW_SCHEMA))
            for day, rows in sorted(by_day.items())
        ]

    def write_features(self, instrument: str, rows: Sequence[FlowRow]) -> list[Path]:
        by_day: dict[date, list[dict[str, object]]] = {}
        for row in rows:
            by_day.setdefault(row.time.date(), []).append(row_to_dict(row))
        return [
            self._write_part(instrument, "features", day, pa.Table.from_pylist(group, FLOW_SCHEMA))
            for day, group in sorted(by_day.items())
        ]

    def read_features(self, instrument: str, start: datetime, end: datetime) -> list[FlowRow]:
        """Rows whose second starts in [start, end), oldest first (DuckDB over the parts)."""
        pattern = self._dir(instrument, "features", None) / "date=*" / "*.parquet"
        if not any(pattern.parent.parent.glob("date=*/*.parquet")):
            return []
        columns = ", ".join(FLOW_SCHEMA.names)
        with duckdb.connect() as db:
            rows = db.execute(
                f"SELECT {columns} FROM read_parquet($path, hive_partitioning = false) "
                "WHERE time >= $start AND time < $end ORDER BY time",
                {"path": str(pattern), "start": start, "end": end},
            ).fetchall()
        out = []
        for values in rows:
            raw = dict(zip(FLOW_SCHEMA.names, values, strict=True))
            raw["time"] = raw["time"].astimezone(UTC)
            out.append(row_from_dict(raw))
        return out

    def read_raw(self, instrument: str, day: date) -> list[RawMessage]:
        """One day's raw messages in the order they were received: what `replay` reads."""
        parts = sorted(self._dir(instrument, "raw", day).glob("*.parquet"))
        if not parts:
            return []
        with duckdb.connect() as db:
            rows = db.execute(
                "SELECT received_at, channel, data FROM read_parquet($paths) ORDER BY received_at",
                {"paths": [str(p) for p in parts]},
            ).fetchall()
        return [RawMessage(t.astimezone(UTC), c, d) for t, c, d in rows]

    def connect(self, instrument: str) -> duckdb.DuckDBPyConnection:
        """A DuckDB connection with views `flow_features` and `flow_raw` for research SQL.

        Example: `store.connect("BTC-PERPETUAL").execute("SELECT max(cvd) FROM flow_features")`.
        A view is created only for data that exists, since DuckDB refuses an empty glob.
        """
        db = duckdb.connect()
        for kind, view in (("features", "flow_features"), ("raw", "flow_raw")):
            base = self._dir(instrument, kind, None)
            if any(base.glob("date=*/*.parquet")):
                path = str(base / "date=*" / "*.parquet").replace("'", "''")
                db.execute(
                    f"CREATE VIEW {view} AS SELECT * FROM "
                    f"read_parquet('{path}', hive_partitioning = false)"
                )
        return db

    def recent_path(self, instrument: str) -> Path:
        """`recent.parquet`: a reader can watch its modification time for a new second."""
        return self._dir(instrument, "features", None) / "recent.parquet"

    def write_recent(self, instrument: str, rows: Sequence[FlowRow]) -> None:
        """Replace the recent rows (written whole, then renamed: a reader never sees half)."""
        path = self.recent_path(instrument)
        atomic.write_parquet(
            path, pa.Table.from_pylist([row_to_dict(r) for r in rows], FLOW_SCHEMA)
        )

    def read_recent(self, instrument: str) -> list[FlowRow]:
        """The rows of the last couple of minutes, oldest first; empty when none were written."""
        path = self.recent_path(instrument)
        if not path.exists():
            return []
        out = []
        for raw in atomic.read_parquet(path).to_pylist():
            raw["time"] = raw["time"].astimezone(UTC)
            out.append(row_from_dict(raw))
        return out

    def write_latest(self, instrument: str, last_end: datetime) -> None:
        path = self._dir(instrument, "features", None) / "latest.json"
        atomic.write_text(path, json.dumps({"end": last_end.isoformat()}))

    def age(self, instrument: str, now: datetime) -> timedelta | None:
        """The flow's age at `now` (C10), from `latest.json`; None when nothing was recorded."""
        path = self._dir(instrument, "features", None) / "latest.json"
        if not path.exists():
            return None
        return flow_age(datetime.fromisoformat(json.loads(path.read_text())["end"]), now)

    def instruments(self, kind: str) -> list[str]:
        found = (self.root / "flow" / kind).glob("instrument=*")
        return sorted(p.name.removeprefix("instrument=") for p in found)

    def days(self, instrument: str, kind: str) -> list[date]:
        found = self._dir(instrument, kind, None).glob("date=*")
        return sorted(date.fromisoformat(p.name.removeprefix("date=")) for p in found)

    def day_size(self, instrument: str, kind: str, day: date) -> int:
        """The bytes of one day's files (0 for a missing day): what deleting it frees (#240)."""
        folder = self._dir(instrument, kind, day)
        return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())

    def delete_day(self, instrument: str, kind: str, day: date) -> None:
        """Remove one day (a missing day is fine); refuses a path outside `<root>/flow/<kind>`."""
        target = self._dir(instrument, kind, day).resolve()
        base = (self.root / "flow" / kind).resolve()
        if kind not in self.KINDS or target == base or not target.is_relative_to(base):
            raise ValueError(f"{target} is outside the flow store")
        shutil.rmtree(target, ignore_errors=True)

    def _write_part(self, instrument: str, kind: str, day: date, table: pa.Table) -> Path:
        first = table.column(0)[0].as_py()
        folder = self._dir(instrument, kind, day)
        path = folder / f"part-{first:%H%M%S%f}.parquet"
        atomic.write_parquet(path, table, compression="zstd")
        return path

    def _dir(self, instrument: str, kind: str, day: date | None) -> Path:
        base = self.root / "flow" / kind / f"instrument={instrument}"
        return base if day is None else base / f"date={day.isoformat()}"


EQUITY_SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("currency", pa.string()),
        ("equity_coin", pa.float64()),
        ("balance_coin", pa.float64()),
        ("index_usd", pa.float64()),
        ("open_pnl_coin", pa.float64()),
        ("open_pnl_usd", pa.float64()),
    ]
)


@dataclass(frozen=True)
class EquitySnapshot:
    """The account at one minute (#155), read with the monitor's read-only key.

    `equity_coin` is Deribit's margin balance (open P&L included); `balance_coin` the same less
    the open position's floating P&L (equal to it when flat). `index_usd` is the coin's Deribit
    index at the reading: the equity in USD is `equity_coin` x `index_usd`. None: not read.
    """

    time: datetime
    currency: str
    equity_coin: float
    balance_coin: float
    index_usd: float | None
    open_pnl_coin: float | None
    open_pnl_usd: float | None

    @property
    def equity_usd(self) -> float | None:
        return None if self.index_usd is None else self.equity_coin * self.index_usd


class AccountStore:
    """The account's equity snapshots (#155), one a minute, one Parquet file per asset and UTC day.

    Layout: `<root>/account/BTC/date=2026-12-18/part.parquet`. The day is small (1,440 rows at
    most): each snapshot rewrites it whole, via a temporary name, so a crash never leaves half a
    file; a snapshot for a minute already stored replaces it. Retention deletes a day past two
    years (`retention.clean_account`).
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, asset: str, day: date) -> Path:
        return self.root / "account" / asset / f"date={day.isoformat()}" / "part.parquet"

    def append(self, asset: str, snapshot: EquitySnapshot) -> Path:
        minute = snapshot.time.replace(second=0, microsecond=0)
        day = snapshot.time.astimezone(UTC).date()
        rows = {s.time.replace(second=0, microsecond=0): s for s in self.read_day(asset, day)}
        rows[minute] = snapshot
        return self.write_day(asset, day, [rows[t] for t in sorted(rows)])

    def write_day(self, asset: str, day: date, snapshots: Sequence[EquitySnapshot]) -> Path:
        """Replace one day's file with `snapshots` (written whole, then renamed)."""
        path = self.path(asset, day)
        table = pa.Table.from_pylist([asdict(s) for s in snapshots], schema=EQUITY_SCHEMA)
        atomic.write_parquet(path, table)
        return path

    def read_day(self, asset: str, day: date) -> list[EquitySnapshot]:
        """The day's snapshots, oldest first; empty when none was taken that day."""
        path = self.path(asset, day)
        if not path.exists():
            return []
        return [
            EquitySnapshot(**{**raw, "time": raw["time"].astimezone(UTC)})
            for raw in atomic.read_parquet(path).to_pylist()
        ]

    def read(self, asset: str, start: datetime, end: datetime) -> list[EquitySnapshot]:
        """The snapshots in [start, end), oldest first, reading only the days in between."""
        out: list[EquitySnapshot] = []
        for day in self.days(asset):
            if start.date() <= day <= end.date():
                out.extend(s for s in self.read_day(asset, day) if start <= s.time < end)
        return out

    def assets(self) -> list[str]:
        return sorted(p.name for p in (self.root / "account").glob("*") if p.is_dir())

    def days(self, asset: str) -> list[date]:
        """The UTC days on disk, oldest first."""
        found = (self.root / "account" / asset).glob("date=*/part.parquet")
        return sorted(date.fromisoformat(p.parent.name.removeprefix("date=")) for p in found)

    def delete_day(self, asset: str, day: date) -> None:
        """Remove one day (a missing day is fine); refuses a path outside `<root>/account`."""
        target = self.path(asset, day).parent.resolve()
        base = (self.root / "account").resolve()
        if target == base or not target.is_relative_to(base):
            raise ValueError(f"{target} is outside the account store")
        shutil.rmtree(target, ignore_errors=True)
