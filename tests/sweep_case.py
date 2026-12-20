"""The owner's case of 2026-12-20 (#204): a sweep of the day's low reclaimed at 03:08:30 UTC.

The candles are BTC-PERPETUAL's as the monitor recorded them (`GET /api/candles`): the 30 s
candles of 2026-12-20 00:00-06:00 UTC (`fixtures/btc_perpetual_30s_2026-12-20.csv`) and the
5-minute candles from 2026-12-18 22:00 (`fixtures/btc_perpetual_5m_2026-12-19_20.csv`), with their
buy/sell aggression in USD. The walls rows of 02:55-03:10 are the monitor's (`GET /api/walls`,
`fixtures/walls_2026-12-20_0300.json`), and the day's sigma its `sigma` message's: open 47,049.5,
IV 49.94 %, sigma 1,229.86 USD. No per-second flow was kept for that day: the reclaim's aggression
is the candle's (buys 1.86M vs sells 1.49M USD).

The candle at 03:08:30: open 46,235.5, high 46,261.5, low 46,129.5, close 46,261.0. The candle
before it had made the day's low, 46,179.0 (-1.85 % from the open; the -2 % level, 46,108.5, was
never reached).
"""

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.walls import RankedWall, WallRow

FIXTURES = Path(__file__).parent / "fixtures"
THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
DAY = datetime(2026, 12, 20, tzinfo=UTC)
SWEEP_AT = datetime(2026, 12, 20, 3, 8, 30, tzinfo=UTC)
SWEEP_LOW = 46_129.5
DAY_LOW_BEFORE = 46_179.0
OPEN = 47_049.5
SD = 1_229.8640822646585


def _candles(name: str, interval: timedelta) -> list[Candle]:
    out = []
    with (FIXTURES / name).open() as rows:
        for raw in csv.DictReader(rows):
            out.append(
                Candle(
                    datetime.fromisoformat(raw["start"]),
                    interval,
                    float(raw["open"]),
                    float(raw["high"]),
                    float(raw["low"]),
                    float(raw["close"]),
                    float(raw["buy_volume"]),
                    float(raw["sell_volume"]),
                    100,
                )
            )
    return out


def thirty_second() -> list[Candle]:
    return _candles("btc_perpetual_30s_2026-12-20.csv", THIRTY_S)


def five_minute() -> list[Candle]:
    return _candles("btc_perpetual_5m_2026-12-19_20.csv", FIVE_MIN)


def sigma() -> SigmaRow:
    return SigmaRow(
        day=DAY.date(),
        time=DAY,
        asset="BTC",
        open=OPEN,
        strike=47_000.0,
        iv=0.4994,
        sd=SD,
        iv_at=DAY,
    )


def walls() -> list[WallRow]:
    out = []
    for raw in json.loads((FIXTURES / "walls_2026-12-20_0300.json").read_text()):

        def ranked(side: str, raw: dict = raw) -> list[RankedWall]:  # type: ignore[type-arg]
            return [
                RankedWall(w["rank"], w["wall"], w["low"], w["high"], w["gex"], w["oi"])
                for w in raw[side]
            ]

        calls, puts = ranked("call"), ranked("put")
        out.append(
            WallRow(
                time=datetime.fromisoformat(raw["computed_at"].replace("Z", "+00:00")),
                asset="BTC",
                spot=None,
                expiry=datetime.fromisoformat(raw["expiry"].replace("Z", "+00:00")),
                call_wall=calls[0].strike if calls else None,
                put_wall=puts[0].strike if puts else None,
                call_low=calls[0].low if calls else None,
                call_high=calls[0].high if calls else None,
                put_low=puts[0].low if puts else None,
                put_high=puts[0].high if puts else None,
                flip=raw["flip"],
                regime=raw["regime"],
                score=None,
                call_walls=calls,
                put_walls=puts,
            )
        )
    return out
