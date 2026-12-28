"""`GET /api/macro` (#350): the macro panes under the 5 min chart, read only. Context, not a
signal (until the cross-asset study).

Each pane's series and where its 5-minute bars come from today:

- **DVOL**: Deribit's BTC DVOL index, from the same public endpoint the books read it from
  (`public/get_volatility_index_data`, mainnet, no key), at its 1-minute resolution, built here
  into 5-minute bars. Nothing records DVOL in the data volume at that grain (the books keep one
  daily close, the research store an hourly download the monitor does not mount), so the monitor
  asks Deribit: at most once a minute, only the minutes it has not yet got (`DvolFeed`), never
  more than `DVOL_KEEP` back.
- **VIX**: TradingView's `tv/VIX` (ADR 0010, `data/tvbars.py`) once alerts arrive; until then
  UVXY's index price from the cross-asset recorder (`xmarkets/UVXYUSDT`, #328), labelled
  "UVXY (VIX proxy)", on its own scale (USD, not index points).
- **DXY**: TradingView's real `tv/DXY`; while it has sent no bar for `TV_STALE` (15 minutes)
  with its market open, the synthetic DXY of the recorder's three FX legs (`xmarkets.dxy_log`),
  labelled "synthetic". The synthetic one is a log level whose level means nothing (its caveat):
  it is sent as % from the window's first bar, so its differences are the dollar's % moves.
- **US yields** 2y, 5y, 10y: `tv/US02Y`, `tv/US05Y`, `tv/US10Y` only (no proxy).
- **ETF volume**: IBIT and FBTC 5-minute volume (shares), `tv/IBIT`, `tv/FBTC` only (#353).

A source that has never sent a bar is **waiting**, said in words (`MacroSeries.waiting`): the
pane shows that, not a line. **Missing stays missing** (AGENTS.md rule 11): a 5-minute bucket
with no bar is not in the list, a minute missing inside one is not filled.

**Market hours** (`open_market` on each bar, `market_open` now): VIX 03:15-16:15 New York on an
NYSE trading day; the ETFs and UVXY the NYSE cash session (09:30-16:00, 11:30-18:00 BRT in the
southern summer); DXY and the yields CME-like hours (Sunday 18:00 to Friday 17:00 New York, less
the 17:00 break), the synthetic DXY FX hours; DVOL never closes. Approximations: early closes
and the bond market's own holidays are not modelled. A closed bar takes no part in rho, and while
the market is closed no rho is shown.

**Bounded.** A window is at most `MAX_WINDOW` (2 days), and rho's 24 h before its end: only those
UTC days' files are read, each cached by its size and mtime (`_DayCache`, `CACHE_FILES` files), so
a poll reads again only today's files when they changed. The route reads them in a thread.
"""

import asyncio
import logging
import math
import threading
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from agentic_daytrade_lab.data.candles import bucket_start
from agentic_daytrade_lab.data.deribit import MAINNET, to_ms
from agentic_daytrade_lab.data.tvbars import TvBar, TvStore
from agentic_daytrade_lab.data.xmarkets import (
    DXY_WEIGHTS,
    NEW_YORK,
    ONE_MINUTE,
    XBar,
    XmarketStore,
    cme_open,
    fx_open,
    is_us_trading_day,
    synthetic_dxy,
    us_cash_open,
)
from agentic_daytrade_lab.monitor.schema import (
    MacroBar,
    MacroData,
    MacroKind,
    MacroPane,
    MacroSeries,
    MacroSource,
    MacroSpan,
)

log = logging.getLogger(__name__)

FIVE_MINUTES = timedelta(minutes=5)
DEFAULT_WINDOW = timedelta(days=1)
MAX_WINDOW = timedelta(days=2)
RHO_WINDOW = timedelta(hours=24)
MIN_RHO_N = 24
"""rho needs at least this many 5-minute return pairs (two hours of an open market)."""
TV_STALE = timedelta(minutes=15)
"""A TradingView bar arrives at each 5-minute close: three missed is stale, and DXY falls back."""
RECORDED_STALE = timedelta(minutes=10)
"""DVOL and the recorder's bars come every minute: two 5-minute bars missed is stale."""
CACHE_FILES = 64
"""Day files kept parsed: 8 symbols x 3 days, the three DXY legs and UVXY, with room to spare."""
DVOL_KEEP = timedelta(days=3)
DVOL_REFRESH = timedelta(seconds=60)
DVOL_PAGE = 1000
"""Deribit answers at most 1,000 points a call and a `continuation` for the older ones."""

