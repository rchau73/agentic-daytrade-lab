"""BTC and traditional markets (#217): rolling correlations, BTC's beta and a regime flag.

The owner's view: the ETFs and the institutions have tied BTC's cycle to the traditional markets.
This tracks it, read only: nothing in the bot, the shadow or `trading/` reads it (a test checks).

**Data, free and daily.** FRED's public CSV, no key (`fredgraph.csv?id=<series>`): the S&P 500
(SP500), the Nasdaq-100 (NASDAQ100), the broad dollar index (DTWEXBGS), the VIX (VIXCLS) and the
US 10-year yield (DGS10). Gold: COMEX gold futures (front month, `GC=F`) from Yahoo Finance's
public chart endpoint, no key. It is unofficial: when it fails the others go on and the summary
says gold is missing. One request per series, a plain generic User-Agent (FRED refuses some
custom ones), a pause between series, a few retries with a growing wait.

BTC's daily closes come from our own candles: the close at the US close (16:00 New York time,
the same moment as the stocks') and at 00:00 UTC, both stored. The bot's live candle store
(`data/`, the perpetual, rolled up to 1 h past 182 days) first, then the Binance spot 5 min
research store; a close already stored is kept.

**Measures, on US trading days** (the days the S&P 500 or the Nasdaq-100 has a close). A day's
move is the log return from the previous trading day's close (the yield: the change in
percentage points). BTC's move is from the previous US close to this one, so a Monday holds
the weekend. Rolling Pearson correlations over the last 30 and 90 trading days (at least 80 % of
the window present), BTC's beta to the Nasdaq-100 (cov / var), and the **regime flag** on the
30-day correlation with the Nasdaq-100: a *cross* when it crosses +0.5 or -0.5, a *jump* when
it moves by more than 0.3 in 10 trading days (2 weeks; flagged on the first day of a run).
Also the same-day reaction to large equity moves: the days the Nasdaq-100 moved more than 2 %.

**Store** (`<research root>/cross_asset/`, written only here):

    cross_asset/series=SP500/part.parquet       day, value, source (one row a close)
    cross_asset/series=BTC_NY/part.parquet      BTC at 16:00 New York time
    cross_asset/series=BTC_UTC/part.parquet     BTC at 00:00 UTC (the UTC day's close)
    cross_asset/summary.json                    `MarketSummary`: what the page and analyst read

    adl-research markets [--data-root data]      # the daily job: fetch, append, summarise
"""

import csv
import io
import json
import logging
import math
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pyarrow as pa
from pydantic import ValidationError

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data.atomic import read_parquet, write_parquet, write_text
from agentic_daytrade_lab.monitor.schema import (
    AnalystMarkets,
    MarketBigMove,
    MarketBigMoves,
    MarketData,
    MarketFlag,
    MarketPoint,
    MarketRegime,
    MarketSeries,
    MarketSummary,
)

log = logging.getLogger(__name__)

NEW_YORK = ZoneInfo("America/New_York")
US_CLOSE_HOUR = 16
USER_AGENT = "Mozilla/5.0"
"""Generic on purpose: no name, no address. FRED's edge refuses some custom agents."""
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
GOLD_URL = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F"

WINDOWS = (30, 90)
MIN_SHARE = 0.8
"""A rolling correlation needs this share of its window present."""
REGIME_LEVEL = 0.5
JUMP = 0.3
JUMP_DAYS = 10
"""2 weeks of US trading days."""
BIG_MOVE_PCT = 2.0
HISTORY_DAYS = 730
"""What the summary shows: 2 years. The fetch reaches further back for the 90-day warm-up."""
WARMUP_DAYS = 160
STALE_TRADING_DAYS = 3
PASSES = 2
"""A series refused in the first pass is asked once more after the others."""
BENCHMARK = "NASDAQ100"
BTC_NY = "BTC_NY"
BTC_UTC = "BTC_UTC"

Returns = Literal["log", "change"]


@dataclass(frozen=True)
class Market:
    id: str
    label: str
    source: str
    returns: Returns = "log"


