"""The research store: long candle histories and DVOL for studies, never the live `data/`.

Layout under a git-ignored root (`research-data/` in the repo root by default):

    candles/source=binance-spot/interval=30s/date=2026-12-19/part.parquet
    candles/source=deribit-perp/interval=30s/date=2026-12-19/part.parquet
    candles/source=deribit-perp-1s/interval=1s/date=2026-12-19/part.parquet   (the same trades)
    candles/source=deribit-perp-1s-live/interval=1s/date=2026-12-20/part.parquet (the recorder's)
    dvol/currency=BTC/resolution=1h/part.parquet

A candle row has the price, the total volume and, when the source has the aggressor side
(Deribit's trades), the buy and sell volume; spot exports leave those empty. Writing a day again
replaces it (written to a temporary file, then renamed), so an import or a download can be re-run
or resumed safely.

Loading returns `Bars`: plain numpy arrays, because the studies replay hundreds of thousands of
30-second bars and a Python object per bar would be too slow.
"""

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from agentic_daytrade_lab.data.atomic import read_parquet, write_parquet, write_text
from agentic_daytrade_lab.research.live_candle import SecondBars

DEFAULT_ROOT = Path("research-data")
BINANCE_SPOT = "binance-spot"
DERIBIT_PERP = "deribit-perp"
DERIBIT_PERP_1S = "deribit-perp-1s"
"""1-second bars from the same public trades as `DERIBIT_PERP` (the owner's live-candle entry)."""
DERIBIT_PERP_1S_LIVE = "deribit-perp-1s-live"
"""1-second bars from the live recorder's raw trades (18/12 on): kept apart from the history's,
so a download never skips a day a recorder gap left incomplete."""
ONE_S = timedelta(seconds=1)

SCHEMA = pa.schema(
    [
        ("start", pa.timestamp("ms", tz="UTC")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("volume", pa.float64()),
        ("buy_volume", pa.float64()),  # null on spot exports: no aggressor side
        ("sell_volume", pa.float64()),
        ("trades", pa.int64()),
    ]
)
DVOL_SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
    ]
)

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]


def interval_label(interval: timedelta) -> str:
    seconds = int(interval.total_seconds())
    return f"{seconds // 60}m" if seconds % 60 == 0 else f"{seconds}s"


def parse_interval(label: str) -> timedelta:
    """'30s' → 30 seconds, '5m' → 5 minutes, '1h' → 1 hour."""
    number, unit = int(label[:-1]), label[-1]
    seconds = {"s": 1, "m": 60, "h": 3600}[unit]
    return timedelta(seconds=number * seconds)


# --------------------------------------------------------------------------- import and checks


def read_export(path: Path) -> pa.Table:
    """An owner's export (timestamp,open,high,low,close,volume; ISO times with an offset) as a
    table in the store's schema, the aggressor columns empty."""
    raw = pacsv.read_csv(
        path,
        convert_options=pacsv.ConvertOptions(
            column_types={
                "timestamp": pa.timestamp("ms", tz="UTC"),
                "open": pa.float64(),
                "high": pa.float64(),
                "low": pa.float64(),
                "close": pa.float64(),
                "volume": pa.float64(),
            }
        ),
    )
    n = raw.num_rows
    empty = pa.nulls(n, pa.float64())
    return pa.Table.from_arrays(
        [
            raw["timestamp"],
            raw["open"],
            raw["high"],
            raw["low"],
            raw["close"],
            raw["volume"],
            empty,
            empty,
            pa.nulls(n, pa.int64()),
        ],
        schema=SCHEMA,
    )