WAITING_TV = "waiting for TradingView alerts (docs/operations/tradingview-webhook.md)"
UVXY = "UVXYUSDT"
PROXY_NOTE = (
    "UVXY (VIX proxy): a leveraged ETF on VIX futures, from Binance's index price (#328), in "
    "USD on its own scale; TradingView's VIX replaces it once its alerts arrive."
)
SYNTHETIC_NOTE = (
    "Synthetic DXY: EURUSD, USDJPY and GBPUSD only (83 % of the basket), as % from the window's "
    "first bar; its level is not the DXY. TradingView's DXY replaces it once its alerts arrive."
)
DVOL_NOTE = "Deribit's DVOL index, 1-minute points from its public API, as 5-minute bars."


# --------------------------------------------------------------------------- market hours


def vix_open(t: datetime) -> bool:
    """Cboe's VIX hours: 03:15-16:15 New York on an NYSE trading day."""
    local = t.astimezone(NEW_YORK)
    return is_us_trading_day(local.date()) and time(3, 15) <= local.time() < time(16, 15)


def always_open(t: datetime) -> bool:
    return True


Hours = Callable[[datetime], bool]


@dataclass(frozen=True)
class TvSeries:
    """One TradingView symbol of a pane."""

    key: str
    pane: MacroPane
    label: str
    kind: MacroKind
    unit: str
    hours: Hours


TV_SERIES: tuple[TvSeries, ...] = (
    TvSeries("VIX", "vix", "VIX", "price", "index pts", vix_open),
    TvSeries("DXY", "dxy", "DXY", "price", "index pts", cme_open),
    TvSeries("US02Y", "yields", "US 2y", "price", "%", cme_open),
    TvSeries("US05Y", "yields", "US 5y", "price", "%", cme_open),
    TvSeries("US10Y", "yields", "US 10y", "price", "%", cme_open),
    TvSeries("IBIT", "etf", "IBIT", "volume", "shares", us_cash_open),
    TvSeries("FBTC", "etf", "FBTC", "volume", "shares", us_cash_open),
)


# --------------------------------------------------------------------------- bars


@dataclass(frozen=True)
class Bar:
    """A 5-minute bar inside this module (`MacroBar` at the boundary)."""

    start: datetime
    open: float
    high: float | None
    low: float | None
    close: float
    volume: float | None
    open_market: bool

    @property
    def flat(self) -> bool:
        """Nothing moved in the bar: no part in rho (a closed market's prints, a frozen index)."""
        if self.high is not None and self.low is not None:
            return self.high == self.low
        return self.open == self.close


@dataclass(frozen=True)
class Minute:
    """One sub-bar to bucket: a 1-minute point of DVOL, UVXY or the synthetic DXY."""

    start: datetime
    open: float
    high: float | None
    low: float | None
    close: float
    open_market: bool


def five_minute(minutes: Iterable[Minute], now: datetime) -> list[Bar]:
    """The 5-minute bars of 1-minute points, by bucket: open of the first point present, close
    of the last, high and low over them (null if a point has none). A bucket not yet closed by
    `now` is left out (a TradingView bar arrives at its close: the panes stay alike); a bucket
    with no point is missing. `open_market`: at the bucket's first point."""
    buckets: dict[datetime, list[Minute]] = {}
    for m in sorted(minutes, key=lambda p: p.start):
        buckets.setdefault(bucket_start(m.start, FIVE_MINUTES), []).append(m)
    out = []
    for start, points in sorted(buckets.items()):
        if start + FIVE_MINUTES > now:
            continue
        highs = [p.high for p in points]
        lows = [p.low for p in points]
        out.append(
            Bar(
                start=start,
                open=points[0].open,
                high=None if None in highs else max(h for h in highs if h is not None),
                low=None if None in lows else min(v for v in lows if v is not None),
                close=points[-1].close,
                volume=None,
                open_market=points[0].open_market,
            )
        )
    return out


