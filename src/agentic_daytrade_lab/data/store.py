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
import pyarrow.compute as pc
import pyarrow.parquet as pq

from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import (
    FLOW_SCHEMA,
    FlowRow,
    flow_age,
    row_from_dict,
    row_to_dict,
)
from agentic_daytrade_lab.data.health import latest_confirmed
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
        # One thread: the bot calls this several times a second while a close is awaited, and
        # each connection would otherwise start (and stop) a thread per core for a tiny table.
        with duckdb.connect(config={"threads": 1}) as db:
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


DTE1_WALLS = "walls_1dte"
"""The 1DTE walls' folder (PRD v3.50): `<root>/walls_1dte/BTC/2026-12-31.parquet`, the same rows
as the 0DTE walls. Only the 1DTE shadow reads them; nothing the bot trades does."""


class WallStore:
    """Wall rows, one Parquet file per asset, interval and UTC day.

    Layout: `<root>/walls/BTC/2026-12-17.parquet` for the recorder's 1-minute rows, and
    `<root>/walls/BTC/5m/2026-12-17.parquet` (also `15m`, `60m`) for the coarser rows retention
    rolls up. The asset is part of the path so two bots (one asset each) can never write into
    each other's files.
    """

    def __init__(self, root: Path, folder: str = "walls") -> None:
        self.root = root
        self.folder = folder  # DTE1_WALLS: the 1DTE walls in shadow (PRD v3.50), apart

    def path(self, asset: str, day: date, interval: timedelta = ONE_MINUTE) -> Path:
        base = self.root / self.folder / asset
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
        return sorted(p.name for p in (self.root / self.folder).glob("*") if p.is_dir())

    def days(self, asset: str) -> dict[timedelta, list[date]]:
        """The UTC days on disk per interval, oldest first: what retention plans from."""
        base = self.root / self.folder / asset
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
        base = (self.root / self.folder).resolve()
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


US = pa.timestamp("us", tz="UTC")
SPAN_CACHE = 50_000
"""Feature parts whose time range a `FlowStore` remembers: about a month of one-minute parts."""


def _time_span(path: Path) -> tuple[datetime, datetime] | None:
    """A Parquet part's min and max `time`: the footer's statistics, else the column itself."""
    try:
        with path.open("rb") as handle:
            meta = pq.read_metadata(handle)
            column = next(
                (j for j in range(meta.num_columns) if meta.schema.column(j).path == "time"), None
            )
            times: list[datetime] = []
            for i in range(meta.num_row_groups):
                group = meta.row_group(i)
                if group.num_rows == 0:
                    continue
                stats = None if column is None else group.column(column).statistics
                if stats is None or not stats.has_min_max:
                    times = []  # no statistics: read the column below
                    break
                times += [stats.min, stats.max]
            if not times and meta.num_rows > 0:
                handle.seek(0)
                table = pq.read_table(handle, columns=["time"], use_threads=False)
                times = [t for t in table.column("time").to_pylist() if t is not None]
    except FileNotFoundError:
        return None
    if not times:
        return None
    return min(times).astimezone(UTC), max(times).astimezone(UTC)


