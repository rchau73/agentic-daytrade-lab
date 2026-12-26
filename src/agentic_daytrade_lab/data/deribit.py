"""Deribit's public market data: trades (history and live) and the exchange's own candles.

Public endpoints only, no API key. The parsing functions are pure and tested with recorded
answers; the network calls are thin wrappers around them.
"""

import asyncio
import json
import logging
import math
import ssl
import time
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Callable,
    Iterator,
    Mapping,
    Sequence,
)
from datetime import UTC, datetime, timedelta
from typing import Any

import certifi
import httpx
import websockets

from agentic_daytrade_lab.data.candles import Candle, Side, Trade

log = logging.getLogger(__name__)

MAINNET = "https://www.deribit.com/api/v2"
# The main API keeps about 24 h of trades; the history host keeps them all.
HISTORY = "https://history.deribit.com/api/v2"
MAINNET_WS = "wss://www.deribit.com/ws/api/v2"
TESTNET_WS = "wss://test.deribit.com/ws/api/v2"  # the execution client (#100): testnet only
TLS = ssl.create_default_context(cafile=certifi.where())
"""The CA bundle httpx already uses (certifi), for the WebSockets too: python.org's macOS Python
has no system CA store until "Install Certificates" runs, and `wss://` then fails to verify
Deribit (seen 2026-12-18), while the REST calls through httpx work."""

PAGE = 1000  # Deribit's maximum `count` per trades request
USER_AGENT = "research-client/1.0"
"""A generic client name for the public REST calls: nothing about who runs them."""
TOO_MANY_REQUESTS = 10028  # Deribit's error code when a client passes its rate limit


def parse_trade(raw: Mapping[str, Any]) -> Trade:
    """One trade as Deribit sends it, from REST history or the `trades.*` channel."""
    return Trade(
        time=from_ms(raw["timestamp"]),
        price=float(raw["price"]),
        amount=float(raw["amount"]),
        side=Side(raw["direction"]),
        trade_id=str(raw["trade_id"]),
        off_book=bool(raw.get("block_trade_id") or raw.get("combo_id")),
        seq=int(raw.get("trade_seq", 0)),
    )


def parse_chart(result: Mapping[str, Any], interval: timedelta) -> list[Candle]:
    """`public/get_tradingview_chart_data`: the exchange's candles, for the cross-check.

    The exchange gives total volume only, so it is reported as buy volume; compare OHLC.
    """
    columns = zip(
        result["ticks"],
        result["open"],
        result["high"],
        result["low"],
        result["close"],
        result["volume"],
        strict=True,
    )
    return [
        Candle(from_ms(t), interval, o, h, low, c, float(v), 0.0, 0)
        for t, o, h, low, c, v in columns
    ]


