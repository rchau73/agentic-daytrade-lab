"""The live market the chart page shows: candles and indicators on 30 s, 5 min, 15 min and 1 h.

Pure: no clock, no I/O, so the tests drive it with made-up trades and times. The server feeds it
trades from Deribit (`add`) and asks it a few times a second what changed (`drain`).

- One series is kept: the closed 30-second candles (from the candle store, then live). The 5 min,
  15 min and 1 h candles are built from it with `aggregate`, so every timeframe comes from the
  same trades, as in `indicators.by_timeframe`.
- The forming candle of each timeframe is sent with its indicators, so the chart moves with each
  trade. The bot never reads these: it decides on closed candles only.
- The indicators are `data/indicators.py`'s, never recomputed here or in the browser.
- #416: each timeframe's SMA200 (display only: no rule reads it) is `indicators.sma` on that
  timeframe's own closed candles, so it starts at the 200th real closed candle. Missing candles
  are not filled, so a gap is skipped, never averaged in as a made-up bar; `sma200_needs` says
  how many more closed candles it waits for. The history kept (`KEEP`) holds 200 hours.
- A lost feed is drawn as missing (#369), by `data/candle_recorder.py`'s rule (#294): Deribit
  numbers an instrument's trades (`trade_seq`) with no holes, so a trade more than one past the
  last says trades were missed between the two. The buckets between them get no candle (never a
  flat filler); a quiet market, whose sequence goes on with no hole, still gets its no-trade
  candles at the previous close. At start the stored candles are taken as the recorder wrote
  them, gaps included, and a no-trade candle after them only when the trades read say the
  sequence went on.
"""

import bisect
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

from agentic_daytrade_lab.data.candles import (
    Candle,
    Trade,
    Window,
    aggregate,
    bucket_start,
    build_candles,
    flat_gap,
    overlaps,
)
from agentic_daytrade_lab.data.indicators import (
    EMA_PERIOD,
    RSI_PERIOD,
    SMA200_PERIOD,
    SMA_PERIOD,
    SWING_FRACTAL,
    IndicatorSet,
    indicator_set,
    sma,
    typical_price,
)
from agentic_daytrade_lab.data.indicators import SwingKind as SwingKindEnum
from agentic_daytrade_lab.monitor.schema import (
    CandleData,
    CandleMessage,
    IndicatorData,
    IndicatorMessage,
    StreamState,
    SwingKind,
    Timeframe,
)

THIRTY_S = timedelta(seconds=30)
TIMEFRAMES: dict[Timeframe, timedelta] = {
    "30s": THIRTY_S,
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
}
SWING_SIDES: dict[Timeframe, int] = {
    "30s": SWING_FRACTAL,
    "5m": SWING_FRACTAL,
    "15m": SWING_FRACTAL,
    "1h": SWING_FRACTAL,
}
"""Each timeframe's swing fractal (#153): 5 candles on each side on every chart, as the 5-minute
swing the bot trades by (#149, 2026-12-18), so the markers follow one rule. Only the monitor's
map: the trading code's 15-minute and 1-hour swings (`HIGHER_SWING_FRACTAL`) are unchanged."""
KEEP = timedelta(days=9)
"""How much 30 s history is kept: the 15 min and 1 h charts load the last 7 days (2026-12-19),
and #416's 1 h SMA200 needs 200 closed hours (8.3 days) before it. The 30 s store keeps 90 days
(`data/retention.py`). The cut is on a whole hour (`keep_since`), so the oldest 1 h candle is
never built from part of its hour."""
ONE_HOUR = timedelta(hours=1)
CLOSE_GRACE = timedelta(seconds=1)
"""A 30 s candle is closed by the clock this long after its end, if no later trade closed it
first: Deribit's 100 ms batches can carry a trade a little after its time."""
WARM_UP = max(10 * max(EMA_PERIOD, SMA_PERIOD, RSI_PERIOD), SMA200_PERIOD)
"""Closed candles given to the forming candle's indicators besides its session (VWAP): enough
for the EMA and RSI to forget where they started (a 1e-7 difference at most), and for the
SMA200's window (#416)."""


def keep_since(end: datetime) -> datetime:
    """The oldest 30 s candle kept when the newest ends at `end`: `KEEP` back, on a whole hour."""
    return bucket_start(end - KEEP, ONE_HOUR)


MarketUpdate = CandleMessage | IndicatorMessage


