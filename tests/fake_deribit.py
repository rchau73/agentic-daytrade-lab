"""A fake Deribit testnet for the order client (#100): JSON-RPC over a fake WebSocket.

No network. It answers the methods the client may call, keeps a position and open orders, and
lets a test play the exchange: trigger a stop-limit (under a NEW order id, as Deribit does),
fill it in parts, push any message, or drop the connection. Every request is recorded.
A crash test (#393) kills the bot the moment it sends a chosen request (`kill_on`): the exchange
applies it, its answer goes nowhere, and nothing the dead process sends after reaches it.
The credentials the tests use are made up.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import count
from typing import Any

INSTRUMENT = "BTC-PERPETUAL"
CLIENT_ID = "fake-client-id-7f3a"
SECRET = "fake-client-secret-9c1e"
TOKEN = "fake-access-token-5b2d"
REFRESH = "fake-refresh-token-0e4c"
NOW_MS = 1_797_000_000_000
INVALID_REDUCE = "other_reject invalid_reduce_only_order"
"""Deribit's refusal of a reduce-only order that would exceed the position (code 11030)."""
CLOSED = object()


@dataclass
class Request:
    method: str
    params: dict[str, Any]
    raw: str


class FakeConnection:
    def __init__(self, exchange: "FakeDeribit") -> None:
        self.exchange = exchange
        self.inbox: asyncio.Queue[Any] = asyncio.Queue()
        self.closed = False

    async def send(self, message: str) -> None:
        if self.closed:
            raise ConnectionError("closed")
        if self.exchange.killed:
            return  # the process is dead: nothing it would send reaches the exchange
        body = json.loads(message)
        self.exchange.requests.append(Request(body["method"], body["params"], message))
        reply = self.exchange.answer(body["method"], body["params"])
        kill_on = self.exchange.kill_on
        if kill_on is not None and kill_on(body["method"], body["params"]):
            self.exchange.kill_on = None
            self.exchange.killed = True  # applied on the exchange; the answer goes nowhere
            return
        if reply is None:
            return
        if isinstance(reply, Error):
            self.inbox.put_nowait(
                {
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "error": {"message": reply.message, "code": reply.code},
                }
            )
        else:
            self.inbox.put_nowait({"jsonrpc": "2.0", "id": body["id"], "result": reply})

    async def recv(self) -> str:
        message = await self.inbox.get()
        if message is CLOSED:
            self.closed = True
            raise ConnectionError("connection dropped")
        return json.dumps(message)

    async def close(self) -> None:
        self.closed = True


@dataclass
class Error:
    message: str
    code: int = 10000