def _part_start(day_start: datetime, path: Path) -> datetime:
    """When a part's first message was received, from its name `part-<HHMMSSffffff>.parquet`
    (`FlowStore._write_part`); the day's start for any other name, so it is never ruled out."""
    try:
        clock = datetime.strptime(path.stem.removeprefix("part-"), "%H%M%S%f")
    except ValueError:
        return day_start
    return day_start.replace(
        hour=clock.hour, minute=clock.minute, second=clock.second, microsecond=clock.microsecond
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
    - `<root>/flow/features/instrument=BTC-PERPETUAL/latest.json`: the last row's `end` and
      `confirmed`, when the recorder last confirmed it was up to date with the exchange (PRD
      v3.47), rewritten every 250 ms: another process reads the flow's age for C10 from it.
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
        self._spans: dict[tuple[Path, int, int], tuple[datetime, datetime] | None] = {}
        """Each feature part's time range (`_time_span`), read once: parts are immutable."""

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
        """Rows whose second starts in [start, end), oldest first.

        Only the parts that can hold them are read: the days in [start, end), and in each day the
        parts whose time range (from the footer, cached: a part never changes once written)
        meets [start, end). The bot's shadow runner calls this at a 30 s close when
        `recent.parquet` no longer covers it: a scan of every part of every day there took
        seconds and, falling behind, ran back to back. Each part is read in this thread
        (`use_threads=False`): a few small files gain nothing from a thread pool.
        """
        first, last = start.astimezone(UTC), end.astimezone(UTC)
        if first >= last:
            return []
        parts = [
            path
            for day in self.days(instrument, "features")
            if first.date() <= day <= (last - timedelta(microseconds=1)).date()
            for path in sorted(
                self._dir(instrument, "features", day).glob("*.parquet"), key=lambda p: p.name
            )
        ]
        rows: list[FlowRow] = []
        for path in parts:
            span = self._time_span(path)
            if span is None or span[1] < first or span[0] >= last:
                continue
            with contextlib.suppress(FileNotFoundError):  # retention removed it meanwhile
                table = atomic.read_parquet(path, FLOW_SCHEMA.names, use_threads=False)
                times = table.column("time").cast(US)  # exact: the bounds may carry microseconds
                inside = pc.and_(
                    pc.greater_equal(times, pa.scalar(first, US)),
                    pc.less(times, pa.scalar(last, US)),
                )
                for raw in table.filter(inside).to_pylist():  # only the window's rows to Python
                    time = raw["time"]
                    if time is not None and first <= time.astimezone(UTC) < last:
                        raw["time"] = time.astimezone(UTC)
                        rows.append(row_from_dict(raw))
        rows.sort(key=lambda r: r.time)
        return rows

    def _time_span(self, path: Path) -> tuple[datetime, datetime] | None:
        """The part's first and last `time`, from its footer's statistics (else its column);
        None for an empty or vanished part. Cached by path, size and modification time."""
        try:
            stat = path.stat()
        except FileNotFoundError:
            return None
        key = (path, stat.st_size, stat.st_mtime_ns)
        if key in self._spans:
            return self._spans[key]
        span = _time_span(path)
        if len(self._spans) >= SPAN_CACHE:  # a long-lived reader: forget the oldest parts
            for old in list(self._spans)[: SPAN_CACHE // 2]:
                del self._spans[old]
        self._spans[key] = span
        return span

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

    def raw_parts(self, instrument: str, start: datetime, end: datetime) -> list[Path]:
        """The raw parts that can hold messages received in [start, end), oldest first (#330).

        A part holds what was received from the time in its name (its first message) until the
        next part's, or the end of its UTC day: so only the names are listed, no file is opened,
        and a 5-minute span reads about six one-minute parts. A part whose name is not a time
        is kept: it cannot be ruled out.
        """
        first, last = start.astimezone(UTC), end.astimezone(UTC)
        parts: list[Path] = []
        if first >= last:
            return parts
        day = first.date()
        while day <= (last - timedelta(microseconds=1)).date():
            day_start = datetime(day.year, day.month, day.day, tzinfo=UTC)
            named = sorted(
                (_part_start(day_start, path), path)
                for path in self._dir(instrument, "raw", day).glob("*.parquet")
            )
            for i, (begin, path) in enumerate(named):
                until = named[i + 1][0] if i + 1 < len(named) else day_start + timedelta(days=1)
                if begin < last and until > first:
                    parts.append(path)
            day += timedelta(days=1)
        return parts

    def read_raw_between(
        self, instrument: str, start: datetime, end: datetime, channel_prefix: str = ""
    ) -> list[RawMessage]:
        """The raw messages received in [start, end) whose channel starts with `channel_prefix`,
        in the order they were received; only the parts that can hold them are read (#330)."""
        parts = self.raw_parts(instrument, start, end)
        if not parts:
            return []
        with duckdb.connect() as db:
            rows = db.execute(
                "SELECT received_at, channel, data FROM read_parquet($paths) "
                "WHERE received_at >= $lo AND received_at < $hi "
                "AND starts_with(channel, $prefix) ORDER BY received_at",
                {
                    "paths": [str(p) for p in parts],
                    "lo": start,
                    "hi": end,
                    "prefix": channel_prefix,
                },
            ).fetchall()
        return [RawMessage(t.astimezone(UTC), c, d) for t, c, d in rows]

    def raw_seconds(self, instrument: str, start: datetime, end: datetime) -> list[datetime]:
        """The whole seconds in [start, end) in which a raw message was received, oldest first:
        where the recorder ran (#330). Only the parts that can hold them are read."""
        parts = self.raw_parts(instrument, start, end)
        if not parts:
            return []
        with duckdb.connect() as db:
            rows = db.execute(
                "SELECT DISTINCT date_trunc('second', received_at) AS s FROM read_parquet($paths) "
                "WHERE received_at >= $lo AND received_at < $hi ORDER BY s",
                {"paths": [str(p) for p in parts], "lo": start, "hi": end},
            ).fetchall()
        return [s.astimezone(UTC) for (s,) in rows]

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

    def write_latest(self, instrument: str, last_end: datetime, confirmed: datetime | None) -> None:
        """`confirmed` None: not confirmed yet (written as null, so no reader falls back to the
        end). Written whole, then renamed."""
        path = self._dir(instrument, "features", None) / "latest.json"
        payload = {
            "end": last_end.isoformat(),
            "confirmed": None if confirmed is None else confirmed.isoformat(),
        }
        atomic.write_text(path, json.dumps(payload))

    def age(self, instrument: str, now: datetime) -> timedelta | None:
        """The flow's age at `now` (C10, PRD v3.47: since the last confirmation), from
        `latest.json`; None when nothing was recorded or confirmed."""
        path = self._dir(instrument, "features", None) / "latest.json"
        if not path.exists():
            return None
        return flow_age(latest_confirmed(json.loads(path.read_text())), now)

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
