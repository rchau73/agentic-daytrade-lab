"""Cross-asset intraday bars from Binance's TradFi perpetuals (#328): Nasdaq, S&P 500, a synthetic
DXY, bonds, VIX, gold and oil, as 1-minute and 30-second bars of the **index price** and of the
last traded price, each tagged with whether its underlying market is open.

**Public market data only.** No API key, no account endpoint: one WebSocket on Binance's public
combined streams (`<symbol>@markPrice@1s`: the mark and the index price, every second;
`<symbol>@kline_1m`: the traded price) and, after each (re)connect, a few public REST calls to
backfill the minutes missed (`/fapi/v1/klines`, `/fapi/v1/indexPriceKlines`). A generic
User-Agent (`deribit.USER_AGENT`), nothing about who runs it. The stream is on Binance's
`/market` path (`WS`): the legacy `/stream` path still accepts the connection but sends nothing.

**Watchdog.** The live path is the one that can die quietly (a socket that is open and silent,
or messages that close no bar), and a reconnect's backfill would hide it from a check on the bar
files. So the stream reconnects after `IDLE_S` without a message, the recorder drops the stream
and connects again after `STALL_S` without a live bar, and `latest.json` keeps each symbol's
newest *live* bar end apart from the newest bar end: the health check reads the live one.

**Bars.** Each bar holds the index price's open/high/low/close and the number of index updates
in it, the last mark and funding rate, and the traded price's open/high/low/close, volume, quote
volume and trade count. A bar is bucketed by Binance's own event time and closed by our clock
`GRACE` (4 s) after its end, so a 1-minute bar is on disk about 5 s after the minute closes.
- **Missing stays missing** (AGENTS.md rule 11). A bar with no index update has no index prices;
  a minute with no trade has no traded prices (volume 0, trades 0) - Binance's own kline repeats
  the previous close there, which is never stored as a price; a minute the stream and the
  backfill both missed has no row at all.
- The first bucket after a (re)connect is partial for the index (we joined mid-way): its index
  prices are left out, and the backfill fills the 1-minute one from REST once it has closed.
  The 30 s traded-price bars come from the kline updates (Binance batches them every 250 ms):
  the high and low are exact, the 30 s open is the first price seen in the bucket; the joined
  minute's 30 s traded prices are left out. REST has no 30 s bars, so a 30 s gap stays a gap.
- Merging a live bar with a backfilled one keeps, for the index and for the traded price each,
  the more complete side (more index updates, more trades): a re-run never makes a bar worse.

**Sessions.** `in_session`: the underlying market is open at the bar's start. US equity ETFs
(QQQ, SPY, IVV, IWM, TBT, TMF, UVXY): the NYSE cash session 09:30-16:00 New York on an NYSE
trading day (`config.NYSE_HOLIDAYS`, the same calendar as `research/market_hours.py`, #313;
`data/` may not import `research/`, so the few lines are here). Early closes (13:00) are not
modelled: those afternoons are flagged open. FX: Sunday 17:00 to Friday 17:00 New York. Gold and
oil (CME Globex): Sunday 18:00 to Friday 17:00 New York, less the daily 17:00-18:00 break.
`us_cash` and `fx_hours` are stored on every bar too. Outside those hours the perpetuals trade
24/7 on crypto flow alone; studies use the flag.

**The synthetic DXY** (`dxy_log`): ICE's dollar index formula restricted to its three legs
listed here and renormalised, as a log level whose differences are log returns:
`(-0.576 ln EURUSD + 0.136 ln USDJPY - 0.119 ln GBPUSD) / 0.831`, from the index prices.
**It is an approximation, not the DXY:** USDCAD, USDSEK and USDCHF (about 17 % of the basket)
are missing; use its returns, never its level.

**Store** (`<root>/xmarkets/`, atomic writes as the other stores, #176):

    xmarkets/QQQUSDT/date=2026-12-27.parquet       the 1-minute bars of a UTC day
    xmarkets/QQQUSDT/30s/date=2026-12-27.parquet   the 30-second bars
    xmarkets/latest.json                           each symbol's newest 1-minute bar end, and
                                                   its newest one from the live stream (health)

Retention (`clean_xmarkets`, from the daily `adl-candles retain`): 30 s bars 90 days (the 1-minute
bars cover the same time), 1-minute bars two years, then deleted.

**Bounded.** One process, one WebSocket, at most today's bars (and a day a backfill touches) in
memory; the files are written once a minute in a worker thread, never on the event loop.

    adl-xmarkets record                                  # the recorder (the `xmarkets` service)
    adl-xmarkets backfill --start 2026-12-20 --end 2026-12-27   # 1-minute bars from REST
    adl-xmarkets age [--symbol QQQUSDT]                  # health: 0 when live bars are fresh
"""

import argparse
import asyncio
import contextlib
import json
import logging
import math
import re
import time as clock_time
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo

import httpx
import pyarrow as pa
import websockets

from agentic_daytrade_lab.config import NYSE_HOLIDAYS
from agentic_daytrade_lab.data import atomic, health
from agentic_daytrade_lab.data.candles import bucket_start
from agentic_daytrade_lab.data.deribit import TLS, USER_AGENT
from agentic_daytrade_lab.data.retention import MAX_AGE_DAYS, RAW_FLOW_DAYS, expired

log = logging.getLogger(__name__)

