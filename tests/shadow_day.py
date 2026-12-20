"""A recorded day for the shadow runner's replay tests (#178).

The 5-minute candles of BTC-PERPETUAL from 2026-12-15 22:00 to 2026-12-16 23:55 UTC, as the
monitor recorded them (`fixtures/btc_perpetual_5m_2026-12-16.csv`), split into 30-second candles
and one-second flow rows by a fixed rule (no randomness): each 5-minute candle walks open ->
its nearer extreme -> the other extreme -> close over ten 30 s candles, and each second carries a
share of its candle's volume, the sellers' share larger on a falling candle, the bids absorbing
part of the selling near the candle's low (the asks near its high). The prices and the volumes'
shape are the recorded day's; the per-second split is the fixture's own.
"""

import csv
from datetime import datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow

CSV = Path(__file__).parent / "fixtures" / "btc_perpetual_5m_2026-12-16.csv"
THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
SECOND = timedelta(seconds=1)
USD_PER_BTC = 45_000.0  # the CSV's volume is in BTC; the stores count the perpetual in USD


def five_minute() -> list[Candle]:
    out = []
    with CSV.open() as rows:
        for raw in csv.DictReader(rows):
            o, h, low, c = (float(raw[k]) for k in ("open", "high", "low", "close"))
            volume = float(raw["volume"]) * USD_PER_BTC
            buy = volume * (0.6 if c >= o else 0.4)
            start = datetime.fromisoformat(raw["start"])
            out.append(Candle(start, FIVE_MIN, o, h, low, c, buy, volume - buy, 100))
    return out


def _path(c: Candle) -> list[float]:
    """Eleven points from open to close through both extremes, nearer extreme first."""
    first, second = (c.low, c.high) if c.open - c.low <= c.high - c.open else (c.high, c.low)
    legs = [(c.open, first, 3), (first, second, 4), (second, c.close, 3)]
    points = [c.open]
    for a, b, n in legs:
        points += [a + (b - a) * (i + 1) / n for i in range(n)]
    return [round(p * 2) / 2 for p in points]


def thirty_second(candles_5m: list[Candle]) -> list[Candle]:
    out = []
    for c in candles_5m:
        points = _path(c)
        weights = [1, 2, 3, 1, 1, 1, 2, 3, 1, 1]
        for i in range(10):
            a, b = points[i], points[i + 1]
            share = weights[i] / sum(weights)
            # a wick at the extremes: the candle reaches a bit beyond where it closes
            high, low = max(a, b), min(a, b)
            if b == c.low or a == c.low:
                close = round((low + (high - low) * 0.7) * 2) / 2 if b == c.low else b
                o = a
            else:
                close, o = b, a
            out.append(
                Candle(
                    c.start + i * THIRTY_S,
                    THIRTY_S,
                    o,
                    max(high, o, close),
                    min(low, o, close),
                    close,
                    c.buy_volume * share,
                    c.sell_volume * share,
                    10,
                )
            )
    return out


def flow(candles_30s: list[Candle]) -> list[FlowRow]:
    rows = []
    for c in candles_30s:
        near_low = c.close - c.low > c.high - c.close
        for s in range(30):
            late = s >= 20
            buy = c.buy_volume / 30 * (1.6 if late and near_low else 0.7 if near_low else 1.0)
            sell = c.sell_volume / 30 * (0.4 if late and near_low else 1.3 if near_low else 1.0)
            t = c.start + s * SECOND
            rows.append(
                FlowRow(
                    t,
                    buy,
                    sell,
                    buy - sell,
                    0.0,
                    4,
                    0.0,
                    0.0,
                    0.0,
                    None,
                    0,
                    0.0,
                    True,
                    c.low,
                    c.low + 0.5,
                    (c.low,),
                    (80_000.0 if s in (0, 1, 2) or s > 15 else 20_000.0,),
                    (c.high,),
                    (80_000.0,),
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    sell * 0.5 if near_low else 0.0,
                    buy * 0.5 if not near_low else 0.0,
                )
            )
    return rows