class DeribitPublic:
    """REST calls for history. One client, reused; Deribit allows ~20 public requests/s.

    `min_interval` spaces the requests (a long download stays well under the limit); a "too many
    requests" answer (HTTP 429 or error 10028) is waited out and asked again, `retries` times
    with a doubling wait, before it is raised.
    """

    def __init__(
        self,
        base_url: str = MAINNET,
        client: httpx.Client | None = None,
        history_url: str = HISTORY,
        min_interval: float = 0.0,
        retries: int = 5,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._base = base_url
        self._history = history_url
        self._http = client or httpx.Client(timeout=15, headers={"User-Agent": USER_AGENT})
        self._min_interval = min_interval
        self._retries = retries
        self._sleep = sleep
        self._clock = clock
        self._last = -math.inf

    def trades(self, instrument: str, start: datetime, end: datetime) -> Iterator[Trade]:
        """Every trade in [start, end), oldest first, paged by time."""
        since = to_ms(start)
        boundary: set[str] = set()  # ids already yielded at the millisecond `since`
        while True:
            result = self._get(
                "public/get_last_trades_by_instrument_and_time",
                base=self._history,
                instrument_name=instrument,
                start_timestamp=since,
                end_timestamp=to_ms(end) - 1,
                count=PAGE,
                sorting="asc",
            )
            page = result["trades"]
            new = [raw for raw in page if str(raw["trade_id"]) not in boundary]
            yield from (parse_trade(raw) for raw in new)
            if not result.get("has_more") or not page:
                return
            # The next page starts at the last trade's millisecond, so trades sharing it are not
            # lost; those already yielded there are skipped by id. (Within one millisecond Deribit
            # does not return trades in sequence order, so the sequence cannot be used for this.)
            last = page[-1]["timestamp"]
            at_last = {str(r["trade_id"]) for r in page if r["timestamp"] == last}
            if last != since:
                since, boundary = last, at_last
            elif new:
                boundary |= at_last
            else:  # a full page inside one millisecond and nothing new: step past it
                log.warning(
                    "%s: more than %d trades at %d ms; skipping the rest", instrument, PAGE, since
                )
                since, boundary = since + 1, set()

    def chart(self, instrument: str, start: datetime, end: datetime, minutes: int) -> list[Candle]:
        result = self._get(
            "public/get_tradingview_chart_data",
            instrument_name=instrument,
            start_timestamp=to_ms(start),
            end_timestamp=to_ms(end),
            resolution=str(minutes),
        )
        return parse_chart(result, timedelta(minutes=minutes))

    def _get(self, method: str, base: str | None = None, **params: Any) -> Any:
        url = f"{base or self._base}/{method}"
        for attempt in range(self._retries + 1):
            wait = self._last + self._min_interval - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._last = self._clock()
            response = self._http.get(url, params=params)
            if _too_many(response) and attempt < self._retries:
                after = response.headers.get("Retry-After", "")
                pause = float(after) if after.replace(".", "", 1).isdigit() else 2.0**attempt
                log.warning("%s: too many requests; waiting %.0f s", method, pause)
                self._sleep(pause)
                continue
            response.raise_for_status()
            body = response.json()
            if "error" in body:
                raise RuntimeError(f"{method}: {body['error']}")
            return body["result"]
        raise AssertionError("unreachable")  # pragma: no cover


def _too_many(response: httpx.Response) -> bool:
    if response.status_code == 429:
        return True
    try:
        error = response.json().get("error") or {}
    except ValueError:
        return False
    return isinstance(error, dict) and error.get("code") == TOO_MANY_REQUESTS


def trades_channel(instrument: str) -> str:
    """Every trade, batched by the exchange every 100 ms.

    Not `trades.{instrument}.raw`: Deribit refuses raw channels to a connection without a key
    (error 13778 "raw_subscriptions_not_available_for_unauthorized", checked 2026-12-18). The
    100 ms channel carries the same trades, only grouped, so nothing is lost.
    """
    return f"trades.{instrument}.100ms"


def book_channel(instrument: str) -> str:
    """The order book: a snapshot, then the changes every 100 ms (raw is refused here too)."""
    return f"book.{instrument}.100ms"


class SubscriptionRefused(RuntimeError):
    """The exchange refused a channel: retrying cannot fix it, so the recorder stops loudly."""


StreamState = Callable[[bool], None]
"""Told True when the subscription is up, False when the connection is lost (the monitor)."""


async def live_messages(
    channels: Sequence[str], url: str = MAINNET_WS, on_state: StreamState | None = None
) -> AsyncGenerator[tuple[str, Any], None]:
    """(channel, data) for each message on `channels`, over one connection; reconnects with
    backoff. Each reconnect subscribes again, so a book channel starts with a new snapshot."""
    wait = 1.0
    wanted = set(channels)
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, ssl=TLS) as ws:
                await ws.send(json.dumps(_subscribe(list(channels))))
                wait = 1.0
                if on_state:
                    on_state(True)
                async for message in ws:
                    body = json.loads(message)
                    if "error" in body:
                        raise SubscriptionRefused(f"{list(channels)}: {body['error']}")
                    params = body.get("params") or {}
                    if body.get("method") == "subscription" and params.get("channel") in wanted:
                        yield params["channel"], params["data"]
        except (OSError, websockets.WebSocketException) as error:
            log.warning("stream lost (%s); reconnecting in %.0f s", error, wait)
            if on_state:
                on_state(False)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60.0)


async def live_trades(
    instrument: str, url: str = MAINNET_WS, on_state: StreamState | None = None
) -> AsyncIterator[Trade]:
    """Trades as they happen; reconnects with backoff."""
    async for _, data in live_messages([trades_channel(instrument)], url, on_state):
        for raw in data if isinstance(data, list) else [data]:
            yield parse_trade(raw)


def channel_data(message: str | bytes, channel: str) -> list[Mapping[str, Any]]:
    """The trades in one WebSocket message for `channel`; anything else gives none."""
    body = json.loads(message)
    params = body.get("params") or {}
    if body.get("method") != "subscription" or params.get("channel") != channel:
        return []
    data = params["data"]
    return list(data) if isinstance(data, list) else [data]


def _subscribe(channels: list[str]) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "public/subscribe",
        "params": {"channels": channels},
    }


def to_ms(time: datetime) -> int:
    return int(time.timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)