@dataclass(frozen=True)
class Stream:
    state: StreamState
    since: datetime


class Market:
    """Closed 30 s candles, the forming one, and every timeframe built from them."""

    def __init__(
        self, asset: str, history: Sequence[Candle], started: datetime, last_seq: int = 0
    ) -> None:
        if history and history[0].interval != THIRTY_S:
            raise ValueError(f"expected 30-second candles, got {history[0].interval}")
        self.asset = asset
        self._closed30: list[Candle] = sorted(history, key=lambda c: c.start)
        self._forming: list[Trade] = []
        self._forming_start: datetime | None = None
        self._last_seq = last_seq
        self._last_time: datetime | None = None
        self._missing: list[Window] = []
        """The times the feed was lost (#369): no no-trade candle is made there."""
        self._dirty = False
        self._pending: list[MarketUpdate] = []
        self._closed: dict[Timeframe, list[Candle]] = {}
        self._indicators: dict[Timeframe, IndicatorSet] = {}
        self._sma200: dict[Timeframe, list[float | None]] = {}
        """#416: each timeframe's SMA200, aligned with `_closed` (display only)."""
        self._swings: dict[Timeframe, dict[datetime, SwingKind]] = {}
        self._latest: dict[Timeframe, tuple[CandleData, IndicatorData]] = {}
        self.stream = Stream("reconnecting", started)
        for tf in TIMEFRAMES:
            self._rebuild(tf)

    # --- input -------------------------------------------------------------------------------

    def add(self, trade: Trade) -> None:
        """One trade from the stream. Repeats (by sequence) and trades for a closed candle are
        dropped: a closed candle never changes. A hole in the sequence (#369), or the first
        sequence seen after stored candles with none known, opens a missing window."""
        if trade.seq and trade.seq <= self._last_seq:
            return
        if trade.seq and (self._last_seq or self._closed30) and trade.seq != self._last_seq + 1:
            self._lost(trade.time)
        self._last_seq = max(self._last_seq, trade.seq)
        self._last_time = trade.time
        start = bucket_start(trade.time, THIRTY_S)
        if self._closed30 and start < self._closed30[-1].end:
            return
        if self._forming_start is not None and start != self._forming_start:
            self._close()
        self._forming_start = start
        self._forming.append(trade)
        self._dirty = True

    def set_stream(self, live: bool, now: datetime) -> None:
        state: StreamState = "live" if live else "reconnecting"
        if state != self.stream.state:
            self.stream = Stream(state, now)

    def close_stream(self, now: datetime) -> None:
        self.stream = Stream("closed", now)

    # --- output ------------------------------------------------------------------------------

    def drain(self, now: datetime) -> list[MarketUpdate]:
        """What changed since the last call: closed candles first, then the forming ones.

        Called a few times a second; this is what keeps the forming candle at most 4 updates a
        second however fast the trades come (ADR 0008).
        """
        start = self._forming_start
        if start is not None and now >= start + THIRTY_S + CLOSE_GRACE:
            self._close()
        out, self._pending = self._pending, []
        if self._dirty:
            self._dirty = False
            for tf in TIMEFRAMES:
                latest = self._forming_of(tf)
                if latest:
                    self._latest[tf] = latest
                    out.extend(self._messages(*latest, now))
        return out

    def history(
        self, tf: Timeframe, start: datetime, end: datetime
    ) -> tuple[list[CandleData], list[IndicatorData]]:
        """The candles starting in [start, end) and their indicators; the forming one last."""
        closed = self._closed[tf]
        first = bisect.bisect_left(closed, start, key=lambda c: c.start)
        last = bisect.bisect_left(closed, end, key=lambda c: c.start)
        candles = [_candle(tf, closed[i], closed=True) for i in range(first, last)]
        indicators = [self._closed_indicator(tf, i) for i in range(first, last)]
        latest = self._latest.get(tf)
        if latest and start <= latest[0].start < end:
            candles.append(latest[0])
            indicators.append(latest[1])
        return candles, indicators

    def last_closed_end(self) -> datetime | None:
        """When the newest closed 30 s candle ended: its age is the `candles_30s` freshness."""
        return self._closed30[-1].end if self._closed30 else None

    # --- inside ------------------------------------------------------------------------------

    def _lost(self, until: datetime) -> None:
        """Trades were missed from the last known trade (else the last closed candle's end)
        until `until`: those buckets stay missing."""
        start = self._last_time or (self._closed30[-1].end if self._closed30 else until)
        if start < until:
            self._missing.append((start, until))

    def _close(self) -> None:
        """Close the forming 30 s candle, and every bigger candle it was the last part of."""
        start, trades = self._forming_start, self._forming
        self._forming, self._forming_start = [], None
        if start is None:
            return
        built = build_candles(trades, THIRTY_S, now=start + THIRTY_S)
        if not built:  # only off-book trades: they set no price
            return
        quiet = flat_gap(self._closed30[-1], built[0].start) if self._closed30 else []
        new = [c for c in quiet if not overlaps(c, self._missing)]  # #369: a lost feed is missing
        new.extend(built)
        self._closed30.extend(new)
        self._closed30 = _since(self._closed30, keep_since(self._closed30[-1].end))
        first = self._closed30[0].start
        self._missing = [w for w in self._missing if w[1] > first]  # bounded by KEEP
        self._dirty = True
        for tf, interval in TIMEFRAMES.items():
            if any(c.end == bucket_start(c.end, interval) for c in new):
                self._rebuild(tf)
                since = bucket_start(new[0].start, interval)
                self._pending.extend(self._closed_messages(tf, since, new[-1].end))

    def _rebuild(self, tf: Timeframe) -> None:
        interval = TIMEFRAMES[tf]
        candles = (
            self._closed30
            if interval == THIRTY_S
            else aggregate(self._closed30, interval, partial=True)
        )
        if candles and candles[-1].end > self._closed30[-1].end:
            candles = candles[:-1]  # its bucket is still forming
        self._closed[tf] = candles
        self._indicators[tf] = indicator_set(candles, SWING_SIDES[tf])
        self._sma200[tf] = sma([c.close for c in candles], SMA200_PERIOD)
        self._swings[tf] = _swings(self._indicators[tf])

    def _closed_indicator(self, tf: Timeframe, i: int) -> IndicatorData:
        """The indicators of the `i`-th closed candle of `tf`, its SMA200 included (#416)."""
        sma200 = Sma200(self._sma200[tf][i], _needs(i + 1))
        return _indicator(tf, self._indicators[tf], i, self._swings[tf], sma200)

    def _closed_messages(self, tf: Timeframe, since: datetime, now: datetime) -> list[MarketUpdate]:
        """The candles that closed (from `since`: a quiet gap closes several), and their
        indicators from the timeframe's swing side (`SWING_SIDES`) candles before: a swing is
        known only that many candles after it, so its candle's indicator is sent again with
        it."""
        closed = self._closed[tf]
        first = bisect.bisect_left(closed, since, key=lambda c: c.start)
        out: list[MarketUpdate] = [
            self._envelope(_candle(tf, closed[i], closed=True), now)
            for i in range(first, len(closed))
        ]
        for i in range(max(0, min(first, len(closed) - 1) - SWING_SIDES[tf]), len(closed)):
            out.append(self._envelope(self._closed_indicator(tf, i), now))
        self._latest.pop(tf, None)
        return out

    def _forming_of(self, tf: Timeframe) -> tuple[CandleData, IndicatorData] | None:
        """The forming candle of `tf` and its indicators, or None without a forming 30 s one."""
        if self._forming_start is None:
            return None
        forming = build_candles(self._forming, THIRTY_S, now=self._forming_start + THIRTY_S)
        if not forming:
            return None
        interval = TIMEFRAMES[tf]
        bucket = bucket_start(self._forming_start, interval)
        parts = _since(self._closed30, bucket) + forming if interval != THIRTY_S else forming
        candle = aggregate(parts, interval, partial=True)[-1]
        closed = self._closed[tf]
        session = bucket.replace(hour=0, minute=0, second=0, microsecond=0)
        first = min(
            bisect.bisect_left(closed, session, key=lambda c: c.start),
            max(0, len(closed) - WARM_UP),
        )
        ind = indicator_set([*closed[first:], candle], SWING_SIDES[tf])
        # #416: the forming candle's SMA200 moves with its close, as the SMA 20 does, once the
        # line has started (200 closed candles); before that, nothing is drawn
        needs = _needs(len(closed))
        average = sma([c.close for c in ind.candles], SMA200_PERIOD)[-1] if needs == 0 else None
        last = _indicator(tf, ind, len(ind.candles) - 1, {}, Sma200(average, needs))
        return _candle(tf, candle, closed=False), last

    def _messages(
        self, candle: CandleData, indicator: IndicatorData, now: datetime
    ) -> list[MarketUpdate]:
        return [self._envelope(candle, now), self._envelope(indicator, now)]

    def _envelope(self, data: CandleData | IndicatorData, now: datetime) -> MarketUpdate:
        if isinstance(data, CandleData):
            return CandleMessage(asset=self.asset, ts=now, data=data)
        return IndicatorMessage(asset=self.asset, ts=now, data=data)