REST = "https://fapi.binance.com"
WS = "wss://fstream.binance.com/market/stream"
"""Binance split the USDⓈ-M WebSocket by traffic (`/public`, `/market`, `/private`); mark price and
klines are on `/market`. The legacy `/stream` path accepts the connection and then sends nothing
(seen 27/12/2026, BTCUSDT too): the #328 recorder sat silent on it."""
ONE_MINUTE = timedelta(minutes=1)
THIRTY_S = timedelta(seconds=30)
INTERVALS = (THIRTY_S, ONE_MINUTE)
GRACE = timedelta(seconds=4)
"""How long after a bar's end it is closed. Binance's final kline was seen 3.0 s after the minute
(27/12/2026, #335): with 2 s it was dropped as late, with the bar's last trades. 4 s keeps it, and
the bar is still on disk within the 5 s #328 asks."""
MAX_BACKFILL = timedelta(hours=24)
"""The longest gap one reconnect asks REST for (one call per series at Binance's 1,500 limit)."""
REST_LIMIT = 1500
THIRTY_S_DAYS = RAW_FLOW_DAYS  # 90 days, as the candles' 30 s ladder step
MAX_AGE_S = 180.0
"""The monitor: a 1-minute bar is written ~3 s after its minute; three minutes allows one missed."""
LIVE_MAX_AGE_S = 120.0
"""Health: the newest bar from the live stream ends at most ~63 s ago when healthy; two minutes
allows one missed. With the container's 30 s checks and 2 retries, a stalled live path turns
the container unhealthy within about 3 minutes (`health.MAX_AGE_S["xmarkets"]`)."""
IDLE_S = 30.0
"""No message for this long on a subscription that sends a mark price every second: reconnect."""
STALL_S = 90.0
"""No live 1-minute bar closed for this long while messages arrive (one is due every minute, the
joined one ~62 s after a connect at worst): drop the stream and connect again."""
NEW_YORK = ZoneInfo("America/New_York")

SessionKind = Literal["us_equity", "fx", "cme"]
Source = Literal["live", "rest", "live+rest"]


@dataclass(frozen=True)
class Instrument:
    """One TradFi perpetual. `pair` names its index in `/fapi/v1/indexPriceKlines`."""

    symbol: str
    market: str
    session: SessionKind
    pair: str = ""

    @property
    def index_pair(self) -> str:
        return self.pair or self.symbol


INSTRUMENTS: tuple[Instrument, ...] = (
    Instrument("QQQUSDT", "Nasdaq-100 (QQQ)", "us_equity"),
    Instrument("SPYUSDT", "S&P 500 (SPY)", "us_equity"),
    Instrument("IVVUSDT", "S&P 500 (IVV, spare)", "us_equity"),
    Instrument("IWMUSDT", "Russell 2000 (IWM)", "us_equity"),
    Instrument("EURUSDUSDC", "EUR/USD (DXY leg)", "fx"),
    Instrument("USDJPYUSDC", "USD/JPY (DXY leg)", "fx"),
    Instrument("GBPUSDUSDC", "GBP/USD (DXY leg)", "fx"),
    Instrument("TBTUSDT", "2x short 20+y Treasuries (TBT)", "us_equity"),
    Instrument("TMFUSDT", "3x long 20+y Treasuries (TMF)", "us_equity"),
    Instrument("UVXYUSDT", "VIX futures, leveraged (UVXY)", "us_equity"),
    Instrument("XAUUSDT", "Gold", "cme"),
    Instrument("CLUSDT", "WTI crude oil", "cme"),
)
BY_SYMBOL: Mapping[str, Instrument] = {i.symbol: i for i in INSTRUMENTS}
SYMBOL = re.compile(r"^[A-Z0-9]{3,20}$")
"""A symbol as it may appear in a path: never a separator or a dot."""


# --------------------------------------------------------------------------- sessions


def is_us_trading_day(day: date) -> bool:
    """A weekday that is not an NYSE holiday (`day` is the New York date)."""
    return day.weekday() < 5 and day not in NYSE_HOLIDAYS


def us_cash_open(t: datetime) -> bool:
    """The NYSE cash session, 09:30-16:00 New York, on an NYSE trading day (DST from zoneinfo)."""
    local = t.astimezone(NEW_YORK)
    return is_us_trading_day(local.date()) and time(9, 30) <= local.time() < time(16, 0)


def fx_open(t: datetime) -> bool:
    """FX hours: Sunday 17:00 to Friday 17:00 New York."""
    local = t.astimezone(NEW_YORK)
    weekday, at = local.weekday(), local.time()
    if weekday == 5:  # Saturday
        return False
    if weekday == 6:  # Sunday
        return at >= time(17, 0)
    if weekday == 4:  # Friday
        return at < time(17, 0)
    return True


def cme_open(t: datetime) -> bool:
    """CME Globex metals and energy: Sunday 18:00 to Friday 17:00 New York, less 17:00-18:00."""
    local = t.astimezone(NEW_YORK)
    weekday, at = local.weekday(), local.time()
    if weekday == 5 or (weekday == 4 and at >= time(17, 0)):
        return False
    if weekday == 6:
        return at >= time(18, 0)
    return not time(17, 0) <= at < time(18, 0)


def in_session(kind: SessionKind, t: datetime) -> bool:
    if kind == "us_equity":
        return us_cash_open(t)
    if kind == "fx":
        return fx_open(t)
    return cme_open(t)


# --------------------------------------------------------------------------- the synthetic DXY

DXY_WEIGHTS: Mapping[str, float] = {"EURUSDUSDC": -0.576, "USDJPYUSDC": 0.136, "GBPUSDUSDC": -0.119}
"""ICE's exponents for the three legs listed on Binance (USDCAD, USDSEK, USDCHF are not)."""
DXY_SCALE = 1 / sum(abs(w) for w in DXY_WEIGHTS.values())  # 1 / 0.831
DXY_SYMBOL = "DXY"
DXY_CAVEAT = (
    "Synthetic DXY: ICE's formula on EURUSD, USDJPY and GBPUSD only (83 % of the basket; USDCAD, "
    "USDSEK and USDCHF missing), renormalised, from Binance's index prices. An approximation, "
    "not the DXY: use its returns, never its level."
)


def dxy_log(eurusd: float, usdjpy: float, gbpusd: float) -> float:
    """The synthetic DXY as a log level: `(-0.576 ln EURUSD + 0.136 ln USDJPY - 0.119 ln GBPUSD)
    / 0.831`. Its differences are the dollar's log returns (up: the dollar is stronger)."""
    total = (
        DXY_WEIGHTS["EURUSDUSDC"] * math.log(eurusd)
        + DXY_WEIGHTS["USDJPYUSDC"] * math.log(usdjpy)
        + DXY_WEIGHTS["GBPUSDUSDC"] * math.log(gbpusd)
    )
    return total * DXY_SCALE


@dataclass(frozen=True)
class DxyBar:
    """One synthetic DXY bar: the log level at the legs' index open and close. A composite's high
    and low cannot be rebuilt from its legs' highs and lows, so there are none."""

    start: datetime
    open: float
    close: float
    in_session: bool


