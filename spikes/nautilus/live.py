"""Run the spike strategy live: Deribit's trade feed, the walls client, and an order route.

    # No key: Deribit public trades, 30 s bars built live, walls each minute, orders simulated
    # by Nautilus's sandbox against the live trades.
    .venv/bin/python -m spikes.nautilus.live --minutes 5
    .venv/bin/python -m spikes.nautilus.live --minutes 5 --data testnet   # testnet's trades

    # Point 3 on Deribit testnet: real stop orders on test.deribit.com. Needs the owner's
    # testnet keys, read from the environment only (never a flag, never logged).
    DERIBIT_TESTNET_CLIENT_ID=... DERIBIT_TESTNET_CLIENT_SECRET=... \
        .venv/bin/python -m spikes.nautilus.live --orders testnet --minutes 10

The strategy object is `WallStopStrategy`, the very class the backtest runs (point 4): only the
node's clients differ.
"""

import argparse
import os

from nautilus_trader.adapters.deribit import (
    DeribitDataClientConfig,
    DeribitExecClientConfig,
    DeribitLiveDataClientFactory,
    DeribitLiveExecClientFactory,
    DeribitProductType,
)
from nautilus_trader.adapters.sandbox.config import SandboxExecutionClientConfig
from nautilus_trader.adapters.sandbox.factory import SandboxLiveExecClientFactory
from nautilus_trader.config import (
    InstrumentProviderConfig,
    LiveExecEngineConfig,
    LoggingConfig,
    TradingNodeConfig,
)
from nautilus_trader.core.nautilus_pyo3 import DeribitEnvironment
from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.identifiers import TraderId

from spikes.nautilus.model import BAR_30S, BTC_PERPETUAL, WALLS_CLIENT
from spikes.nautilus.strategy import WallStopConfig, WallStopStrategy
from spikes.nautilus.walls_client import WallsClientConfig, WallsClientFactory

KEY_ID = "DERIBIT_TESTNET_CLIENT_ID"
KEY_SECRET = "DERIBIT_TESTNET_CLIENT_SECRET"


def node_config(orders: str, data: str = "mainnet") -> TradingNodeConfig:
    """`orders`: "sandbox" (simulated fills, no key) or "testnet" (real orders on testnet).

    `data`: which Deribit the trades come from. Testnet orders always use testnet data, because
    a stop must trigger on the prices of the book it rests in. The walls always come from mainnet:
    testnet's option open interest is not a market.
    """
    testnet = orders == "testnet"
    on_testnet = testnet or data == "testnet"
    environment = DeribitEnvironment.TESTNET if on_testnet else DeribitEnvironment.MAINNET
    instruments = InstrumentProviderConfig(load_ids=frozenset({str(BTC_PERPETUAL)}))
    exec_client: DeribitExecClientConfig | SandboxExecutionClientConfig
    if testnet:
        exec_client = DeribitExecClientConfig(
            api_key=_env(KEY_ID),
            api_secret=_env(KEY_SECRET),
            environment=environment,
            product_types=(DeribitProductType.FUTURE,),
            instrument_provider=instruments,
        )
    else:
        exec_client = SandboxExecutionClientConfig(
            venue="DERIBIT",
            starting_balances=["1 BTC"],
            account_type="MARGIN",
            oms_type="NETTING",
        )
    return TradingNodeConfig(
        trader_id=TraderId("SPIKE-001"),
        logging=LoggingConfig(log_level="INFO", log_colors=False),
        exec_engine=LiveExecEngineConfig(reconciliation=testnet),
        data_clients={
            "DERIBIT": DeribitDataClientConfig(
                environment=environment,
                product_types=(DeribitProductType.FUTURE,),
                instrument_provider=instruments,
            ),
            str(WALLS_CLIENT): WallsClientConfig(),
        },
        exec_clients={"DERIBIT": exec_client},
    )


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set: point 3 on testnet needs the owner's testnet keys")
    return value


def run(orders: str, minutes: float, data: str = "mainnet") -> None:
    node = TradingNode(config=node_config(orders, data))
    node.add_data_client_factory("DERIBIT", DeribitLiveDataClientFactory)
    node.add_data_client_factory(str(WALLS_CLIENT), WallsClientFactory)
    if orders == "testnet":
        node.add_exec_client_factory("DERIBIT", DeribitLiveExecClientFactory)
    else:
        node.add_exec_client_factory("DERIBIT", SandboxLiveExecClientFactory)
    # testnet: the smallest size (10 USD); the sandbox: the backtest's default
    quantity = 10 if orders == "testnet" else 100
    node.trader.add_strategy(
        WallStopStrategy(
            WallStopConfig(instrument_id=BTC_PERPETUAL, bar_type=BAR_30S, quantity=quantity)
        )
    )
    node.build()
    loop = node.get_event_loop()
    assert loop is not None
    loop.call_later(minutes * 60, node.stop)  # a spike run is timed; Ctrl-C also stops it
    try:
        node.run()
    finally:
        node.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", choices=["sandbox", "testnet"], default="sandbox")
    parser.add_argument("--data", choices=["mainnet", "testnet"], default="mainnet")
    parser.add_argument("--minutes", type=float, default=5)
    args = parser.parse_args(argv)
    run(args.orders, args.minutes, args.data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