def tv_bars(bars: Iterable[TvBar], hours: Hours) -> list[Bar]:
    return [
        Bar(b.start, b.open, b.high, b.low, b.close, b.volume, hours(b.start))
        for b in sorted(bars, key=lambda b: b.start)
    ]


def uvxy_minutes(bars: Iterable[XBar]) -> list[Minute]:
    """UVXY's index price, minute by minute; a minute with no index update has no point."""
    out = []
    for b in bars:
        if b.index_open is None or b.index_close is None:
            continue
        out.append(
            Minute(b.start, b.index_open, b.index_high, b.index_low, b.index_close, b.in_session)
        )
    return out


def dxy_minutes(
    eurusd: Sequence[XBar], usdjpy: Sequence[XBar], gbpusd: Sequence[XBar]
) -> list[Minute]:
    """The synthetic DXY's log level, minute by minute (no high or low: see `xmarkets.DxyBar`)."""
    return [
        Minute(b.start, b.open, None, None, b.close, b.in_session)
        for b in synthetic_dxy(eurusd, usdjpy, gbpusd)
    ]


DvolRow = tuple[int, float, float, float, float]
"""One DVOL candle from Deribit: (open time ms, open, high, low, close)."""


def dvol_minutes(rows: Iterable[DvolRow]) -> list[Minute]:
    return [
        Minute(datetime.fromtimestamp(ms / 1000, UTC), o, h, low, c, True)
        for ms, o, h, low, c in rows
    ]


def rebased_pct(bars: Sequence[Bar], start: datetime) -> list[Bar]:
    """A log level as % from the first bar's open at or after `start` (the synthetic DXY): its
    differences are % moves, its level reads "since the window began", never as an index."""
    first = next((b for b in bars if b.start >= start), bars[0] if bars else None)
    if first is None:
        return []
    base = first.open

    def pct(x: float) -> float:
        return 100.0 * (x - base)

    return [
        replace(b, open=pct(b.open), close=pct(b.close))
        for b in bars  # no high or low to move: the synthetic DXY has none
    ]


# --------------------------------------------------------------------------- the numbers


def returns(bars: Sequence[Bar], log_ratio: bool) -> dict[datetime, float]:
    """Each bar's return from the bar 5 minutes before it, where both exist, both were in an
    open market and the bar moved. `log_ratio`: ln(close / previous close); else the difference
    (a level that is already a log, or a %)."""
    by_start = {b.start: b for b in bars}
    out: dict[datetime, float] = {}
    for b in bars:
        prev = by_start.get(b.start - FIVE_MINUTES)
        if prev is None or not (b.open_market and prev.open_market) or b.flat:
            continue
        if log_ratio:
            if b.close <= 0 or prev.close <= 0:
                continue
            out[b.start] = math.log(b.close / prev.close)
        else:
            out[b.start] = b.close - prev.close
    return out


def btc_returns(closes: Mapping[datetime, float]) -> dict[datetime, float]:
    """BTC's 5-minute log returns from its closed 5-minute candles' closes."""
    out = {}
    for start, close in closes.items():
        prev = closes.get(start - FIVE_MINUTES)
        if prev is not None and prev > 0 and close > 0:
            out[start] = math.log(close / prev)
    return out


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def rho(
    mine: Mapping[datetime, float], btc: Mapping[datetime, float], since: datetime, until: datetime
) -> tuple[float | None, int]:
    """rho of the two returns on the 5-minute bars where both exist in [since, until), and n."""
    common = sorted(t for t in mine if t in btc and since <= t < until)
    if len(common) < MIN_RHO_N:
        return None, len(common)
    return pearson([mine[t] for t in common], [btc[t] for t in common]), len(common)


def change_30m(bars: Sequence[Bar]) -> float | None:
    """The last close less the close of the bar 30 minutes before it; null when it is missing."""
    if not bars:
        return None
    last = bars[-1]
    before = next((b for b in bars if b.start == last.start - 6 * FIVE_MINUTES), None)
    return None if before is None else last.close - before.close


def closed_spans(hours: Hours, start: datetime, end: datetime) -> list[MacroSpan]:
    """The 5-minute slots of [start, end) whose market is closed, merged into spans."""
    out: list[MacroSpan] = []
    t = bucket_start(start, FIVE_MINUTES)
    span: datetime | None = None
    while t < end:
        closed = not hours(t)
        if closed and span is None:
            span = t
        elif not closed and span is not None:
            out.append(MacroSpan(start=span, end=t))
            span = None
        t += FIVE_MINUTES
    if span is not None:
        out.append(MacroSpan(start=span, end=t))
    return out