def synthetic_dxy(
    eurusd: Sequence["XBar"], usdjpy: Sequence["XBar"], gbpusd: Sequence["XBar"]
) -> list[DxyBar]:
    """A DXY bar at each start where all three legs have an index open and close; any leg
    missing leaves the bar missing (never a leg's previous value)."""
    jpy = {b.start: b for b in usdjpy}
    gbp = {b.start: b for b in gbpusd}
    out = []
    for e in sorted(eurusd, key=lambda b: b.start):
        j, g = jpy.get(e.start), gbp.get(e.start)
        if j is None or g is None:
            continue
        opened = _legs(e.index_open, j.index_open, g.index_open)
        closed = _legs(e.index_close, j.index_close, g.index_close)
        if opened is None or closed is None:
            continue
        out.append(DxyBar(e.start, dxy_log(*opened), dxy_log(*closed), e.fx_hours))
    return out


def _legs(
    eurusd: float | None, usdjpy: float | None, gbpusd: float | None
) -> tuple[float, float, float] | None:
    if eurusd is None or usdjpy is None or gbpusd is None:
        return None
    if min(eurusd, usdjpy, gbpusd) <= 0:
        return None
    return eurusd, usdjpy, gbpusd


# --------------------------------------------------------------------------- bars


@dataclass(frozen=True)
class XBar:
    """One bar of a TradFi perpetual. Index prices None: no index update (or a partial bucket).
    Traded prices None: no trade. `volume` None: the traded price was not seen at all; 0.0: seen,
    nothing traded. `volume` is in the base asset, `quote_volume` in the quote (USDT or USDC)."""

    start: datetime
    interval_s: int
    index_open: float | None
    index_high: float | None
    index_low: float | None
    index_close: float | None
    index_updates: int
    mark_close: float | None
    funding_rate: float | None
    last_open: float | None
    last_high: float | None
    last_low: float | None
    last_close: float | None
    volume: float | None
    quote_volume: float | None
    trades: int | None
    in_session: bool
    us_cash: bool
    fx_hours: bool
    source: Source

    @property
    def end(self) -> datetime:
        return self.start + timedelta(seconds=self.interval_s)


BAR_SCHEMA = pa.schema(
    [
        ("start", pa.timestamp("ms", tz="UTC")),
        ("interval_s", pa.int32()),
        ("index_open", pa.float64()),
        ("index_high", pa.float64()),
        ("index_low", pa.float64()),
        ("index_close", pa.float64()),
        ("index_updates", pa.int64()),
        ("mark_close", pa.float64()),
        ("funding_rate", pa.float64()),
        ("last_open", pa.float64()),
        ("last_high", pa.float64()),
        ("last_low", pa.float64()),
        ("last_close", pa.float64()),
        ("volume", pa.float64()),
        ("quote_volume", pa.float64()),
        ("trades", pa.int64()),
        ("in_session", pa.bool_()),
        ("us_cash", pa.bool_()),
        ("fx_hours", pa.bool_()),
        ("source", pa.string()),
    ]
)


@dataclass(frozen=True)
class _Index:
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    updates: int
    mark: float | None = None
    funding: float | None = None


@dataclass(frozen=True)
class _Last:
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: float | None
    quote_volume: float | None
    trades: int | None


NO_INDEX = _Index(None, None, None, None, 0)
NO_LAST = _Last(None, None, None, None, None, None, None)


def make_bar(
    instrument: Instrument,
    start: datetime,
    interval: timedelta,
    index: _Index,
    last: _Last,
    source: Source,
) -> XBar:
    return XBar(
        start=start,
        interval_s=int(interval.total_seconds()),
        index_open=index.open,
        index_high=index.high,
        index_low=index.low,
        index_close=index.close,
        index_updates=index.updates,
        mark_close=index.mark,
        funding_rate=index.funding,
        last_open=last.open,
        last_high=last.high,
        last_low=last.low,
        last_close=last.close,
        volume=last.volume,
        quote_volume=last.quote_volume,
        trades=last.trades,
        in_session=in_session(instrument.session, start),
        us_cash=us_cash_open(start),
        fx_hours=fx_open(start),
        source=source,
    )


def _index_of(bar: XBar) -> _Index:
    return _Index(
        bar.index_open,
        bar.index_high,
        bar.index_low,
        bar.index_close,
        bar.index_updates,
        bar.mark_close,
        bar.funding_rate,
    )


def _last_of(bar: XBar) -> _Last:
    return _Last(
        bar.last_open,
        bar.last_high,
        bar.last_low,
        bar.last_close,
        bar.volume,
        bar.quote_volume,
        bar.trades,
    )


def merge_bar(old: XBar, new: XBar) -> XBar:
    """The same bar seen twice (live and REST): for the index and for the traded price each,
    the more complete side (more index updates; more trades, a seen minute over an unseen one).
    A tie keeps `old`. The mark and funding stay with the index side that has them."""
    take_index = new.index_close is not None and new.index_updates > old.index_updates
    if old.index_close is None and new.index_close is not None:
        take_index = True
    take_last = (new.trades or 0) > (old.trades or 0) or (
        old.volume is None and new.volume is not None
    )
    index = _index_of(new) if take_index else _index_of(old)
    if take_index and index.mark is None:
        index = replace(index, mark=old.mark_close, funding=old.funding_rate)
    last = _last_of(new) if take_last else _last_of(old)
    index_source = new.source if take_index else old.source
    last_source = new.source if take_last else old.source
    source: Source = index_source if index_source == last_source else "live+rest"
    return replace(old, **_fields(index, last), source=source)


def _fields(index: _Index, last: _Last) -> dict[str, Any]:
    return {
        "index_open": index.open,
        "index_high": index.high,
        "index_low": index.low,
        "index_close": index.close,
        "index_updates": index.updates,
        "mark_close": index.mark,
        "funding_rate": index.funding,
        "last_open": last.open,
        "last_high": last.high,
        "last_low": last.low,
        "last_close": last.close,
        "volume": last.volume,
        "quote_volume": last.quote_volume,
        "trades": last.trades,
    }


# --------------------------------------------------------------------------- stream messages