@dataclass
class FakeDeribit:
    position: float = 0.0
    open: dict[str, dict[str, Any]] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    """The account's trades, for `private/get_user_trades_by_instrument`."""
    requests: list[Request] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    connections: list[FakeConnection] = field(default_factory=list)
    refuse: dict[str, Error] = field(default_factory=dict)
    """method -> the error Deribit answers it with."""
    now_ms: int = NOW_MS
    """The exchange's clock: the time its trades carry (a test moves it)."""
    balance_usd: float = 1_000.0
    """The account's margin balance in USD (`private/get_account_summary`, #109)."""
    index_price: float = 44_000.0
    market_price: float = 44_000.0
    """Where a market order fills."""
    last_price: float | None = None
    """`public/ticker`'s last price (#216). Set, a stop-limit whose trigger it has reached or
    passed is refused as Deribit does (`trigger_price_too_high`, code 10034, for a sell stop);
    None, the ticker has no last price and every trigger is taken."""
    ticker_last: float | None = None
    """When set, what `public/ticker` says instead of `last_price` (a stale read)."""
    reduce_only_check: bool = False
    """Deribit's reduce-only rule (#269), off by default: a reduce-only limit is refused
    (`INVALID_REDUCE`, code 11030) when it and the resting reduce-only limits of its side add up
    to more than the position; and when a fill shrinks the position, the resting ones beyond it
    are cancelled, oldest first, each pushed on the orders channel."""
    average_price: float | None = None
    """`private/get_position`'s `average_price` (#393): what a position found at start is
    managed from; None: not given."""
    reduce_held: float = 0.0
    """USD of reduce-only orders the exchange still counts beyond the resting ones (a cancel it
    has not processed yet): with `reduce_only_check`, it takes room from the position."""
    refuse_stops: int = 0
    """The next stop-market placements refused (`INVALID_REDUCE`)."""
    kill_on: Callable[[str, dict[str, Any]], bool] | None = None
    """#393: the bot dies the moment it sends a request this matches (method, params): the
    exchange applies it and the answer is lost, as a SIGKILL or a power cut right after a send."""
    killed: bool = False
    """Set by `kill_on`: until the test clears it, nothing more the bot sends arrives."""
    _ids: Any = field(default_factory=lambda: count(1000))

    async def connect(self, url: str) -> FakeConnection:
        self.urls.append(url)
        conn = FakeConnection(self)
        self.connections.append(conn)
        return conn

    # --- what the test sees ---

    def methods(self) -> list[str]:
        return [r.method for r in self.requests]

    def called(self, method: str) -> list[dict[str, Any]]:
        return [r.params for r in self.requests if r.method == method]

    def order_calls(self) -> list[str]:
        order = {
            "private/buy",
            "private/sell",
            "private/edit",
            "private/cancel",
            "private/cancel_all_by_instrument",
        }
        return [m for m in self.methods() if m in order]

    # --- the exchange ---

    def answer(self, method: str, params: dict[str, Any]) -> Any:
        if method in self.refuse:
            return self.refuse[method]
        if method == "public/auth":
            return {
                "access_token": TOKEN,
                "refresh_token": REFRESH,
                "expires_in": 900,
                "scope": "trade:read_write",
            }
        if method in ("public/set_heartbeat", "public/test"):
            return "ok"
        if method == "private/get_account_summary":
            return {
                "currency": params.get("currency", "BTC"),
                "margin_balance": self.balance_usd / self.index_price,
                "initial_margin": 0.0 if self.position == 0 else 0.001,
            }
        if method == "public/get_index_price":
            return {"index_price": self.index_price}
        if method == "public/ticker":
            seen = self.ticker_last if self.ticker_last is not None else self.last_price
            return {"instrument_name": INSTRUMENT, "last_price": seen, "mark_price": seen}
        if method == "private/subscribe":
            return params["channels"]
        if method == "private/get_position":
            direction = "zero" if self.position == 0 else "buy" if self.position > 0 else "sell"
            return {
                "instrument_name": INSTRUMENT,
                "size": self.position,
                "direction": direction,
                "average_price": self.average_price,
            }
        if method == "private/get_open_orders_by_instrument":
            stops = {"stop_limit", "stop_market"}
            if params.get("type") == "trigger_all":
                return [o for o in self.open.values() if o["order_type"] in stops]
            return [o for o in self.open.values() if o["order_type"] not in stops]
        if method == "private/get_user_trades_by_instrument":
            since = params.get("start_timestamp", 0)
            return {
                "trades": [t for t in self.history if t["timestamp"] >= since],
                "has_more": False,
            }
        if method in ("private/buy", "private/sell"):
            return self._place(method.removeprefix("private/"), params)
        if method == "private/edit":
            order = self.open[params["order_id"]]
            passed = self._passed(order["direction"], params.get("trigger_price"))
            if order["order_type"] == "stop_limit" and passed is not None:
                return passed
            order.update(
                {k: params[k] for k in ("amount", "price", "trigger_price") if k in params}
            )
            order["replaced"] = True
            trades = self._cross(order, self.market_price)
            return {"order": dict(order), "trades": trades}
        if method == "private/cancel":
            order = self.open.pop(params["order_id"], None)
            if order is None:
                return Error("order_not_found", 10004)
            order["order_state"] = "cancelled"
            return dict(order)
        if method == "private/cancel_all_by_instrument":
            n = len(self.open)
            self.open.clear()
            return n
        return Error(f"unknown method {method}", 11000)

    def _place(self, direction: str, params: dict[str, Any]) -> Any:
        kind = params.get("type", "limit")
        if kind == "stop_market" and self.refuse_stops > 0:
            self.refuse_stops -= 1
            return Error(INVALID_REDUCE, 11030)
        if kind == "limit" and params.get("reduce_only") and self._exceeds(direction, params):
            return Error(INVALID_REDUCE, 11030)
        passed = self._passed(direction, params.get("trigger_price"))
        if kind == "stop_limit" and passed is not None:
            return passed
        prefix = {"stop_limit": "SLT", "stop_market": "SSL"}.get(kind, "")
        order_id = (
            f"{prefix}{'B' if direction == 'buy' else 'S'}-{next(self._ids)}"
            if prefix
            else str(next(self._ids))
        )
        order = {
            "order_id": order_id,
            "instrument_name": params["instrument_name"],
            "direction": direction,
            "amount": params["amount"],
            "filled_amount": 0.0,
            "order_type": kind,
            "order_state": "untriggered" if prefix else "open",
            "price": params.get("price"),
            "trigger_price": params.get("trigger_price"),
            "trigger": params.get("trigger"),
            "reduce_only": params.get("reduce_only", False),
            "label": params.get("label", ""),
        }
        if kind == "market":
            trade = self.trade(
                order_id, order["label"], direction, params["amount"], self.market_price
            )
            order.update(order_state="filled", filled_amount=params["amount"])
            return {"order": order, "trades": [trade]}
        self.open[order_id] = order
        trades = self._cross(order, self.market_price)
        return {"order": dict(order), "trades": trades}

    def _reducing(self, direction: str) -> list[dict[str, Any]]:
        return [
            o
            for o in self.open.values()
            if o["order_type"] == "limit" and o.get("reduce_only") and o["direction"] == direction
        ]

    def _exceeds(self, direction: str, params: dict[str, Any]) -> bool:
        """Deribit's reduce-only check: this order and the side's resting ones exceed the
        position it reduces."""
        if not self.reduce_only_check:
            return False
        room = self.position if direction == "sell" else -self.position
        resting = sum(o["amount"] - o["filled_amount"] for o in self._reducing(direction))
        return resting + self.reduce_held + float(params["amount"]) > max(room, 0.0) + 1e-9

    def _cancel_excess(self) -> None:
        """The position shrank: the resting reduce-only limits beyond it are cancelled, oldest
        first (on 2026-12-24 Deribit cancelled slice 9's target when slice 10's stop filled)."""
        if not self.reduce_only_check:
            return
        for direction, room in (("sell", self.position), ("buy", -self.position)):
            orders = self._reducing(direction)
            while (
                orders
                and sum(o["amount"] - o["filled_amount"] for o in orders) > max(room, 0.0) + 1e-9
            ):
                order = orders.pop(0)
                self.open.pop(order["order_id"])
                order["order_state"] = "cancelled"
                self.push(f"user.orders.{INSTRUMENT}.raw", dict(order))

    def _passed(self, direction: str, trigger: float | None) -> Error | None:
        """Deribit's refusal of a stop entry whose trigger the last price has passed."""
        last = self.last_price
        if last is None or trigger is None:
            return None
        if direction == "sell" and trigger >= last:
            return Error("trigger_price_too_high", 10034)
        if direction == "buy" and trigger <= last:
            return Error("trigger_price_too_low")
        return None

    def _cross(self, order: dict[str, Any], price: float) -> list[dict[str, Any]]:
        """A reduce-only limit placed or moved past the market fills at once at the market
        (`post_only` false), as on Deribit: the level was already touched."""
        if order["order_type"] != "limit" or not order.get("reduce_only"):
            return []
        limit = order["price"]
        reached = price >= limit if order["direction"] == "sell" else price <= limit
        if not reached or order["order_id"] not in self.open:
            return []
        left = order["amount"] - order["filled_amount"]
        trade = self.trade(order["order_id"], order["label"], order["direction"], left, price)
        order.update(filled_amount=order["amount"], order_state="filled")
        self.open.pop(order["order_id"])
        return [trade]

    def touch(self, price: float, amount: float | None = None) -> list[dict[str, Any]]:
        """A trade prints at `price`: every resting reduce-only limit it reaches fills at its
        limit (`amount` of it, for a partial fill), pushed on the trades and orders channels."""
        self.market_price = price
        fills = []
        for order in list(self.open.values()):
            if order["order_type"] != "limit" or not order.get("reduce_only"):
                continue
            limit = order["price"]
            reached = price >= limit if order["direction"] == "sell" else price <= limit
            if reached:
                left = order["amount"] - order["filled_amount"]
                fills.append(self.fill(order["order_id"], min(left, amount or left), limit))
        return fills

    def trade(
        self, order_id: str, label: str, direction: str, amount: float, price: float
    ) -> dict[str, Any]:
        """A trade of the account: the position moves and the history keeps it."""
        n = next(self._ids)
        trade = {
            "trade_id": f"T-{n}",
            "trade_seq": n,
            "order_id": order_id,
            "label": label,
            "instrument_name": INSTRUMENT,
            "direction": direction,
            "amount": amount,
            "price": price,
            "timestamp": self.now_ms,
            "order_type": "limit",
            "state": "open",
            # Deribit's fee per trade, in the coin: taker 0.05 % of the USD amount at the price
            "fee": round(0.0005 * amount / price, 8),
            "fee_currency": "BTC",
            "liquidity": "T",
        }
        self.position += amount if direction == "buy" else -amount
        self.history.append(trade)
        return trade

    # --- the test plays the market ---

    def push(self, channel: str, data: Any) -> None:
        self.connections[-1].inbox.put_nowait(
            {
                "jsonrpc": "2.0",
                "method": "subscription",
                "params": {"channel": channel, "data": data},
            }
        )

    def trigger(self, stop_id: str) -> dict[str, Any]:
        """Deribit triggers a stop-limit: the stop goes to `triggered` and a NEW limit order,
        with a new id, the same label and `trigger_order_id`, takes its place. Pushed on the
        orders channel; returns the new order."""
        stop = self.open.pop(stop_id)
        stop["order_state"] = "triggered"
        new = dict(
            stop,
            order_id=str(next(self._ids)),
            order_type="limit",
            order_state="open",
            trigger_order_id=stop_id,
            triggered=True,
        )
        self.open[new["order_id"]] = new
        self.push(f"user.orders.{INSTRUMENT}.raw", stop)
        self.push(f"user.orders.{INSTRUMENT}.raw", dict(new))
        return new

    def fill(
        self,
        order_id: str,
        amount: float,
        price: float = 44_010.0,
        push_order: bool = True,
        push_trade: bool = True,
    ) -> dict[str, Any]:
        """Part of an open order fills: the trade (new order id, label) and the order update."""
        order = self.open[order_id]
        trade = self.trade(order_id, order["label"], order["direction"], amount, price)
        order["filled_amount"] += amount
        if order["filled_amount"] >= order["amount"]:
            order["order_state"] = "filled"
            self.open.pop(order_id)
        if push_trade:
            self.push(f"user.trades.{INSTRUMENT}.raw", [trade])
        if push_order:
            self.push(f"user.orders.{INSTRUMENT}.raw", dict(order))
        self._cancel_excess()
        return trade

    def drop(self) -> None:
        """The connection closes, as when the network blips."""
        self.connections[-1].inbox.put_nowait(CLOSED)

    def stops(self) -> list[dict[str, Any]]:
        return [o for o in self.open.values() if o["order_type"] == "stop_market"]