MARKETS: tuple[Market, ...] = (
    Market("SP500", "S&P 500", "FRED SP500"),
    Market("NASDAQ100", "Nasdaq-100", "FRED NASDAQ100"),
    Market("DTWEXBGS", "Dollar index (broad)", "FRED DTWEXBGS"),
    Market("VIXCLS", "VIX", "FRED VIXCLS"),
    Market("DGS10", "US 10-year yield", "FRED DGS10", "change"),
    Market("GOLD", "Gold (COMEX futures)", "Yahoo Finance GC=F (unofficial)"),
)
FRED_IDS = tuple(m.id for m in MARKETS if m.source.startswith("FRED"))

METHOD = (
    "Daily moves on US trading days (log returns; the 10-year yield's change in points), BTC "
    "from US close (16:00 New York) to US close, so a Monday holds the weekend. Pearson "
    "correlation over the last 30 and 90 trading days (80 % of the window present); beta = "
    "cov / var against the Nasdaq-100. Regime on the 30-day correlation with the Nasdaq-100: "
    "coupled >= +0.5, inverse <= -0.5, else decoupled; a flag when it crosses +-0.5 or moves "
    "more than 0.3 in 10 trading days."
)

Closes = dict[date, float]
Fetch = Callable[[str, Mapping[str, str]], str]
"""(url, query) → the body; raises on failure."""

ROW_SCHEMA = pa.schema([("day", pa.date32()), ("value", pa.float64()), ("source", pa.string())])


# --------------------------------------------------------------------------- fetching


def http_fetch(
    timeout: float = 30,
    retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
    transport: httpx.BaseTransport | None = None,
) -> Fetch:
    """A polite GET: one client, a generic User-Agent, retries on refusals and errors with a
    growing wait (10, then 20 s). `transport` is the tests' fake network."""
    client = httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}, transport=transport)

    def fetch(url: str, query: Mapping[str, str]) -> str:
        error: Exception | None = None
        for attempt in range(retries):
            try:
                response = client.get(url, params=dict(query))
                response.raise_for_status()
                return response.text
            except httpx.HTTPError as caught:
                error = caught
                if isinstance(caught, httpx.HTTPStatusError):
                    error = RuntimeError(f"HTTP {caught.response.status_code}")
                if attempt + 1 < retries:
                    wait = 10.0 * 2**attempt
                    log.warning("%s: %s; retrying in %.0f s", url, error, wait)
                    sleep(wait)
        raise RuntimeError(f"{url}: gave up after {retries} attempts ({error})")

    return fetch


def parse_fred(text: str, series: str) -> Closes:
    """FRED's CSV (`observation_date,<id>`; an empty or '.' value is a day without one)."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or len(rows[0]) != 2 or rows[0][1] != series:
        raise ValueError(f"FRED {series}: not its CSV ({text[:60]!r})")
    out: Closes = {}
    for row in rows[1:]:
        if len(row) != 2 or row[1].strip() in ("", "."):
            continue
        value = float(row[1])
        if math.isfinite(value):
            out[date.fromisoformat(row[0])] = value
    return out


def fetch_fred(fetch: Fetch, series: str, start: date) -> Closes:
    return parse_fred(fetch(FRED_URL, {"id": series, "cosd": start.isoformat()}), series)


def parse_gold(text: str, today: date) -> Closes:
    """Yahoo's chart JSON: a bar's time is its trading day's start in New York. Today's bar is
    still trading, so it is left for tomorrow's run."""
    body = json.loads(text)
    result = (body.get("chart") or {}).get("result") or []
    if not result:
        raise ValueError(f"gold: no chart in the answer ({text[:60]!r})")
    chart = result[0]
    times = chart.get("timestamp") or []
    closes = chart["indicators"]["quote"][0].get("close") or []
    out: Closes = {}
    for ts, close in zip(times, closes, strict=False):
        if close is None or not math.isfinite(float(close)):
            continue
        day = datetime.fromtimestamp(int(ts), NEW_YORK).date()
        if day < today:
            out[day] = float(close)
    return out


def fetch_gold(fetch: Fetch, start: date, today: date) -> Closes:
    first = int(datetime(start.year, start.month, start.day, tzinfo=UTC).timestamp())
    last = int(datetime(today.year, today.month, today.day, tzinfo=UTC).timestamp()) + 86_400
    query = {"period1": str(first), "period2": str(last), "interval": "1d"}
    return parse_gold(fetch(GOLD_URL, query), today)


# --------------------------------------------------------------------------- BTC's closes


def us_close(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, US_CLOSE_HOUR, tzinfo=NEW_YORK)