@dataclass(frozen=True)
class MarkUpdate:
    """`<symbol>@markPrice@1s`: the mark and index price at Binance's event time."""

    symbol: str
    time: datetime
    mark: float | None
    index: float | None
    funding_rate: float | None


@dataclass(frozen=True)
class KlineUpdate:
    """`<symbol>@kline_1m`: the running (or, `closed`, final) 1-minute kline; cumulative."""

    symbol: str
    time: datetime
    start: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trades: int
    closed: bool


def parse_message(body: Mapping[str, Any]) -> MarkUpdate | KlineUpdate | None:
    """One combined-stream message (`{"stream": ..., "data": {...}}`); anything else gives None."""
    data = body.get("data")
    if not isinstance(data, Mapping):
        return None
    kind = data.get("e")
    if kind == "markPriceUpdate":
        return MarkUpdate(
            symbol=str(data["s"]),
            time=from_ms(int(data["E"])),
            mark=_positive(data.get("p")),
            index=_positive(data.get("i")),
            funding_rate=_float(data.get("r")),
        )
    if kind == "kline":
        k = data["k"]
        return KlineUpdate(
            symbol=str(data["s"]),
            time=from_ms(int(data["E"])),
            start=from_ms(int(k["t"])),
            open=float(k["o"]),
            high=float(k["h"]),
            low=float(k["l"]),
            close=float(k["c"]),
            volume=float(k["v"]),
            quote_volume=float(k["q"]),
            trades=int(k["n"]),
            closed=bool(k["x"]),
        )
    return None


def _float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _positive(value: Any) -> float | None:
    """A price: None when absent, empty or not above zero (never a price of 0)."""
    number = _float(value)
    return number if number is not None and number > 0 else None


# --------------------------------------------------------------------------- the bar builder


class _Ohlc:
    __slots__ = ("close", "count", "high", "low", "open")

    def __init__(self) -> None:
        self.open: float | None = None
        self.high = -math.inf
        self.low = math.inf
        self.close: float | None = None
        self.count = 0

    def add(self, price: float) -> None:
        if self.open is None:
            self.open = price
        self.high = max(self.high, price)
        self.low = min(self.low, price)
        self.close = price
        self.count += 1


@dataclass
class _IndexBucket:
    start: datetime
    prices: _Ohlc = field(default_factory=_Ohlc)
    mark: float | None = None
    funding: float | None = None
    partial: bool = False

    def frozen(self) -> _Index:
        if self.partial or self.prices.count == 0:
            return replace(NO_INDEX, mark=self.mark, funding=self.funding)
        p = self.prices
        return _Index(p.open, p.high, p.low, p.close, p.count, self.mark, self.funding)


@dataclass
class _HalfBucket:
    """A 30 s bucket of the traded price, from the kline updates inside it."""

    prices: _Ohlc = field(default_factory=_Ohlc)
    volume: float = 0.0
    quote_volume: float = 0.0
    trades: int = 0

    def frozen(self) -> _Last:
        p = self.prices
        if self.trades == 0 or p.count == 0:
            return _Last(None, None, None, None, self.volume, self.quote_volume, self.trades)
        return _Last(p.open, p.high, p.low, p.close, self.volume, self.quote_volume, self.trades)


def _kline_last(k: KlineUpdate) -> _Last:
    if k.trades == 0:  # Binance repeats the previous close: not a price traded in this minute
        return _Last(None, None, None, None, k.volume, k.quote_volume, 0)
    return _Last(k.open, k.high, k.low, k.close, k.volume, k.quote_volume, k.trades)


class SymbolBars:
    """Pure: one symbol's 30 s and 1-minute bars from its stream updates.

    Bucketed by the exchange's event time; `close(now)` returns the bars whose end is at least
    `grace` before `now` (our clock), oldest first. `reset(at)` after a (re)connect drops what
    was open and marks the buckets holding `at` partial (their index starts late). Memory: the
    open buckets only (a few per interval), whatever the history.
    """

    def __init__(self, instrument: Instrument, grace: timedelta = GRACE) -> None:
        self.instrument = instrument
        self.grace = grace
        self.late = 0
        """Updates for a bucket already closed (a clock skew larger than `grace`), dropped."""
        self._emitted: dict[timedelta, datetime] = {}
        self._joined: datetime | None = None
        self._index: dict[timedelta, dict[datetime, _IndexBucket]] = {i: {} for i in INTERVALS}
        self._klines: dict[datetime, KlineUpdate] = {}
        self._halves: dict[datetime, _HalfBucket] = {}
        self._skip_kline: datetime | None = None

    def reset(self, at: datetime) -> None:
        self._joined = at
        self._index = {i: {} for i in INTERVALS}
        self._klines.clear()
        self._halves.clear()
        self._skip_kline = None

    def add_mark(self, update: MarkUpdate) -> None:
        for interval in INTERVALS:
            start = bucket_start(update.time, interval)
            if self._too_late(interval, start):
                continue
            buckets = self._index[interval]
            bucket = buckets.get(start)
            if bucket is None:
                partial = self._joined is not None and start < self._joined
                bucket = buckets[start] = _IndexBucket(start, partial=partial)
            if update.index is not None:
                bucket.prices.add(update.index)
            if update.mark is not None:
                bucket.mark = update.mark
            if update.funding_rate is not None:
                bucket.funding = update.funding_rate

    def add_kline(self, k: KlineUpdate) -> None:
        if self._too_late(ONE_MINUTE, k.start):
            return
        prev = self._klines.get(k.start)
        if prev is not None and k.trades < prev.trades:
            return  # an older update, out of order
        self._klines[k.start] = k
        self._add_half(k, prev)

    def _add_half(self, k: KlineUpdate, prev: KlineUpdate | None) -> None:
        """The update's traded prices into the 30 s bucket holding its event time (clamped into
        its own minute: the final update arrives just after the minute ends). `prev`: the same
        kline's previous update; the difference is what traded in between."""
        if prev is None and self._joined is not None and k.start < self._joined:
            self._skip_kline = k.start  # joined mid-minute: its first half is not known
        if self._skip_kline == k.start:
            return
        when = min(max(k.time, k.start), k.start + ONE_MINUTE - timedelta(milliseconds=1))
        half = bucket_start(when, THIRTY_S)
        if self._too_late(THIRTY_S, half):
            return
        bucket = self._halves.setdefault(half, _HalfBucket())
        if prev is None:
            trades, volume, quote = k.trades, k.volume, k.quote_volume
            prices = [k.open, k.high, k.low, k.close] if k.trades else []
        else:
            trades = k.trades - prev.trades
            volume, quote = k.volume - prev.volume, k.quote_volume - prev.quote_volume
            prices = []
            if trades > 0:
                prices += [k.high] if k.high > prev.high else []
                prices += [k.low] if k.low < prev.low else []
                prices.append(k.close)
        if trades <= 0:
            return
        bucket.trades += trades
        bucket.volume += volume
        bucket.quote_volume += quote
        for price in prices:
            bucket.prices.add(price)

    def close(self, now: datetime) -> list[XBar]:
        out: list[XBar] = []
        for interval in INTERVALS:
            index = self._index[interval]
            last: dict[datetime, _Last] = {}
            if interval == ONE_MINUTE:
                last = {s: _kline_last(k) for s, k in self._klines.items()}
            else:
                last = {s: h.frozen() for s, h in self._halves.items()}
            cutoff = bucket_start(now - self.grace, interval)  # every bucket before it ended
            ready = sorted(s for s in {*index, *last} if s < cutoff)
            for start in ready:
                bucket = index.pop(start, None)
                part = bucket.frozen() if bucket is not None else NO_INDEX
                traded = last.get(start, NO_LAST)
                if interval == ONE_MINUTE:
                    self._klines.pop(start, None)
                else:
                    self._halves.pop(start, None)
                if part.close is None and traded.volume is None and part.mark is None:
                    continue
                out.append(make_bar(self.instrument, start, interval, part, traded, "live"))
            self._emitted[interval] = max(self._emitted.get(interval, cutoff), cutoff)
        return sorted(out, key=lambda b: (b.start, b.interval_s))

    def _too_late(self, interval: timedelta, start: datetime) -> bool:
        emitted = self._emitted.get(interval)
        if emitted is not None and start < emitted:
            self.late += 1
            return True
        return False