def _since(candles: list[Candle], start: datetime) -> list[Candle]:
    return candles[bisect.bisect_left(candles, start, key=lambda c: c.start) :]


def _candle(tf: Timeframe, c: Candle, closed: bool) -> CandleData:
    return CandleData(
        tf=tf,
        start=c.start,
        open=c.open,
        high=c.high,
        low=c.low,
        close=c.close,
        volume=c.volume,
        buy_volume=c.buy_volume,
        sell_volume=c.sell_volume,
        volume_btc=c.volume / typical_price(c),
        closed=closed,
    )


def _swings(ind: IndicatorSet) -> dict[datetime, SwingKind]:
    """The swing of each candle that has one, by its start (a high wins over a low)."""
    out: dict[datetime, SwingKind] = {}
    for swing in ind.swings:
        out.setdefault(swing.time, "high" if swing.kind is SwingKindEnum.HIGH else "low")
    return out


@dataclass(frozen=True)
class Sma200:
    """#416: a candle's SMA200 (None before the 200th closed candle) and how many more closed
    candles it waits for (0 once it is drawn)."""

    value: float | None
    needs: int


def _needs(closed: int) -> int:
    """The closed candles still missing before the SMA200 draws, with `closed` of them."""
    return max(0, SMA200_PERIOD - closed)