def utc_close(day: date) -> datetime:
    """The UTC day's close: 00:00 UTC of the next day."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(days=1)


def closes_at(
    starts: Sequence[int] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    interval_s: int,
    targets: Mapping[date, datetime],
    tolerance_s: int = 900,
) -> Closes:
    """Each target's price: the close of the last candle that ended at or before it, if it ended
    within `tolerance_s` (a gap in the candles is no price, never an old one)."""
    t = np.asarray(starts, dtype=np.int64)
    c = np.asarray(closes, dtype=np.float64)
    if len(t) == 0:
        return {}
    ends = t + interval_s
    out: Closes = {}
    for day, at in targets.items():
        ts = int(at.timestamp())
        i = int(np.searchsorted(ends, ts, side="right")) - 1
        if i >= 0 and ts - int(ends[i]) <= tolerance_s and math.isfinite(float(c[i])):
            out[day] = float(c[i])
    return out


def btc_closes(
    starts: Sequence[int] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    interval_s: int,
    days: Iterable[date],
) -> tuple[Closes, Closes]:
    """(at the US close, at 00:00 UTC) of each day the candles reach."""
    wanted = list(days)
    ny = closes_at(starts, closes, interval_s, {d: us_close(d) for d in wanted})
    utc = closes_at(starts, closes, interval_s, {d: utc_close(d) for d in wanted})
    return ny, utc


def live_btc(
    data_root: Path, first: date, last: date, instrument: str = "BTC-PERPETUAL"
) -> tuple[Closes, Closes]:
    """BTC's closes from the bot's live candle store, finest interval first."""
    from agentic_daytrade_lab.data.store import CandleStore

    store = CandleStore(data_root)
    start = datetime(first.year, first.month, first.day, tzinfo=UTC)
    end = utc_close(last) + timedelta(minutes=1)
    ny: Closes = {}
    utc: Closes = {}
    for interval in (
        timedelta(seconds=30),
        timedelta(minutes=5),
        timedelta(minutes=15),
        timedelta(hours=1),
    ):
        candles = store.read(instrument, interval, start, end)
        if not candles:
            continue
        a, b = btc_closes(
            [int(k.start.timestamp()) for k in candles],
            [k.close for k in candles],
            int(interval.total_seconds()),
            _days(first, last),
        )
        ny = {**a, **ny}  # the finer interval's close wins
        utc = {**b, **utc}
    return ny, utc


def research_btc(research_root: Path, first: date, last: date) -> tuple[Closes, Closes]:
    """BTC's closes from the Binance spot 5 min research store (the 2-year backfill)."""
    from agentic_daytrade_lab.research.store import BINANCE_SPOT, ResearchStore

    store = ResearchStore(research_root)
    five = timedelta(minutes=5)
    start = datetime(first.year, first.month, first.day, tzinfo=UTC)
    bars = store.load(BINANCE_SPOT, five, start, utc_close(last) + timedelta(minutes=1))
    return btc_closes(bars.t, bars.c, 300, _days(first, last))


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=k) for k in range((last - first).days + 1)]


# --------------------------------------------------------------------------- the store


class CrossAssetStore:
    """`<research root>/cross_asset/`: one Parquet file a series, and the summary."""

    def __init__(self, root: Path) -> None:
        self.root = root

    @property
    def directory(self) -> Path:
        return self.root / "cross_asset"

    def path(self, series: str) -> Path:
        return self.directory / f"series={series}" / "part.parquet"

    @property
    def summary_path(self) -> Path:
        return self.directory / "summary.json"

    def read(self, series: str) -> Closes:
        path = self.path(series)
        if not path.exists():
            return {}
        table = read_parquet(path)
        return dict(zip(table["day"].to_pylist(), table["value"].to_pylist(), strict=True))

    def sources(self, series: str) -> dict[date, str]:
        path = self.path(series)
        if not path.exists():
            return {}
        table = read_parquet(path)
        return dict(zip(table["day"].to_pylist(), table["source"].to_pylist(), strict=True))

    def merge(self, series: str, rows: Closes, source: str, replace: bool) -> int:
        """Add closes; `replace` lets a new value overwrite a stored one (FRED revises), else
        a stored close is kept. Returns how many days were added or changed."""
        values = self.read(series)
        sources = self.sources(series)
        changed = 0
        for day, value in rows.items():
            if day in values and (not replace or values[day] == value):
                continue
            values[day], sources[day] = value, source
            changed += 1
        if changed:
            days = sorted(values)
            table = pa.Table.from_arrays(
                [
                    pa.array(days, pa.date32()),
                    pa.array([values[d] for d in days], pa.float64()),
                    pa.array([sources[d] for d in days], pa.string()),
                ],
                schema=ROW_SCHEMA,
            )
            write_parquet(self.path(series), table)
        return changed

    def write_summary(self, summary: MarketSummary) -> Path:
        write_text(self.summary_path, summary.model_dump_json(indent=1) + "\n")
        return self.summary_path

    def read_summary(self) -> MarketSummary | None:
        """None when the job has not written one; raises ValueError when it is unreadable."""
        path = self.summary_path
        if not path.is_file():
            return None
        try:
            return MarketSummary.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as error:
            raise ValueError(f"{path.name} unreadable: {error.error_count()} problems") from error


