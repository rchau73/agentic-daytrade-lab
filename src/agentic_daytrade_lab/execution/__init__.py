"""Execution (#100): the bot's own Deribit order client, testnet only, with exchange-side stops.

`state.py` is the pure state machine (orders, fills, protective stops, reconciliation);
`client.py` is the WebSocket JSON-RPC client that feeds it and sends what it asks for.
Kept out of `trading/` (the rules): the constitution decides whether an order is allowed; this
package only places it and keeps it protected. ADR 0007 records why it replaces NautilusTrader's
Deribit execution adapter while Nautilus stays for backtests.
"""

from agentic_daytrade_lab.execution.client import (
    DeribitOrderClient,
    NotTestnet,
    StartupRefused,
    TradingHalted,
    order_client,
)
from agentic_daytrade_lab.execution.state import EntryRequest, ExecutionState

__all__ = [
    "DeribitOrderClient",
    "EntryRequest",
    "ExecutionState",
    "NotTestnet",
    "StartupRefused",
    "TradingHalted",
    "order_client",
]