# --------------------------------------------------------------------------- REST backfill


def parse_klines(rows: Sequence[Sequence[Any]], end: datetime) -> dict[datetime, _Last]:
    """`/fapi/v1/klines`: the traded price per minute that closed by `end`. A minute with no
    trade (n = 0) has no prices: Binance fills it with the previous close."""
    out = {}
    for row in rows:
        start = from_ms(int(row[0]))
        if start + ONE_MINUTE > end:
            continue  # still forming
        trades = int(row[8])
        volume, quote = float(row[5]), float(row[7])
        if trades == 0:
            out[start] = _Last(None, None, None, None, volume, quote, 0)
            continue
        o, h, low, c = (float(row[k]) for k in (1, 2, 3, 4))
        out[start] = _Last(o, h, low, c, volume, quote, trades)
    return out


def parse_index_klines(rows: Sequence[Sequence[Any]], end: datetime) -> dict[datetime, _Index]:
    """`/fapi/v1/indexPriceKlines`: the index per minute that closed by `end`; field 8 is the
    number of index updates (60 a full minute). None of them: missing."""
    out = {}
    for row in rows:
        start = from_ms(int(row[0]))
        if start + ONE_MINUTE > end:
            continue
        updates = int(row[8])
        if updates <= 0:
            continue
        o, h, low, c = (float(row[k]) for k in (1, 2, 3, 4))
        out[start] = _Index(o, h, low, c, updates)
    return out


def rest_bars(
    instrument: Instrument, last: Mapping[datetime, _Last], index: Mapping[datetime, _Index]
) -> list[XBar]:
    """1-minute bars from the two REST answers; a minute either one lacks keeps that side empty."""
    return [
        make_bar(instrument, s, ONE_MINUTE, index.get(s, NO_INDEX), last.get(s, NO_LAST), "rest")
        for s in sorted({*last, *index})
    ]


class Backfill(Protocol):
    def __call__(self, instrument: Instrument, start: datetime, end: datetime) -> list[XBar]:
        """The 1-minute bars starting in [start, end), from REST."""
        ...


class BinancePublic:
    """Binance USDⓈ-M public REST, no key: klines and index price klines, paged by 1,500.

    Requests are spaced by `min_interval` (Binance weighs a 1,500-row kline call 10 of 2,400 a
    minute); a 429 or 418 is waited out (`Retry-After`) `retries` times, then raised.
    """

    def __init__(
        self,
        base_url: str = REST,
        client: httpx.Client | None = None,
        min_interval: float = 0.25,
        retries: int = 3,
        sleep: Callable[[float], None] = clock_time.sleep,
    ) -> None:
        self._base = base_url
        self._http = client or httpx.Client(timeout=15, headers={"User-Agent": USER_AGENT})
        self._min_interval = min_interval
        self._retries = retries
        self._sleep = sleep
        self._last = -math.inf

    def bars(self, instrument: Instrument, start: datetime, end: datetime) -> list[XBar]:
        last = parse_klines(
            self._paged("/fapi/v1/klines", "symbol", instrument.symbol, start, end), end
        )
        index = parse_index_klines(
            self._paged("/fapi/v1/indexPriceKlines", "pair", instrument.index_pair, start, end),
            end,
        )
        return [b for b in rest_bars(instrument, last, index) if start <= b.start < end]

    def _paged(
        self, path: str, key: str, name: str, start: datetime, end: datetime
    ) -> list[list[Any]]:
        rows: list[list[Any]] = []
        since = to_ms(start)
        until = to_ms(end) - 1
        while since <= until:
            minutes = (until - since) // 60_000 + 1
            params: dict[str, str | int] = {
                key: name,
                "interval": "1m",
                "startTime": since,
                "endTime": until,
                "limit": min(REST_LIMIT, max(1, minutes)),
            }
            page = self._get(path, params)
            if not page:
                break
            rows.extend(page)
            since = int(page[-1][0]) + 60_000
        return rows

    def _get(self, path: str, params: Mapping[str, str | int]) -> list[list[Any]]:
        for attempt in range(self._retries + 1):
            wait = self._last + self._min_interval - clock_time.monotonic()
            if wait > 0:
                self._sleep(wait)
            self._last = clock_time.monotonic()
            response = self._http.get(f"{self._base}{path}", params=dict(params))
            if response.status_code in (418, 429) and attempt < self._retries:
                after = response.headers.get("Retry-After", "")
                pause = float(after) if after.isdigit() else 2.0 ** (attempt + 1)
                log.warning(
                    "%s: Binance rate limit (%d); waiting %.0f s", path, response.status_code, pause
                )
                self._sleep(pause)
                continue
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, list):
                raise RuntimeError(f"{path}: unexpected answer {str(body)[:200]}")
            return body
        raise AssertionError("unreachable")  # pragma: no cover