# --------------------------------------------------------------------------- the measures


def trading_days(series: Mapping[str, Closes]) -> list[date]:
    """The US trading days: the days the S&P 500 or the Nasdaq-100 has a close."""
    return sorted(set(series.get("SP500", {})) | set(series.get(BENCHMARK, {})))


def moves(closes: Closes, days: Sequence[date], returns: Returns) -> np.ndarray:
    """Each trading day's move from the previous trading day's close (NaN when either is
    missing; the first day is NaN)."""
    v = np.array([closes.get(d, np.nan) for d in days], dtype=np.float64)
    out = np.full(len(days), np.nan)
    if len(days) < 2:
        return out
    with np.errstate(divide="ignore", invalid="ignore"):
        out[1:] = np.log(v[1:] / v[:-1]) if returns == "log" else v[1:] - v[:-1]
    out[~np.isfinite(out)] = np.nan
    return out


def rolling(x: np.ndarray, y: np.ndarray, window: int, kind: Literal["corr", "beta"]) -> np.ndarray:
    """The rolling correlation of x with y (or x's beta to y) over the last `window` days, at
    each day both have a move; NaN while fewer than `MIN_SHARE` of the window are present."""
    n = len(x)
    out = np.full(n, np.nan)
    need = math.ceil(MIN_SHARE * window)
    for i in range(n):
        if not (np.isfinite(x[i]) and np.isfinite(y[i])):
            continue
        a, b = x[max(0, i - window + 1) : i + 1], y[max(0, i - window + 1) : i + 1]
        ok = np.isfinite(a) & np.isfinite(b)
        if int(ok.sum()) < need:
            continue
        a, b = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
        var_b = float((b * b).sum())
        if kind == "beta":
            out[i] = float((a * b).sum()) / var_b if var_b > 0 else np.nan
            continue
        denominator = math.sqrt(float((a * a).sum()) * var_b)
        out[i] = float((a * b).sum()) / denominator if denominator > 0 else np.nan
    return out


def regime_of(corr: float | None) -> MarketRegime | None:
    if corr is None:
        return None
    if corr >= REGIME_LEVEL:
        return "coupled"
    if corr <= -REGIME_LEVEL:
        return "inverse"
    return "decoupled"


def flags(days: Sequence[date], corr: np.ndarray) -> list[MarketFlag]:
    """The regime flags on the 30-day correlation with the Nasdaq-100, oldest first: each cross
    of +-0.5, and the first day of each run of 2-week moves larger than 0.3."""
    known = [(d, float(c)) for d, c in zip(days, corr, strict=True) if np.isfinite(c)]
    out: list[MarketFlag] = []
    in_jump = False
    for i in range(1, len(known)):
        day, c = known[i]
        before = known[i - 1][1]
        for level in (REGIME_LEVEL, -REGIME_LEVEL):
            if (before - level) * (c - level) < 0 or (c == level and before != level):
                way = "above" if c > before else "below"
                text = (
                    f"30-day correlation with the Nasdaq-100 crossed {way} {level:+.1f}: {c:+.2f}"
                )
                out.append(
                    MarketFlag(
                        day=day.isoformat(),
                        kind="cross",
                        corr_30=round(c, 3),
                        change=None,
                        text=text,
                    )
                )
        jumped = False
        if i >= JUMP_DAYS:
            change = c - known[i - JUMP_DAYS][1]
            jumped = abs(change) > JUMP
            if jumped and not in_jump:
                text = (
                    f"30-day correlation with the Nasdaq-100 moved {change:+.2f} in 2 weeks "
                    f"(to {c:+.2f})"
                )
                out.append(
                    MarketFlag(
                        day=day.isoformat(),
                        kind="jump",
                        corr_30=round(c, 3),
                        change=round(change, 3),
                        text=text,
                    )
                )
        in_jump = jumped
    return out


