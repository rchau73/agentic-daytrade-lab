"""The monitor's live chart draws a lost feed as missing, never as flat filler candles (#369).

The rule is `data/candle_recorder.py`'s (#294): a hole in `trade_seq` says trades were missed, so
the buckets between the two trades get no candle; a quiet market, whose sequence goes on, still
gets its no-trade candles. Seeding takes the recorder's store as it is, gaps included. Pure: made
up trades and times, no network.
"""

from datetime import timedelta

from agentic_daytrade_lab.monitor.market import THIRTY_S, Market, seed
from tests.test_monitor import T0, candles, trade

MINUTE = timedelta(minutes=1)


def test_the_feed_drops_for_3_minutes_and_no_flat_bar_is_drawn() -> None:
    """Given the monitor's trade stream reconnects after 3 minutes, when the chart redraws,
    then no flat bar is drawn for those minutes, and the gap shows as missing."""
    market = Market("BTC", candles(20, end=T0), started=T0)
    market.add(trade(T0 + timedelta(seconds=5), 100_050.0, seq=100))
    market.drain(T0 + timedelta(seconds=6))
    market.set_stream(False, T0 + timedelta(seconds=20))  # the stream drops
    market.set_stream(True, T0 + 3 * MINUTE)  # and is back: trades 101-499 were missed
    market.add(trade(T0 + 3 * MINUTE + timedelta(seconds=5), 100_300.0, seq=500))
    market.drain(T0 + 3 * MINUTE + timedelta(seconds=36))  # the 12:03:00 candle closes
    got, indicators = market.history("30s", T0, T0 + 10 * MINUTE)
    assert [c.start for c in got] == [T0, T0 + 3 * MINUTE]  # nothing between: missing
    assert all(c.volume > 0 for c in got)
    assert [i.start for i in indicators] == [c.start for c in got]


def test_a_quiet_market_still_gets_its_no_trade_candles() -> None:
    """No hole in the sequence: the buckets between are a real quiet market."""
    market = Market("BTC", candles(20, end=T0), started=T0)
    market.add(trade(T0 + timedelta(seconds=5), 100_050.0, seq=100))
    market.add(trade(T0 + 3 * MINUTE + timedelta(seconds=5), 100_300.0, seq=101))
    market.drain(T0 + 3 * MINUTE + timedelta(seconds=36))
    got, _ = market.history("30s", T0, T0 + 10 * MINUTE)
    assert [c.start for c in got] == [T0 + i * THIRTY_S for i in range(7)]
    quiet = got[1:6]
    assert all(c.volume == 0 and c.close == 100_050.0 == c.open for c in quiet)


def test_the_first_trade_after_a_start_with_no_sequence_known_opens_a_gap() -> None:
    """Stored candles and no trades history read (none known): the time until the first live
    trade is not known to be quiet, so it stays missing."""
    market = Market("BTC", candles(20, end=T0), started=T0)
    market.add(trade(T0 + 2 * MINUTE + timedelta(seconds=5), 100_200.0, seq=900))
    market.drain(T0 + 2 * MINUTE + timedelta(seconds=36))
    got, _ = market.history("30s", T0, T0 + 10 * MINUTE)
    assert [c.start for c in got] == [T0 + 2 * MINUTE]


def test_a_hole_then_a_quiet_spell_fills_only_the_quiet_part() -> None:
    market = Market("BTC", candles(20, end=T0), started=T0, last_seq=99)
    market.add(trade(T0 + timedelta(seconds=5), 100_050.0, seq=100))  # follows the seed
    market.add(trade(T0 + MINUTE + timedelta(seconds=5), 100_100.0, seq=150))  # a hole
    market.add(trade(T0 + 2 * MINUTE + timedelta(seconds=5), 100_150.0, seq=151))  # quiet
    market.drain(T0 + 2 * MINUTE + timedelta(seconds=36))
    got, _ = market.history("30s", T0, T0 + 10 * MINUTE)
    assert [(c.start, c.volume > 0) for c in got] == [
        (T0, True),
        (T0 + MINUTE, True),
        (T0 + MINUTE + THIRTY_S, False),  # quiet: a no-trade candle at the previous close
        (T0 + 2 * MINUTE, True),
    ]


def test_seed_keeps_the_stores_gaps_and_fills_none_it_does_not_know() -> None:
    """The store as the recorder wrote it, a missing minute included; the history read from its
    end with no trade before it: the buckets up to the first trade stay missing."""
    stored = [c for c in candles(20, end=T0) if not T0 - 4 * MINUTE <= c.start < T0 - 3 * MINUTE]
    trades = [
        trade(T0 + MINUTE + timedelta(seconds=5), 100_100.0, seq=10),
        trade(T0 + 2 * MINUTE + timedelta(seconds=5), 100_200.0, seq=11),  # quiet between
        trade(T0 + 4 * MINUTE + timedelta(seconds=5), 100_400.0, seq=40),  # a hole
        trade(T0 + 5 * MINUTE + timedelta(seconds=5), 100_500.0, seq=41),  # the forming bucket
    ]
    closed, forming, last_seq = seed(stored, trades, T0 + 5 * MINUTE + timedelta(seconds=10))
    assert [c for c in closed if c.start < T0] == stored  # the store's gap stays
    after = [(c.start, c.trades) for c in closed if c.start >= T0]
    assert after == [
        (T0 + MINUTE, 1),  # nothing at 12:00 and 12:00:30: not known to be quiet
        (T0 + MINUTE + THIRTY_S, 0),  # quiet: the sequence went on
        (T0 + 2 * MINUTE, 1),
        (T0 + 4 * MINUTE, 1),  # 12:02:30-12:04:00 missing: the sequence jumped
    ]
    assert [t.seq for t in forming] == [41] and last_seq == 41


def test_seed_fills_a_known_quiet_spell_of_any_length() -> None:
    """A trade inside the last stored candle says where the sequence was: a quiet market after
    the store is filled, however long (the recorder writes the same no-trade candles)."""
    stored = candles(10, end=T0)
    trades = [
        trade(T0 - timedelta(seconds=5), 1.0, seq=1),  # inside the last stored candle
        trade(T0 + 8 * MINUTE + timedelta(seconds=5), 100_100.0, seq=2),
    ]
    closed, _, _ = seed(stored, trades, T0 + 9 * MINUTE)
    after = [c for c in closed if c.start >= T0]
    assert [c.start for c in after] == [T0 + i * THIRTY_S for i in range(17)]
    assert all(c.trades == 0 for c in after[:-1]) and after[-1].trades == 1