# --------------------------------------------------------------------------- the store


class XmarketStore:
    """`<root>/xmarkets/<SYMBOL>/date=<day>.parquet` (1 min) and `.../30s/date=<day>.parquet`."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.base = root / "xmarkets"

    def path(self, symbol: str, interval: timedelta, day: date) -> Path:
        return self._dir(symbol, interval) / f"date={day.isoformat()}.parquet"

    def read_day(self, symbol: str, interval: timedelta, day: date) -> list[XBar]:
        path = self.path(symbol, interval, day)
        try:
            table = atomic.read_parquet(path, use_threads=False)
        except FileNotFoundError:
            return []
        return [_bar_from_row(row) for row in table.to_pylist()]

    def write_day(self, symbol: str, interval: timedelta, day: date, bars: Iterable[XBar]) -> Path:
        rows = sorted((b for b in bars if b.start.date() == day), key=lambda b: b.start)
        path = self.path(symbol, interval, day)
        atomic.write_parquet(path, pa.Table.from_pylist([_row(b) for b in rows], schema=BAR_SCHEMA))
        return path

    def read(self, symbol: str, interval: timedelta, start: datetime, end: datetime) -> list[XBar]:
        """The bars starting in [start, end), oldest first; only those days' files are read."""
        out: list[XBar] = []
        day = start.astimezone(UTC).date()
        while day <= end.astimezone(UTC).date():
            out.extend(b for b in self.read_day(symbol, interval, day) if start <= b.start < end)
            day += timedelta(days=1)
        return sorted(out, key=lambda b: b.start)

    def last_start(self, symbol: str, now: datetime) -> datetime | None:
        """The newest 1-minute bar's start, from today's file, else yesterday's."""
        for back in (0, 1):
            bars = self.read_day(symbol, ONE_MINUTE, now.date() - timedelta(days=back))
            if bars:
                return max(b.start for b in bars)
        return None

    def symbols(self) -> list[str]:
        if not self.base.is_dir():
            return []
        return sorted(p.name for p in self.base.iterdir() if p.is_dir() and SYMBOL.match(p.name))

    def days(self, symbol: str, interval: timedelta) -> list[date]:
        folder = self._dir(symbol, interval)
        found = []
        for path in folder.glob("date=*.parquet"):
            with contextlib.suppress(ValueError):
                found.append(date.fromisoformat(path.stem.removeprefix("date=")))
        return sorted(found)

    def delete_day(self, symbol: str, interval: timedelta, day: date) -> None:
        self.path(symbol, interval, day).unlink(missing_ok=True)

    def write_latest(
        self,
        ends: Mapping[str, datetime],
        now: datetime,
        live: Mapping[str, datetime] | None = None,
    ) -> None:
        """Each symbol's newest 1-minute bar end (`bars`, the monitor) and its newest one closed
        from the live stream (`live`, the health check: a backfill never moves it)."""
        payload = {
            "written_at": now.astimezone(UTC).isoformat(),
            "bars": _iso(ends),
            "live": _iso(live or {}),
        }
        atomic.write_text(self.base / "latest.json", json.dumps(payload))

    def _dir(self, symbol: str, interval: timedelta) -> Path:
        if not SYMBOL.match(symbol):
            raise ValueError(f"not a symbol: {symbol!r}")
        folder = self.base / symbol
        return folder if interval == ONE_MINUTE else folder / "30s"


def _iso(ends: Mapping[str, datetime]) -> dict[str, str]:
    return {s: e.astimezone(UTC).isoformat() for s, e in sorted(ends.items())}


def _row(bar: XBar) -> dict[str, Any]:
    return {name: getattr(bar, name) for name in BAR_SCHEMA.names}


def _bar_from_row(row: Mapping[str, Any]) -> XBar:
    values = dict(row)
    values["start"] = values["start"].astimezone(UTC)
    return XBar(**values)


def clean_xmarkets(
    store: XmarketStore, today: date, dry_run: bool = False
) -> list[tuple[str, str, date]]:
    """Delete 30 s bars past 90 days and 1-minute bars past two years; returns (symbol,
    interval label, day) deleted (or, with `dry_run`, that would be)."""
    deleted = []
    for symbol in store.symbols():
        for interval, keep, label in (
            (THIRTY_S, THIRTY_S_DAYS, "30s"),
            (ONE_MINUTE, MAX_AGE_DAYS, "1m"),
        ):
            for day in expired(store.days(symbol, interval), today, keep):
                if not dry_run:
                    store.delete_day(symbol, interval, day)
                deleted.append((symbol, label, day))
    return deleted


# --------------------------------------------------------------------------- the stream


@dataclass(frozen=True)
class Connected:
    """The WebSocket is (again) subscribed, at our clock's `at`: reset and backfill."""

    at: datetime


StreamItem = Connected | MarkUpdate | KlineUpdate
Stream = Callable[[], AsyncGenerator[StreamItem]]


class Socket(Protocol):
    """The part of a WebSocket connection the stream uses."""

    async def recv(self) -> str | bytes: ...


Connect = Callable[[str], AbstractAsyncContextManager[Socket]]


def connect_websocket(url: str) -> AbstractAsyncContextManager[Socket]:
    """Binance's public stream: a ping every 20 s, messages up to 1 MiB."""
    return websockets.connect(
        url, ping_interval=20, ssl=TLS, max_size=2**20, user_agent_header=USER_AGENT
    )


def stream_url(symbols: Sequence[str], base: str = WS) -> str:
    """One combined-stream URL for every symbol's mark price (1 s) and 1-minute kline."""
    names = []
    for symbol in symbols:
        names += [f"{symbol.lower()}@markPrice@1s", f"{symbol.lower()}@kline_1m"]
    return f"{base}?streams={'/'.join(names)}"