def big_moves(
    days: Sequence[date], nasdaq: np.ndarray, btc: np.ndarray, first: date
) -> MarketBigMoves:
    """The days the Nasdaq-100 moved more than `BIG_MOVE_PCT` (simple %), and BTC's move."""
    rows: list[MarketBigMove] = []
    for day, n, b in zip(days, nasdaq, btc, strict=True):
        if day < first or not np.isfinite(n):
            continue
        pct = (math.exp(float(n)) - 1) * 100
        if abs(pct) <= BIG_MOVE_PCT:
            continue
        btc_pct = (math.exp(float(b)) - 1) * 100 if np.isfinite(b) else None
        rows.append(
            MarketBigMove(
                day=day.isoformat(),
                nasdaq_pct=round(pct, 2),
                btc_pct=None if btc_pct is None else round(btc_pct, 2),
            )
        )
    known = [m for m in rows if m.btc_pct is not None]
    down = [m.btc_pct for m in known if m.nasdaq_pct < 0 and m.btc_pct is not None]
    up = [m.btc_pct for m in known if m.nasdaq_pct > 0 and m.btc_pct is not None]
    return MarketBigMoves(
        threshold_pct=BIG_MOVE_PCT,
        days=len(rows),
        same_direction=sum(1 for m in known if (m.btc_pct or 0) * m.nasdaq_pct > 0),
        btc_median_down_pct=_r(float(np.median(down)), 2) if down else None,
        btc_median_up_pct=_r(float(np.median(up)), 2) if up else None,
        moves=rows,
    )


def summarise(
    series: Mapping[str, Closes],
    btc_ny: Closes,
    now: datetime,
    btc_source: str,
    missing: Sequence[str] = (),
    history_days: int = HISTORY_DAYS,
) -> MarketSummary:
    """The whole summary from the stored closes: pure, no file, no network."""
    days = trading_days(series)
    first = (now.astimezone(NEW_YORK).date()) - timedelta(days=history_days)
    btc = moves(btc_ny, days, "log")
    shown = [i for i, d in enumerate(days) if d >= first]
    out: list[MarketSeries] = []
    nasdaq_corr = np.full(len(days), np.nan)
    gaps = list(missing)
    for market in MARKETS:
        closes = series.get(market.id, {})
        if not closes:
            gaps.append(f"{market.label} ({market.source}): no data")
        x = moves(closes, days, market.returns)
        c30, c90 = (rolling(btc, x, w, "corr") for w in WINDOWS)
        if market.id == BENCHMARK:
            nasdaq_corr = c30
        points = [
            MarketPoint(day=days[i].isoformat(), corr_30=_r(c30[i]), corr_90=_r(c90[i]))
            for i in shown
            if np.isfinite(c30[i]) or np.isfinite(c90[i])
        ]
        last = points[-1] if points else None
        last_close = max(closes) if closes else None
        out.append(
            MarketSeries(
                id=market.id,
                label=market.label,
                source=market.source,
                returns=market.returns,
                last_close_day=last_close.isoformat() if last_close else None,
                last_value=closes[last_close] if last_close else None,
                day=last.day if last else None,
                corr_30=last.corr_30 if last else None,
                corr_90=last.corr_90 if last else None,
                points=points,
            )
        )
    nasdaq = moves(series.get(BENCHMARK, {}), days, "log")
    beta = {w: rolling(btc, nasdaq, w, "beta") for w in WINDOWS}
    known = [i for i in shown if np.isfinite(nasdaq_corr[i])]
    as_of = days[known[-1]] if known else None
    current = _r(nasdaq_corr[known[-1]]) if known else None
    all_flags = flags(days, nasdaq_corr)
    since = _regime_since(days, nasdaq_corr)
    if not btc_ny:
        gaps.append("BTC: no close at 16:00 New York time in the candles")
    return MarketSummary(
        generated_at=now,
        method=METHOD,
        first_day=days[shown[0]].isoformat() if shown else None,
        as_of=as_of.isoformat() if as_of else None,
        btc_source=btc_source,
        series=out,
        beta_30=_r(beta[30][known[-1]]) if known else None,
        beta_90=_r(beta[90][known[-1]]) if known else None,
        regime=regime_of(current),
        regime_since=since.isoformat() if since and since >= first else None,
        flags=[f for f in all_flags if date.fromisoformat(f.day) >= first],
        big_moves=big_moves(days, nasdaq, btc, first),
        missing=gaps,
    )