# --------------------------------------------------------------------------- files


class _DayCache:
    """Parsed day files by path, kept while their size and mtime hold (past days never change),
    at most `limit` of them; a file read by several requests at once is parsed once or twice,
    never wrongly."""

    def __init__(self, limit: int = CACHE_FILES) -> None:
        self.limit = limit
        self._files: dict[Path, tuple[tuple[int, int], list[Any]]] = {}
        self._lock = threading.Lock()

    def get(self, path: Path, load: Callable[[], list[Any]]) -> list[Any]:
        try:
            st = path.stat()
        except FileNotFoundError:
            with self._lock:
                self._files.pop(path, None)
            return []
        stamp = (st.st_size, st.st_mtime_ns)
        with self._lock:
            hit = self._files.get(path)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        rows = load()
        with self._lock:
            self._files.pop(path, None)
            self._files[path] = (stamp, rows)
            while len(self._files) > self.limit:
                self._files.pop(next(iter(self._files)))
        return rows


def _days(start: datetime, end: datetime) -> list[date]:
    out, day = [], start.astimezone(UTC).date()
    last = (end - timedelta(microseconds=1)).astimezone(UTC).date()
    while day <= last:
        out.append(day)
        day += timedelta(days=1)
    return out


# --------------------------------------------------------------------------- DVOL from Deribit

DvolFetch = Callable[[datetime, datetime], Awaitable[list[DvolRow]]]
"""DVOL's 1-minute candles opening in [start, end), oldest first."""


class DvolError(Exception):
    """Deribit's DVOL answer was an error or not the expected shape."""


def deribit_dvol_minutes(
    http: httpx.AsyncClient, currency: str = "BTC", base_url: str = MAINNET
) -> DvolFetch:
    """DVOL's 1-minute candles from Deribit's public API (no key), following its pages."""

    async def fetch(start: datetime, end: datetime) -> list[DvolRow]:
        rows: dict[int, DvolRow] = {}
        lo, hi = to_ms(start), to_ms(end)
        for _ in range(16):  # 16 pages of 1,000 minutes cover DVOL_KEEP with room
            if hi <= lo:
                break
            response = await http.get(
                f"{base_url}/public/get_volatility_index_data",
                params={
                    "currency": currency,
                    "start_timestamp": lo,
                    "end_timestamp": hi,
                    "resolution": "60",
                },
            )
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict) or "error" in body or "result" not in body:
                raise DvolError(f"DVOL: {body.get('error') if isinstance(body, dict) else body}")
            page = body["result"].get("data") or []
            for raw in page:
                ms = int(raw[0])
                if lo <= ms < to_ms(end):
                    rows[ms] = (ms, float(raw[1]), float(raw[2]), float(raw[3]), float(raw[4]))
            nxt = body["result"].get("continuation")
            if not page or nxt is None or int(nxt) >= hi:
                break
            hi = int(nxt)
        return [rows[k] for k in sorted(rows)]

    return fetch


