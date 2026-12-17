"""Deribit's public market data: trades (history and live) and the exchange's own candles.

Public endpoints only, no API key. The parsing functions are pure and tested with recorded
answers; the network calls are thin wrappers around them.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import websockets

from agentic_daytrade_lab.data.candles import Candle, Side, Trade

log = logging.getLogger(__name__)

MAINNET = "https://www.deribit.com/api/v2"
# The main API keeps about 24 h of trades; the history host keeps them all.
HISTORY = "https://history.deribit.com/api/v2"
MAINNET_WS = "wss://www.deribit.com/ws/api/v2"
PAGE = 1000  # Deribit's maximum `count` per trades request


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
    """REST calls for history. One client, reused; Deribit allows ~20 public requests/s."""

    def __init__(
        self,
        base_url: str = MAINNET,
        client: httpx.Client | None = None,
        history_url: str = HISTORY,
    ) -> None:
        self._base = base_url
        self._history = history_url
        self._http = client or httpx.Client(timeout=15)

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
        response = self._http.get(f"{base or self._base}/{method}", params=params)
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise RuntimeError(f"{method}: {body['error']}")
        return body["result"]


async def live_trades(instrument: str, url: str = MAINNET_WS) -> AsyncIterator[Trade]:
    """Trades as they happen, from `trades.{instrument}.raw`; reconnects with backoff."""
    channel = f"trades.{instrument}.raw"
    wait = 1.0
    while True:
        try:
            async with websockets.connect(url, ping_interval=20) as ws:
                await ws.send(json.dumps(_subscribe(channel)))
                wait = 1.0
                async for message in ws:
                    for raw in channel_data(message, channel):
                        yield parse_trade(raw)
        except (OSError, websockets.WebSocketException) as error:
            log.warning("trades stream lost (%s); reconnecting in %.0f s", error, wait)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 60.0)


def channel_data(message: str | bytes, channel: str) -> list[Mapping[str, Any]]:
    """The trades in one WebSocket message for `channel`; anything else gives none."""
    body = json.loads(message)
    params = body.get("params") or {}
    if body.get("method") != "subscription" or params.get("channel") != channel:
        return []
    data = params["data"]
    return list(data) if isinstance(data, list) else [data]


def _subscribe(channel: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "public/subscribe",
        "params": {"channels": [channel]},
    }


def to_ms(time: datetime) -> int:
    return int(time.timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)