def _regime_since(days: Sequence[date], corr: np.ndarray) -> date | None:
    """The first day of the current regime's run."""
    known = [(d, regime_of(float(c))) for d, c in zip(days, corr, strict=True) if np.isfinite(c)]
    if not known:
        return None
    current = known[-1][1]
    since = known[-1][0]
    for day, regime in reversed(known):
        if regime != current:
            break
        since = day
    return since


def _r(value: float | np.floating | None, digits: int = 3) -> float | None:
    if value is None or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


# --------------------------------------------------------------------------- age and reading


def us_trading_days_since(
    day: date, now: datetime, holidays: Iterable[date] = NYSE_HOLIDAYS
) -> int:
    """How many US closes have happened after `day` by `now` (weekends and NYSE holidays are
    not trading days; today counts once 16:00 New York time has passed)."""
    closed = set(holidays)
    local = now.astimezone(NEW_YORK)
    last = local.date() if local.hour >= US_CLOSE_HOUR else local.date() - timedelta(days=1)
    count = 0
    d = day + timedelta(days=1)
    while d <= last:
        if d.weekday() < 5 and d not in closed:
            count += 1
        d += timedelta(days=1)
    return count


def read_markets(store: CrossAssetStore | None, now: datetime) -> MarketData:
    """What `GET /api/research/markets` answers."""
    if store is None:
        return MarketData(found=False, summary=None, trading_days_old=None, stale=False,
                          problem=None)  # fmt: skip
    try:
        summary = store.read_summary()
    except (OSError, ValueError) as error:
        return MarketData(found=False, summary=None, trading_days_old=None, stale=True,
                          problem=str(error))  # fmt: skip
    if summary is None:
        return MarketData(found=False, summary=None, trading_days_old=None, stale=False,
                          problem=None)  # fmt: skip
    old = us_trading_days_since(date.fromisoformat(summary.as_of), now) if summary.as_of else None
    return MarketData(
        found=True,
        summary=summary,
        trading_days_old=old,
        stale=old is None or old > STALE_TRADING_DAYS,
        problem=None,
    )


def week_section(store: CrossAssetStore, first: date, last: date, now: datetime) -> AnalystMarkets:
    """The weekly report's "BTC and markets": the regime now, and the flags and large equity
    moves of the week [first, last]."""
    data = read_markets(store, now)
    summary = data.summary
    if summary is None:
        why = data.problem or "no summary yet: run `adl-research markets` (the markets job)"
        return AnalystMarkets(as_of=None, stale=True, regime=None, regime_since=None,
                              corr_30=None, corr_90=None, beta_90=None, series=[], flags=[],
                              big_moves=[], missing=[why])  # fmt: skip

    def inside(day: str) -> bool:
        return first <= date.fromisoformat(day) <= last

    nasdaq = next((s for s in summary.series if s.id == BENCHMARK), None)
    missing = list(summary.missing)
    if data.stale:
        missing.append(
            f"stale: the last US close is {summary.as_of}, "
            f"{data.trading_days_old} US trading days ago"
        )
    return AnalystMarkets(
        as_of=summary.as_of,
        stale=data.stale,
        regime=summary.regime,
        regime_since=summary.regime_since,
        corr_30=nasdaq.corr_30 if nasdaq else None,
        corr_90=nasdaq.corr_90 if nasdaq else None,
        beta_90=summary.beta_90,
        series=[s.model_copy(update={"points": []}) for s in summary.series],
        flags=[f for f in summary.flags if inside(f.day)],
        big_moves=[m for m in summary.big_moves.moves if inside(m.day)],
        missing=missing,
    )


# --------------------------------------------------------------------------- the job