@dataclass(frozen=True)
class Validation:
    rows: int
    first: datetime | None
    last: datetime | None
    duplicates: int
    unsorted: int
    gaps: int
    missing_bars: int
    bad_ohlc: int
    examples: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Duplicates, disorder and impossible prices are errors; gaps are reported only."""
        return self.duplicates == 0 and self.unsorted == 0 and self.bad_ohlc == 0

    def text(self) -> str:
        return (
            f"{self.rows:,} rows {self.first} → {self.last}; duplicates {self.duplicates}, "
            f"out of order {self.unsorted}, gaps {self.gaps} ({self.missing_bars} bars missing), "
            f"bad OHLC {self.bad_ohlc}"
            + ("".join(f"\n  {e}" for e in self.examples) if self.examples else "")
        )


def validate(table: pa.Table, interval: timedelta, max_examples: int = 10) -> Validation:
    """Duplicates, order, gaps and OHLC sanity (low ≤ open, close ≤ high; prices > 0; volume
    ≥ 0) of a table in the store's schema."""
    n = table.num_rows
    if n == 0:
        return Validation(0, None, None, 0, 0, 0, 0, 0)
    ms = table["start"].cast(pa.int64()).to_numpy()
    step = int(interval.total_seconds() * 1000)
    diff = np.diff(ms)
    examples: list[str] = []
    duplicates = int(np.sum(diff == 0))
    unsorted = int(np.sum(diff < 0))
    gap_mask = diff > step
    gaps = int(np.sum(gap_mask))
    missing = int(np.sum((diff[gap_mask] // step) - 1)) if gaps else 0
    misaligned = int(np.sum(ms % step != 0))
    for i in np.flatnonzero(diff != step)[:max_examples]:
        examples.append(f"{_ms(int(ms[i]))} → {_ms(int(ms[i + 1]))}")
    o, h, lo, c, v = (table[k].to_numpy(zero_copy_only=False) for k in OHLCV)
    bad = (
        (lo > np.minimum(o, c))
        | (h < np.maximum(o, c))
        | (lo <= 0)
        | (v < 0)
        | ~np.isfinite(o + h + lo + c + v)
    )
    for i in np.flatnonzero(bad)[:max_examples]:
        examples.append(f"bad OHLC at {_ms(int(ms[i]))}: {o[i]} {h[i]} {lo[i]} {c[i]} {v[i]}")
    return Validation(
        rows=n,
        first=_ms(int(ms[0])),
        last=_ms(int(ms[-1])),
        duplicates=duplicates,
        unsorted=unsorted + misaligned,
        gaps=gaps,
        missing_bars=missing,
        bad_ohlc=int(np.sum(bad)),
        examples=examples,
    )


OHLCV = ("open", "high", "low", "close", "volume")


def _ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


# --------------------------------------------------------------------------- the store


class ResearchStore:
    def __init__(self, root: Path = DEFAULT_ROOT) -> None:
        self.root = root

    # candles
    def day_dir(self, source: str, interval: timedelta, day: date) -> Path:
        return self._candle_base(source, interval) / f"date={day.isoformat()}"

    def days(self, source: str, interval: timedelta) -> list[date]:
        base = self._candle_base(source, interval)
        found = [
            date.fromisoformat(p.parent.name.removeprefix("date="))
            for p in base.glob("date=*/part.parquet")
        ]
        return sorted(found)

    def write_table(self, source: str, interval: timedelta, table: pa.Table) -> list[Path]:
        """One file per UTC day (each replaced whole); returns the files written."""
        table = table.cast(SCHEMA)
        days = pc.cast(table["start"], pa.date32()).to_numpy()
        written = []
        for day in np.unique(days):
            day_d = date.fromisoformat(str(day))
            part = table.filter(pc.equal(pc.cast(table["start"], pa.date32()), pa.scalar(day_d)))
            path = self.day_dir(source, interval, day_d) / "part.parquet"
            write_parquet(path, part)
            written.append(path)
        return written

    def load(
        self,
        source: str,
        interval: timedelta,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> "Bars":
        """Bars starting in [start, end), oldest first (all of them by default)."""
        pattern = self._candle_base(source, interval) / "date=*" / "part.parquet"
        if not self.days(source, interval):
            return Bars.empty(interval)
        lo = start or datetime(1970, 1, 1, tzinfo=UTC)
        hi = end or datetime(2100, 1, 1, tzinfo=UTC)
        with duckdb.connect() as db:
            cols = db.execute(
                "SELECT epoch_ms(start) AS ms, open, high, low, close, volume, "
                "buy_volume, sell_volume FROM read_parquet($p, hive_partitioning = false) "
                "WHERE start >= $lo AND start < $hi ORDER BY start",
                {"p": str(pattern), "lo": lo, "hi": hi},
            ).fetchnumpy()
        return Bars(
            interval=interval,
            t=(np.asarray(cols["ms"], dtype=np.int64) // 1000),
            o=_floats(cols["open"]),
            h=_floats(cols["high"]),
            low=_floats(cols["low"]),
            c=_floats(cols["close"]),
            v=_floats(cols["volume"]),
            buy=_floats(cols["buy_volume"]),
            sell=_floats(cols["sell_volume"]),
        )

    def load_seconds(
        self, source: str = DERIBIT_PERP_1S, start: datetime | None = None,
        end: datetime | None = None,
    ) -> SecondBars:  # fmt: skip
        """1 s bars starting in [start, end), prices only: a day is 86,400 rows, so the volumes
        the entry model does not read are left on disk."""
        pattern = self._candle_base(source, ONE_S) / "date=*" / "part.parquet"
        if not self.days(source, ONE_S):
            return SecondBars.empty()
        lo = start or datetime(1970, 1, 1, tzinfo=UTC)
        hi = end or datetime(2100, 1, 1, tzinfo=UTC)
        with duckdb.connect() as db:
            cols = db.execute(
                "SELECT epoch_ms(start) AS ms, open, high, low, close "
                "FROM read_parquet($p, hive_partitioning = false) "
                "WHERE start >= $lo AND start < $hi ORDER BY start",
                {"p": str(pattern), "lo": lo, "hi": hi},
            ).fetchnumpy()
        return SecondBars(
            t=np.asarray(cols["ms"], dtype=np.int64) // 1000,
            o=_floats(cols["open"]),
            h=_floats(cols["high"]),
            low=_floats(cols["low"]),
            c=_floats(cols["close"]),
        )

    # DVOL
    def dvol_path(self, currency: str = "BTC") -> Path:
        return self.root / "dvol" / f"currency={currency}" / "resolution=1h" / "part.parquet"

    def write_dvol(
        self, rows: Sequence[tuple[int, float, float, float, float]], currency: str
    ) -> Path:
        ordered = sorted({r[0]: r for r in rows}.values())
        table = pa.Table.from_arrays(
            [
                pa.array([r[0] for r in ordered], pa.timestamp("ms", tz="UTC")),
                *(pa.array([float(r[k]) for r in ordered], pa.float64()) for k in range(1, 5)),
            ],
            schema=DVOL_SCHEMA,
        )
        path = self.dvol_path(currency)
        write_parquet(path, table)
        return path

    def load_dvol(self, currency: str = "BTC") -> tuple[Ints, Floats]:
        """(hour start in epoch seconds, DVOL close), oldest first; empty if not downloaded."""
        path = self.dvol_path(currency)
        if not path.exists():
            return np.zeros(0, np.int64), np.zeros(0, np.float64)
        table = read_parquet(path)
        t = table["time"].cast(pa.int64()).to_numpy() // 1000
        return np.asarray(t, np.int64), _floats(table["close"].to_numpy())

    def _candle_base(self, source: str, interval: timedelta) -> Path:
        return self.root / "candles" / f"source={source}" / f"interval={interval_label(interval)}"


def _floats(values: object) -> Floats:
    arr = np.ma.filled(np.ma.asarray(values, dtype=np.float64), np.nan)
    return np.asarray(arr, dtype=np.float64)


RESULTS_START = "<!-- results:start -->"
RESULTS_END = "<!-- results:end -->"

Finding = dict[str, Any]


def finding(
    name: str,
    value: float | None,
    unit: str,
    n: int | None = None,
    low: float | None = None,
    high: float | None = None,
    note: str | None = None,
) -> Finding:
    """One headline number for the analyst's JSON summary (#180, `analyst/studies.py`)."""

    def num(x: float | None) -> float | None:
        return None if x is None or not math.isfinite(x) else round(float(x), 4)

    return {
        "name": name,
        "value": num(value),
        "unit": unit,
        "n": n,
        "low": num(low),
        "high": num(high),
        "note": note,
    }


def write_report(report: Path, results: str, summary: Mapping[str, Any]) -> None:
    """The results block of `report` (Markdown, for people) rewritten, and the JSON summary
    beside it (`<name>.json`, for the analyst), both atomically."""
    doc = report.read_text() if report.exists() else f"{RESULTS_START}\n{RESULTS_END}\n"
    start = doc.index(RESULTS_START) + len(RESULTS_START)
    write_text(report, f"{doc[:start]}\n{results}\n{doc[doc.index(RESULTS_END) :]}")
    body = {"updated": date.today().isoformat(), "doc": str(report), **summary}
    write_text(report.with_suffix(".json"), json.dumps(body, indent=2, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- bars in memory


@dataclass(frozen=True)
class Bars:
    """Candles as arrays: `t` the start in epoch seconds; buy/sell NaN when the source has no
    aggressor side."""

    interval: timedelta
    t: Ints
    o: Floats
    h: Floats
    low: Floats
    c: Floats
    v: Floats
    buy: Floats
    sell: Floats

    @staticmethod
    def empty(interval: timedelta) -> "Bars":
        z = np.zeros(0, np.float64)
        return Bars(interval, np.zeros(0, np.int64), z, z, z, z, z, z, z)

    def __len__(self) -> int:
        return len(self.t)

    @property
    def seconds(self) -> int:
        return int(self.interval.total_seconds())

    @property
    def has_aggressor(self) -> bool:
        return len(self.buy) > 0 and bool(np.all(np.isfinite(self.buy)))

    def slice(self, a: int, b: int) -> "Bars":
        return Bars(
            self.interval,
            self.t[a:b],
            self.o[a:b],
            self.h[a:b],
            self.low[a:b],
            self.c[a:b],
            self.v[a:b],
            self.buy[a:b],
            self.sell[a:b],
        )

    def between(self, start: datetime, end: datetime) -> "Bars":
        a = int(np.searchsorted(self.t, int(start.timestamp())))
        b = int(np.searchsorted(self.t, int(end.timestamp())))
        return self.slice(a, b)


def aggregate(bars: Bars, interval: timedelta) -> tuple[Bars, Ints]:
    """Bigger bars from smaller ones, UTC-aligned, complete buckets only.

    Returns the bars and, for each, the index of the last small bar in it: the big bar is known
    (closed) once that small bar has closed, never before.
    """
    step = int(interval.total_seconds())
    small = bars.seconds
    if step % small:
        raise ValueError(f"{interval} is not a multiple of {bars.interval}")
    need = step // small
    if len(bars) == 0:
        return Bars.empty(interval), np.zeros(0, np.int64)
    bucket = bars.t - bars.t % step
    starts = np.flatnonzero(np.r_[True, bucket[1:] != bucket[:-1]])
    ends = np.r_[starts[1:], len(bars)]  # exclusive
    full = (ends - starts) == need
    s, e = starts[full], ends[full]
    agg = Bars(
        interval=interval,
        t=bucket[s].astype(np.int64),
        o=bars.o[s],
        h=np.maximum.reduceat(bars.h, starts)[full],
        low=np.minimum.reduceat(bars.low, starts)[full],
        c=bars.c[e - 1],
        v=np.add.reduceat(bars.v, starts)[full],
        buy=np.add.reduceat(bars.buy, starts)[full],
        sell=np.add.reduceat(bars.sell, starts)[full],
    )
    return agg, (e - 1).astype(np.int64)