def _indicator(
    tf: Timeframe,
    ind: IndicatorSet,
    i: int,
    swings: Mapping[datetime, SwingKind],
    sma200: Sma200,
) -> IndicatorData:
    c = ind.candles[i]
    return IndicatorData(
        tf=tf,
        start=c.start,
        ema9=ind.ema9[i],
        sma20=ind.sma20[i],
        sma200=sma200.value,
        sma200_needs=sma200.needs,
        vwap=ind.vwap[i],
        vwap_p1=ind.vwap_p1[i],
        vwap_m1=ind.vwap_m1[i],
        vwap_p2=ind.vwap_p2[i],
        vwap_m2=ind.vwap_m2[i],
        rsi14=ind.rsi14[i],
        delta=c.delta / typical_price(c),
        swing=swings.get(c.start),
    )


def seed(
    stored: Iterable[Candle], trades: Sequence[Trade], now: datetime
) -> tuple[list[Candle], list[Trade], int]:
    """The history a `Market` starts from: stored 30 s candles, then the candles built from the
    trades read since the last of them (the gap until now), and the trades of the bucket still
    forming, which go through `Market.add`. Also the last trade sequence, so the live stream's
    repeats are skipped.

    #369: the stored candles are the recorder's, gaps included: none is filled here. After
    them, a bucket with no trade becomes a no-trade candle only where the trades read say the
    sequence went on (`_holes`); elsewhere it stays missing."""
    closed = sorted(stored, key=lambda c: c.start)
    forming_start = bucket_start(now, THIRTY_S)
    after = closed[-1].end if closed else None
    gap = [t for t in trades if after is None or t.time >= after]
    missing = _holes(trades, after, gap)
    built = build_candles(gap, THIRTY_S, now=forming_start, missing=missing)
    if closed and built:
        quiet = flat_gap(closed[-1], built[0].start)
        closed.extend(c for c in quiet if not overlaps(c, missing))
    closed.extend(built)
    forming = [t for t in gap if t.time >= forming_start]
    return closed, forming, max((t.seq for t in trades), default=0)


def _holes(trades: Sequence[Trade], after: datetime | None, gap: Sequence[Trade]) -> list[Window]:
    """Where the trades read do not say the sequence went on: between two trades whose
    `trade_seq` jumps, and from the stored candles' end (`after`) to the first trade after it
    when no trade before it is known (the history read from that end, or capped)."""
    known = sorted((t for t in trades if t.seq), key=lambda t: t.seq)
    out: list[Window] = [(a.time, b.time) for a, b in pairwise(known) if b.seq != a.seq + 1]
    if after is not None and gap and not any(t.time < after for t in known):
        out.append((after, gap[0].time))
    return out