def update(
    store: CrossAssetStore,
    fetch: Fetch,
    now: datetime,
    data_root: Path | None,
    research_root: Path | None,
    pause: Callable[[float], None] | None = None,
    pause_s: float = 3.0,
    retry_pause_s: float = 120.0,
    history_days: int = HISTORY_DAYS,
) -> MarketSummary:
    """The daily job: fetch each series (one request each), add BTC's new closes, write the
    summary. A series that fails is named in the summary; the rest go on."""
    pause = pause or time.sleep
    today = now.astimezone(NEW_YORK).date()
    start = today - timedelta(days=history_days + WARMUP_DAYS)
    missing: list[str] = []
    pending = list(MARKETS)
    for attempt in range(PASSES):
        if attempt:
            pause(retry_pause_s)  # a refused series gets one more try, after the others
        failed: list[tuple[Market, str]] = []
        for k, market in enumerate(pending):
            if k:
                pause(pause_s)
            try:
                if market.id == "GOLD":
                    rows = fetch_gold(fetch, start, today)
                else:
                    rows = fetch_fred(fetch, market.id, start)
            except (RuntimeError, ValueError, KeyError, httpx.HTTPError) as error:
                log.warning("%s: %s", market.id, error)
                failed.append((market, str(error).splitlines()[0][:200]))
                continue
            changed = store.merge(market.id, rows, market.source, replace=True)
            log.info("%s: %d closes, %d new or revised", market.id, len(rows), changed)
        pending = [m for m, _ in failed]
        if not pending:
            break
    missing += [f"{m.label}: not updated this run ({why})" for m, why in failed]
    sources = []
    if data_root is not None:
        # the last 2 weeks: the live store keeps 30 s candles 90 days
        ny, utc = live_btc(data_root, today - timedelta(days=14), today)
        added = store.merge(BTC_NY, ny, "deribit BTC-PERPETUAL", replace=False)
        store.merge(BTC_UTC, utc, "deribit BTC-PERPETUAL", replace=False)
        log.info("BTC (live candles): %d closes, %d new", len(ny), added)
        sources.append("the bot's BTC-PERPETUAL candles")
    if research_root is not None:
        stored = store.read(BTC_NY)
        # once the 2 years are in, only the last weeks are looked at again
        since = (
            max(stored) - timedelta(days=14)
            if stored and min(stored) <= start + timedelta(days=7)
            else start
        )
        ny, utc = research_btc(research_root, since, today)
        added = store.merge(BTC_NY, ny, "binance BTCUSDT 5m", replace=False)
        store.merge(BTC_UTC, utc, "binance BTCUSDT 5m", replace=False)
        log.info("BTC (research store): %d closes, %d new", len(ny), added)
        sources.append("the Binance BTCUSDT 5 min research store")
    series = {m.id: store.read(m.id) for m in MARKETS}
    btc_source = (
        "BTC at 16:00 New York time from " + " and ".join(sources) if sources else "BTC: stored"
    )
    summary = summarise(series, store.read(BTC_NY), now, btc_source, missing, history_days)
    store.write_summary(summary)
    return summary


def text(summary: MarketSummary) -> str:
    """The summary in a few lines, for the job's log and the owner's terminal."""
    lines = [
        f"BTC and markets, as of {summary.as_of} (since {summary.first_day}); "
        f"regime {summary.regime} since {summary.regime_since}; beta to the Nasdaq-100 "
        f"{summary.beta_30} (30 d), {summary.beta_90} (90 d)"
    ]
    for s in summary.series:
        lines.append(
            f"  {s.label:<22} 30 d {_fmt(s.corr_30)}  90 d {_fmt(s.corr_90)}  ({s.day}, {s.source})"
        )
    moves_ = summary.big_moves
    lines.append(
        f"  Nasdaq-100 moves > {moves_.threshold_pct:g} %: {moves_.days} days, BTC the same way on "
        f"{moves_.same_direction}; BTC's median {moves_.btc_median_down_pct} % on the down days, "
        f"{moves_.btc_median_up_pct} % on the up days"
    )
    lines.append(f"  flags: {len(summary.flags)}")
    lines += [f"    {f.day} {f.kind}: {f.text}" for f in summary.flags]
    lines += [f"  missing: {m}" for m in summary.missing]
    return "\n".join(lines)


def _fmt(value: float | None) -> str:
    return "  n/a" if value is None else f"{value:+.2f}"