class DvolFeed:
    """DVOL's 1-minute candles, asked of Deribit only for what is not held yet: the older part
    of a window once, the newest minutes at most once every `DVOL_REFRESH`; after a failure, no
    new try for `DVOL_REFRESH` either. At most `DVOL_KEEP` held (4,320 minutes)."""

    def __init__(self, fetch: DvolFetch) -> None:
        self._fetch = fetch
        self._rows: dict[int, DvolRow] = {}
        self._lo: datetime | None = None
        self._hi: datetime | None = None
        self._tried: datetime | None = None
        self._problem: str | None = None
        self._lock = asyncio.Lock()

    async def minutes(
        self, start: datetime, end: datetime, now: datetime
    ) -> tuple[list[DvolRow], str | None]:
        """The candles opening in [start, end) (clipped to `DVOL_KEEP` and `now`), and the last
        read's problem (null: it worked)."""
        start, end = max(start, now - DVOL_KEEP), min(end, now)
        async with self._lock:
            due = self._tried is None or now - self._tried >= DVOL_REFRESH
            if end > start and due:
                await self._update(start, end, now)
            floor = to_ms(now - DVOL_KEEP)
            self._rows = {ms: r for ms, r in self._rows.items() if ms >= floor}
            if self._lo is not None and self._lo < now - DVOL_KEEP:
                self._lo = now - DVOL_KEEP
            lo, hi = to_ms(start), to_ms(end)
            rows = [self._rows[ms] for ms in sorted(self._rows) if lo <= ms < hi]
            return rows, self._problem

    async def _update(self, start: datetime, end: datetime, now: datetime) -> None:
        self._tried = now
        try:
            if self._lo is None or self._hi is None:
                self._add(await self._fetch(start, end))
                self._lo, self._hi = start, end
            else:
                if start < self._lo:
                    self._add(await self._fetch(start, self._lo))
                    self._lo = start
                if end > self._hi:
                    # from the last bucket held: its minutes may have been forming
                    self._add(await self._fetch(self._hi - FIVE_MINUTES, end))
                    self._hi = end
            self._problem = None
        except (httpx.HTTPError, DvolError, KeyError, ValueError, TypeError, IndexError) as error:
            log.warning("macro: DVOL read from Deribit failed (%s); retrying in a minute", error)
            self._problem = f"Deribit's DVOL could not be read ({type(error).__name__})"

    def _add(self, rows: Iterable[DvolRow]) -> None:
        for row in rows:
            self._rows[row[0]] = row


# --------------------------------------------------------------------------- the reader


@dataclass(frozen=True)
class Picked:
    """A pane's bars and where they came from (`source` None: none yet)."""

    source: MacroSource | None
    bars: list[Bar]
    last_start: datetime | None
    stale_after: timedelta
    open_now: bool
    log_ratio: bool
    hours: Hours
    note: str | None = None
    waiting: str | None = None


