"""Backtest the spike strategy on recorded Deribit trades and walls.

    .venv/bin/python -m spikes.nautilus.backtest            # the recorded fixture, logs to stdout

The trades go in as trade ticks; Nautilus builds the 30-second bars from them (INTERNAL bars) and
its simulated venue fills the stop orders against the same ticks.
"""

import argparse
import csv
import gzip
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import BTC
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import TraderId
from nautilus_trader.model.objects import Money

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.walls import WallRow
from spikes.nautilus.model import (
    BAR_30S,
    BTC_PERPETUAL,
    DERIBIT,
    WALLS_CLIENT,
    btc_perpetual,
    custom,
    trade_ticks,
    wall_data,
)
from spikes.nautilus.strategy import WallStopConfig, WallStopStrategy

FIXTURES = Path(__file__).parent / "fixtures"


@dataclass
class Result:
    bars: list[Bar]
    strategy: WallStopStrategy
    orders: list[Any]
    positions: list[Any]


def run(
    trades: Sequence[Trade], walls: Sequence[WallRow], log_level: str = "ERROR", **config: Any
) -> Result:
    engine = BacktestEngine(
        config=BacktestEngineConfig(
            trader_id=TraderId("SPIKE-001"),
            logging=LoggingConfig(log_level=log_level, log_colors=False),
        )
    )
    engine.add_venue(
        venue=DERIBIT,
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        base_currency=None,
        starting_balances=[Money(1, BTC)],
        trade_execution=True,
    )
    engine.add_instrument(btc_perpetual())
    engine.add_data(trade_ticks(trades))
    engine.add_data([custom(wall_data(row)) for row in walls], client_id=WALLS_CLIENT)
    strategy = WallStopStrategy(
        WallStopConfig(instrument_id=BTC_PERPETUAL, bar_type=BAR_30S, **config)
    )
    engine.add_strategy(strategy)
    engine.run()
    result = Result(
        bars=list(strategy.bars),
        strategy=strategy,
        orders=list(engine.cache.orders()),
        positions=list(engine.cache.positions()),
    )
    engine.dispose()
    return result


def read_trades(path: Path) -> list[Trade]:
    with gzip.open(path, "rt", newline="") as f:
        return [
            Trade(
                time=datetime.fromisoformat(r["time"]),
                price=float(r["price"]),
                amount=float(r["amount"]),
                side=Side(r["side"]),
                trade_id=r["trade_id"],
                off_book=r["off_book"] == "1",
                seq=int(r["seq"]),
            )
            for r in csv.DictReader(f)
        ]


def read_walls(path: Path) -> list[WallRow]:
    def time(value: str | None) -> datetime | None:
        return None if value is None else datetime.fromisoformat(value)

    rows = []
    for raw in json.loads(path.read_text()):
        raw["time"] = datetime.fromisoformat(raw["time"])
        raw["expiry"] = time(raw["expiry"])
        rows.append(WallRow(**raw))
    return rows


def fixture() -> tuple[list[Trade], list[WallRow]]:
    """The recorded window: the one trades file and its walls file."""
    (trades_path,) = sorted(FIXTURES.glob("trades_*.csv.gz"))
    stamp = trades_path.name.removeprefix("trades_").removesuffix(".csv.gz")
    return read_trades(trades_path), read_walls(FIXTURES / f"walls_{stamp}.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)
    trades, walls = fixture()
    result = run(trades, walls, log_level=args.log_level)
    print(f"trades in: {len(trades)}, walls in: {len(walls)}, 30 s bars: {len(result.bars)}")
    for bar in result.bars[:3]:
        print(f"  bar {bar}  (type, O, H, L, C, volume USD, close time ns)")
    for note in result.strategy.notes:
        print(f"  note: {note}")
    for order in result.orders:
        print(f"  order: {order}")
    for position in result.positions:
        print(f"  position: {position}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
