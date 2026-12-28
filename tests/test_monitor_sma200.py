"""#416: the SMA200 the charts and the DOM draw, on each timeframe's own closed candles.

Display only: no rule reads it (the bot's `IndicatorSet` does not carry it). It starts at the
200th real closed candle; with fewer, the indicator says how many more it needs. A gap in the
candles is a gap: no candle is made up there, and the average skips it (rule 11).
"""

from datetime import UTC, datetime, timedelta
from statistics import fmean

import pytest

from agentic_daytrade_lab.data.candles import Candle, Side, Trade, aggregate
from agentic_daytrade_lab.data.indicators import SMA200_PERIOD, IndicatorSet
from agentic_daytrade_lab.monitor.market import (
    KEEP,
    THIRTY_S,
    TIMEFRAMES,
    Market,
    keep_since,
)
from agentic_daytrade_lab.monitor.schema import IndicatorData

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
ONE_HOUR = timedelta(hours=1)


def thirties(n: int, end: datetime = T0) -> list[Candle]:
    """`n` closed 30 s candles ending at `end`, their closes moving so averages differ."""
    out = []
    for i in range(n):
        start = end - (n - i) * THIRTY_S
        price = 100_000.0 + (i % 11) * 7 - (i % 5) * 3 + i * 0.01
        out.append(Candle(start, THIRTY_S, price, price + 8, price - 8, price + 2, 500.0, 300.0, 4))
    return out


def closed_indicators(market: Market, tf: str, since: datetime) -> list[IndicatorData]:
    _, indicators = market.history(tf, since, T0)  # type: ignore[arg-type]
    return indicators


def test_each_timeframe_draws_the_sma200_of_its_own_closes() -> None:
    """Given at least 200 closed candles on each timeframe, then each chart's SMA200 is the mean
    of its own last 200 closes."""
    history = thirties(202 * 120)  # 202 hours of 30 s candles
    market = Market("BTC", history, started=T0)
    for tf, interval in TIMEFRAMES.items():
        bars = history if interval == THIRTY_S else aggregate(history, interval)
        drawn = closed_indicators(market, tf, bars[-3].start)
        assert [d.start for d in drawn] == [c.start for c in bars[-3:]]
        for back, got in zip((3, 2, 1), drawn, strict=True):
            window = bars[len(bars) - back - SMA200_PERIOD + 1 : len(bars) - back + 1]
            assert got.sma200 == pytest.approx(fmean(c.close for c in window)), tf
            assert got.sma200_needs == 0


def test_with_150_closed_hours_the_1h_sma200_needs_50_more_bars() -> None:
    """Given the 1 h store holds 150 closed bars, then the 1 h chart draws no SMA200 and says it
    needs 50 more bars; the 5 min chart, with 1,800 of them, draws its own."""
    market = Market("BTC", thirties(150 * 120), started=T0)
    hours = closed_indicators(market, "1h", T0 - 200 * ONE_HOUR)
    assert len(hours) == 150
    assert all(h.sma200 is None for h in hours)
    assert hours[-1].sma200_needs == 50
    assert hours[0].sma200_needs == 199
    fives = closed_indicators(market, "5m", T0 - timedelta(minutes=10))
    assert all(f.sma200 is not None and f.sma200_needs == 0 for f in fives)


def test_the_sma200_starts_at_the_200th_closed_candle() -> None:
    market = Market("BTC", thirties(205), started=T0)
    drawn = closed_indicators(market, "30s", T0 - 300 * THIRTY_S)
    assert [d.sma200 is None for d in drawn[:199]] == [True] * 199
    assert drawn[198].sma200_needs == 1
    assert drawn[199].sma200 is not None and drawn[199].sma200_needs == 0


def test_a_gap_is_skipped_never_filled() -> None:
    """Twenty 5-minute candles lost in the middle: no candle or SMA200 is drawn there, the
    average is of the last 200 real candles, and the count of bars needed is of real ones."""
    history = thirties(230 * 10)  # 230 five-minute candles
    lost = range(100 * 10, 120 * 10)  # five-minute candles 100 to 119
    kept = [c for i, c in enumerate(history) if i not in lost]
    market = Market("BTC", kept, started=T0)
    real = aggregate(kept, timedelta(minutes=5))
    assert len(real) == 210
    drawn = closed_indicators(market, "5m", history[0].start)
    assert [d.start for d in drawn] == [c.start for c in real]
    gap = {history[i].start for i in lost}
    assert not gap & {d.start for d in drawn}
    # the 200th real candle is the first with an SMA200, though 220 buckets have passed by then
    assert drawn[198].sma200 is None and drawn[198].sma200_needs == 1
    assert drawn[199].sma200 == pytest.approx(fmean(c.close for c in real[:200]))
    assert drawn[-1].sma200 == pytest.approx(fmean(c.close for c in real[-200:]))


def test_the_forming_candles_sma200_moves_with_its_close() -> None:
    history = thirties(200)
    market = Market("BTC", history, started=T0)
    market.add(Trade(T0 + timedelta(seconds=2), 101_000.0, 1000.0, Side.BUY, "1", seq=1))
    got = {(m.data.tf, m.type): m.data for m in market.drain(T0 + timedelta(seconds=2))}
    forming = got[("30s", "indicator")]
    assert isinstance(forming, IndicatorData)
    closes = [c.close for c in history[-199:]] + [101_000.0]
    assert forming.sma200 == pytest.approx(fmean(closes))
    assert forming.sma200_needs == 0
    # the 5 min chart has 20 closed candles: nothing drawn, 180 more needed
    five = got[("5m", "indicator")]
    assert isinstance(five, IndicatorData)
    assert five.sma200 is None and five.sma200_needs == 180


def test_the_history_kept_holds_200_closed_hours_cut_on_a_whole_hour() -> None:
    assert KEEP >= (SMA200_PERIOD + 1) * ONE_HOUR
    end = datetime(2026, 12, 18, 12, 30, 30, tzinfo=UTC)
    assert keep_since(end) == datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def test_a_close_trims_the_oldest_candles_on_a_whole_hour() -> None:
    """The oldest 1 h candle kept is a whole hour, never part of one."""
    last = T0 - THIRTY_S  # the candle closed next ends at 12:00, closing an hour
    history = thirties(int(KEEP / THIRTY_S) + 90, end=last)  # 45 minutes more than KEEP
    market = Market("BTC", history, started=T0)
    market.add(Trade(last + timedelta(seconds=1), 100_000.0, 1000.0, Side.BUY, "1", seq=1))
    market.add(Trade(T0 + timedelta(seconds=1), 100_000.0, 1000.0, Side.BUY, "2", seq=2))
    market.drain(T0 + timedelta(seconds=1))
    assert history[0].start.minute == 14  # the store held part of an hour
    for tf in ("30s", "1h"):
        candles, _ = market.history(tf, T0 - KEEP - 2 * ONE_HOUR, T0)
        assert candles[0].start == keep_since(T0) == datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def test_the_bots_indicator_set_has_no_sma200() -> None:
    """Display only (#416): no rule can read the SMA200, the bot's indicators do not carry it."""
    assert "sma200" not in IndicatorSet.__dataclass_fields__