class MacroReader:
    """The macro panes' bars from the data volume (`tv/`, `xmarkets/`), read only."""

    def __init__(self, root: Path) -> None:
        self.tv = TvStore(root)
        self.xmarkets = XmarketStore(root)
        self._cache = _DayCache()

    def read(
        self,
        start: datetime,
        end: datetime,
        now: datetime,
        btc_closes: Mapping[datetime, float],
        dvol: Sequence[DvolRow],
        dvol_problem: str | None = None,
    ) -> MacroData:
        """The series of the panes in [start, end); rho over the 24 h before min(end, now).
        The window must be at most `MAX_WINDOW` (the route checks it)."""
        rho_end = min(end, now)
        since = min(start, rho_end - RHO_WINDOW)
        latest = self.tv.latest()
        btc = btc_returns(btc_closes)
        tv = {s.key: tv_bars(self._tv_day_bars(s.key, since, end), s.hours) for s in TV_SERIES}

        def tv_pick(s: TvSeries) -> Picked:
            bars = tv[s.key]
            seen = latest.get(s.key, {}).get("start")
            last = bars[-1].start if bars else (datetime.fromisoformat(seen) if seen else None)
            return Picked(
                source="tradingview" if last is not None else None,
                bars=bars, last_start=last, stale_after=TV_STALE, open_now=s.hours(now),
                log_ratio=True, hours=s.hours, waiting=None if last is not None else WAITING_TV,
            )  # fmt: skip

        out = []
        dvol_bars = five_minute(dvol_minutes(dvol), now)
        dvol_pick = Picked(
            source="deribit", bars=dvol_bars,
            last_start=dvol_bars[-1].start if dvol_bars else None,
            stale_after=RECORDED_STALE, open_now=True, log_ratio=True, hours=always_open,
            note=DVOL_NOTE if dvol_problem is None else f"{DVOL_NOTE} {dvol_problem}.",
        )  # fmt: skip
        out.append(self._series("DVOL", "dvol", "DVOL", "price", "index pts", dvol_pick,
                                start, end, now, rho_end, btc))  # fmt: skip
        for s in TV_SERIES:
            picked = tv_pick(s)
            label, unit = s.label, s.unit
            if s.key == "VIX" and not self._tv_wins(picked, now):
                proxy = five_minute(uvxy_minutes(self._x_day_bars(UVXY, since, end)), now)
                if proxy:
                    picked = Picked(
                        source="proxy", bars=proxy, last_start=proxy[-1].start,
                        stale_after=RECORDED_STALE, open_now=us_cash_open(now), log_ratio=True,
                        hours=us_cash_open, note=PROXY_NOTE,
                    )  # fmt: skip
                    label, unit = "UVXY (VIX proxy)", "USD"
            if s.key == "DXY" and not self._tv_wins(picked, now):
                legs = [self._x_day_bars(leg, since, end) for leg in DXY_WEIGHTS]
                synthetic = five_minute(dxy_minutes(*legs), now)
                if synthetic:
                    picked = Picked(
                        source="synthetic", bars=rebased_pct(synthetic, start),
                        last_start=synthetic[-1].start, stale_after=RECORDED_STALE,
                        open_now=fx_open(now), log_ratio=False, hours=fx_open,
                        note=SYNTHETIC_NOTE,
                    )  # fmt: skip
                    label, unit = "DXY (synthetic)", "% since window start"
            out.append(self._series(s.key, s.pane, label, s.kind, unit, picked,
                                    start, end, now, rho_end, btc))  # fmt: skip
        return MacroData(start=start, end=end, as_of=now, series=out)

    @staticmethod
    def _tv_wins(picked: Picked, now: datetime) -> bool:
        """TradingView's bars are used when they are fresh, or when its market is closed and it
        has bars to show; else the fallback (#350: "no TradingView DXY bar for 15 minutes")."""
        if not picked.bars or picked.last_start is None:
            return False
        fresh = now - (picked.last_start + FIVE_MINUTES) <= TV_STALE
        return fresh or not picked.open_now

    @staticmethod
    def _series(
        key: str, pane: MacroPane, label: str, kind: MacroKind, unit: str, picked: Picked,
        start: datetime, end: datetime, now: datetime, rho_end: datetime,
        btc: Mapping[datetime, float],
    ) -> MacroSeries:  # fmt: skip
        shown = [b for b in picked.bars if start <= b.start < end]
        age = (
            max(0.0, (now - (picked.last_start + FIVE_MINUTES)).total_seconds())
            if picked.last_start is not None
            else None
        )
        stale = (
            picked.source is not None
            and picked.open_now
            and (age is None or age > picked.stale_after.total_seconds())
        )
        r, n = None, 0
        if kind == "price" and picked.bars:
            r, n = rho(returns(picked.bars, picked.log_ratio), btc, rho_end - RHO_WINDOW, rho_end)
            if not picked.open_now:
                r = None
        return MacroSeries(
            key=key, pane=pane, label=label, source=picked.source, kind=kind, unit=unit,
            bars=[_out(b) for b in shown], last_start=picked.last_start, age_s=age, stale=stale,
            stale_after_s=picked.stale_after.total_seconds(), market_open=picked.open_now,
            change_30m=change_30m(shown) if kind == "price" else None, rho_24h=r, rho_n=n,
            waiting=picked.waiting, note=picked.note, closed=closed_spans(picked.hours, start, end),
        )  # fmt: skip

    def _tv_day_bars(self, symbol: str, start: datetime, end: datetime) -> list[TvBar]:
        out: list[TvBar] = []
        for day in _days(start, end):
            path = self.tv.path(symbol, day)
            rows = self._cache.get(path, partial(self.tv.read_day, symbol, day))
            out.extend(b for b in rows if start <= b.start < end)
        return out

    def _x_day_bars(self, symbol: str, start: datetime, end: datetime) -> list[XBar]:
        out: list[XBar] = []
        for day in _days(start, end):
            path = self.xmarkets.path(symbol, ONE_MINUTE, day)
            rows = self._cache.get(path, partial(self.xmarkets.read_day, symbol, ONE_MINUTE, day))
            out.extend(b for b in rows if start <= b.start < end)
        return sorted(out, key=lambda b: b.start)


def _out(b: Bar) -> MacroBar:
    return MacroBar(
        start=b.start, open=b.open, high=b.high, low=b.low, close=b.close, volume=b.volume,
        open_market=b.open_market,
    )  # fmt: skip


@dataclass(frozen=True)
class MacroService:
    """What `GET /api/macro` reads: the files, and DVOL from Deribit."""

    reader: MacroReader
    dvol: DvolFeed