async def binance_stream(
    symbols: Sequence[str],
    base: str = WS,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    max_wait_s: float = 60.0,
    idle_s: float = IDLE_S,
    connect: Connect = connect_websocket,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> AsyncGenerator[StreamItem]:
    """`Connected`, then the parsed updates; reconnects with a doubling wait (1 s to 60 s),
    reset only once a message has arrived (a server that accepts and drops at once is not
    hammered). Binance closes every connection after 24 h: that is a reconnect too. A socket
    silent for `idle_s` is dropped and reconnected (the watchdog, #328): the mark price alone
    sends a message a second per symbol, weekends included."""
    url = stream_url(symbols, base)
    wait = 1.0
    while True:
        try:
            async with connect(url) as ws:
                yield Connected(clock())
                while True:
                    try:
                        message = await asyncio.wait_for(ws.recv(), timeout=idle_s)
                    except TimeoutError:
                        log.warning("Binance: no message for %.0f s; reconnecting", idle_s)
                        break
                    wait = 1.0
                    try:
                        parsed = parse_message(json.loads(message))
                    except (KeyError, TypeError, ValueError):
                        log.exception("Binance: a message we cannot read: %.200s", message)
                        continue
                    if parsed is not None:
                        yield parsed
        except (OSError, websockets.WebSocketException) as error:
            log.warning("Binance stream lost (%s); reconnecting in %.0f s", error, wait)
        await sleep(wait)
        wait = min(wait * 2, max_wait_s)


# --------------------------------------------------------------------------- the recorder

Key = tuple[str, timedelta]


class XmarketsRecorder:
    """The service: the stream into `SymbolBars`, closed bars into today's buffers, written
    once they close (in a worker thread, one write at a time), and a REST backfill after each
    (re)connect. Memory: today's bars per symbol and interval (at most 1,440 + 2,880), plus a
    day a backfill touches until it is written."""

    def __init__(
        self,
        store: XmarketStore,
        stream: Stream,
        backfill: Backfill | None,
        instruments: Sequence[Instrument] = INSTRUMENTS,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        grace: timedelta = GRACE,
        max_backfill: timedelta = MAX_BACKFILL,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        stall: timedelta = timedelta(seconds=STALL_S),
    ) -> None:
        self.store = store
        self.stall = stall
        self.live_ends: dict[str, datetime] = {}
        """Each symbol's newest 1-minute bar end closed from the live stream (the health check)."""
        self.reconnects = 0
        """Streams the watchdog dropped because no live bar closed for `stall`."""
        self._live_at: datetime | None = None
        self._live_dirty = False
        self._sleep = sleep
        self._stream = stream
        self._backfill = backfill
        self.instruments = {i.symbol: i for i in instruments}
        self.clock = clock
        self.grace = grace
        self.max_backfill = max_backfill
        self.builders = {s: SymbolBars(i, grace) for s, i in self.instruments.items()}
        self.buffers: dict[Key, dict[date, dict[datetime, XBar]]] = {}
        self._dirty: set[tuple[str, timedelta, date]] = set()
        self._write_lock = asyncio.Lock()
        self._backfills: set[asyncio.Task[None]] = set()

    async def run(self) -> None:
        """Until the stream ends (tests; live, it never does) or the task is cancelled (SIGINT);
        the last closed bars are written on the way out. A stream that ended lets its backfills
        finish first; a cancelled run cancels them."""
        await self._load_today()
        ticker = asyncio.create_task(self._every_second())
        ended = False
        try:
            while not ended:
                ended = await self._consume()
        finally:
            ticker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ticker
            for task in list(self._backfills):
                if not ended:
                    task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            await self.tick()

    async def _consume(self) -> bool:
        """One stream until it ends (True) or the watchdog drops it (False: connect again)."""
        async with contextlib.aclosing(self._stream()) as items:
            async for item in items:
                if isinstance(item, Connected):
                    self._on_connect(item.at)
                    continue
                if self._stalled(self.clock()):
                    self.reconnects += 1
                    log.warning(
                        "Binance: messages arrive but no live bar closed for %.0f s; reconnecting",
                        self.stall.total_seconds(),
                    )
                    return False
                builder = self.builders.get(item.symbol)
                if builder is None:
                    continue
                if isinstance(item, MarkUpdate):
                    builder.add_mark(item)
                else:
                    builder.add_kline(item)
        return True

    def _stalled(self, now: datetime) -> bool:
        return self._live_at is not None and now - self._live_at > self.stall

    async def tick(self) -> None:
        """Close the bars that are due, keep them, write what changed."""
        now = self.clock()
        for symbol, builder in self.builders.items():
            for bar in builder.close(now):
                self._keep(symbol, bar)
                if bar.interval_s == ONE_MINUTE.total_seconds():
                    self._live_at = now
                    self.live_ends[symbol] = max(self.live_ends.get(symbol, bar.end), bar.end)
                    self._live_dirty = True
        await self.flush(now)

    async def flush(self, now: datetime) -> None:
        if not self._dirty and not self._live_dirty:
            return
        async with self._write_lock:
            dirty, self._dirty = self._dirty, set()
            live_dirty, self._live_dirty = self._live_dirty, False
            jobs = [
                (s, i, d, list(self.buffers[(s, i)][d].values()))
                for s, i, d in sorted(dirty, key=lambda k: (k[0], k[1], k[2]))
            ]
            ends = self.latest_ends()
            live = dict(self.live_ends)
            try:
                await asyncio.to_thread(self._write, jobs, ends, live, now)
            except Exception:
                log.exception("writing the cross-asset bars failed; trying again next second")
                self._dirty |= dirty
                self._live_dirty |= live_dirty
                return
            today = now.date()
            for key, days in self.buffers.items():
                for day in [
                    d for d in days if d < today and (key[0], key[1], d) not in self._dirty
                ]:
                    del days[day]

    def latest_ends(self) -> dict[str, datetime]:
        ends = {}
        for (symbol, interval), days in self.buffers.items():
            if interval != ONE_MINUTE:
                continue
            starts = [s for bars in days.values() for s in bars]
            if starts:
                ends[symbol] = max(starts) + ONE_MINUTE
        return ends

    def _write(
        self,
        jobs: list[tuple[str, timedelta, date, list[XBar]]],
        ends: Mapping[str, datetime],
        live: Mapping[str, datetime],
        now: datetime,
    ) -> None:
        for symbol, interval, day, bars in jobs:
            self.store.write_day(symbol, interval, day, bars)
        if ends or live:
            self.store.write_latest(ends, now, live)

    def _keep(self, symbol: str, bar: XBar) -> None:
        interval = timedelta(seconds=bar.interval_s)
        day_bars = self.buffers.setdefault((symbol, interval), {}).setdefault(bar.start.date(), {})
        old = day_bars.get(bar.start)
        merged = bar if old is None else merge_bar(old, bar)
        if merged != old:
            day_bars[bar.start] = merged
            self._dirty.add((symbol, interval, bar.start.date()))

    async def _load_today(self) -> None:
        today = self.clock().date()
        for symbol in self.instruments:
            for interval in INTERVALS:
                bars = await asyncio.to_thread(self.store.read_day, symbol, interval, today)
                self.buffers.setdefault((symbol, interval), {})[today] = {b.start: b for b in bars}

    async def _every_second(self) -> None:
        while True:
            await asyncio.sleep(1 - self.clock().microsecond / 1_000_000)
            try:
                await self.tick()
            except Exception:
                log.exception("closing the cross-asset bars failed; going on")

    def _on_connect(self, at: datetime) -> None:
        log.info("Binance stream connected at %s; backfilling the gap", f"{at:%H:%M:%S}")
        self._live_at = self.clock()  # the watchdog counts from the connect
        for builder in self.builders.values():
            builder.reset(at)
        if self._backfill is None:
            return
        task = asyncio.create_task(self._run_backfill(at))
        self._backfills.add(task)
        task.add_done_callback(self._backfills.discard)

    async def _run_backfill(self, at: datetime) -> None:
        """After the joined minute has closed (its REST index is then complete), each symbol's
        1-minute bars from its newest one (asked again: it may be partial) to that minute."""
        assert self._backfill is not None
        end = bucket_start(at, ONE_MINUTE) + ONE_MINUTE
        delay = (end + self.grace + timedelta(seconds=1) - self.clock()).total_seconds()
        if delay > 0:
            await self._sleep(delay)
        for symbol, instrument in self.instruments.items():
            start = await self._gap_start(symbol, at)
            if start >= end:
                continue
            try:
                bars = await asyncio.to_thread(self._backfill, instrument, start, end)
            except Exception:
                log.exception("%s: backfill %s-%s failed; the gap stays", symbol, start, end)
                continue
            for bar in bars:
                day = bar.start.date()
                key = (symbol, ONE_MINUTE)
                if day not in self.buffers.setdefault(key, {}):
                    stored = await asyncio.to_thread(self.store.read_day, symbol, ONE_MINUTE, day)
                    self.buffers[key][day] = {b.start: b for b in stored}
                self._keep(symbol, bar)
            log.info("%s: backfilled %d minute(s) from %s", symbol, len(bars), f"{start:%H:%M}")

    async def _gap_start(self, symbol: str, at: datetime) -> datetime:
        """From the newest stored minute before the joined one (asked again: it may be
        partial), at most `max_backfill` back; with nothing stored, from today's midnight UTC."""
        joined = bucket_start(at, ONE_MINUTE)
        floor = joined - self.max_backfill
        known = [
            s
            for bars in self.buffers.get((symbol, ONE_MINUTE), {}).values()
            for s in bars
            if s < joined
        ]
        newest = max(known) if known else await asyncio.to_thread(self.store.last_start, symbol, at)
        if newest is None or newest >= joined:
            newest = datetime.combine(at.date(), time.min, UTC)
        return max(floor, newest)


# --------------------------------------------------------------------------- the CLI


def to_ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def backfill_days(
    store: XmarketStore, api: Backfill, instruments: Sequence[Instrument], start: date, end: date
) -> int:
    """`adl-xmarkets backfill`: 1-minute bars from REST for [start, end), one day a call, merged
    into what is stored (the more complete side wins, `merge_bar`)."""
    day = start
    while day < end:
        begin = datetime.combine(day, time.min, UTC)
        for instrument in instruments:
            fetched = api(instrument, begin, begin + timedelta(days=1))
            stored = {b.start: b for b in store.read_day(instrument.symbol, ONE_MINUTE, day)}
            for bar in fetched:
                old = stored.get(bar.start)
                stored[bar.start] = bar if old is None else merge_bar(old, bar)
            store.write_day(instrument.symbol, ONE_MINUTE, day, stored.values())
            log.info("%s %s: %d minute(s) from REST", instrument.symbol, day, len(fetched))
        day += timedelta(days=1)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adl-xmarkets", description=__doc__.splitlines()[0])
    parser.add_argument("--root", default="data", help="where the Parquet files go (gitignored)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("record", help="stream and store the bars (the xmarkets service)")
    fill = sub.add_parser("backfill", help="1-minute bars from Binance's public REST")
    fill.add_argument("--start", required=True, help="UTC day, e.g. 2026-12-20")
    fill.add_argument("--end", required=True, help="UTC day, exclusive")
    age = sub.add_parser("age", help="exit 0 when the newest live 1-minute bar is fresh")
    age.add_argument("--symbol", default="QQQUSDT", help="a symbol, or 'all'")
    age.add_argument("--max-age", type=float, help=f"seconds still healthy ({LIVE_MAX_AGE_S:.0f})")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    store = XmarketStore(Path(args.root))
    if args.command == "age":
        return health.check("xmarkets", store.root, args.symbol, datetime.now(UTC), args.max_age)
    api = BinancePublic()
    if args.command == "backfill":
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        return backfill_days(store, api.bars, INSTRUMENTS, start, end)
    symbols = [i.symbol for i in INSTRUMENTS]
    recorder = XmarketsRecorder(store, lambda: binance_stream(symbols), api.bars)
    with contextlib.suppress(KeyboardInterrupt):  # Ctrl-C / SIGINT: the last bars are written
        asyncio.run(recorder.run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
