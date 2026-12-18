"""The monitor's server (ADR 0008): `GET /api/candles`, `WS /ws/market`, and the page at `/`.

One Deribit subscription feeds one `Market`; a publisher sends what changed to every open page
4 times a second, and the data's age once a second. No authentication yet: it listens on
127.0.0.1 unless told otherwise. Needs the `monitor` extra (FastAPI, uvicorn).
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from agentic_daytrade_lab.data.candles import Trade
from agentic_daytrade_lab.data.deribit import StreamState as OnStreamState
from agentic_daytrade_lab.data.deribit import SubscriptionRefused
from agentic_daytrade_lab.monitor.market import TIMEFRAMES, Market
from agentic_daytrade_lab.monitor.schema import (
    CandleHistory,
    FreshnessData,
    FreshnessMessage,
    Health,
    Timeframe,
)

log = logging.getLogger(__name__)

Feed = Callable[[OnStreamState], AsyncIterator[Trade]]
"""The live trades of the bot's instrument; it reports the connection's state as it changes."""
Ages = Callable[[datetime], tuple[float | None, float | None]]
"""The age in seconds of the walls and the flow at a time (None: never recorded)."""
Clock = Callable[[], datetime]

DEFAULT_WINDOW: dict[Timeframe, timedelta] = {
    # Each chart opens on less (handoff: 1 h, 6 h, 1 day, 5 days); the rest is there to pan to.
    "30s": timedelta(hours=6),
    "5m": timedelta(days=2),
    "15m": timedelta(days=5),
    "1h": timedelta(days=5),
}
CLOSED = None  # put in a page's queue when the server drops it


def no_ages(now: datetime) -> tuple[float | None, float | None]:
    return None, None


@dataclass
class Settings:
    publish_every: float = 0.25  # forming candles at most 4 times a second (ADR 0008)
    freshness_every: float = 1.0
    queue_size: int = 2000  # a page this far behind is dropped; it reconnects and reloads


class MarketService:
    """The market, its feed, and the pages listening to it."""

    def __init__(
        self,
        market: Market,
        feed: Feed,
        ages: Ages = no_ages,
        clock: Clock = lambda: datetime.now(UTC),
        settings: Settings | None = None,
    ) -> None:
        self.market = market
        self._feed = feed
        self._ages = ages
        self.clock = clock
        self.settings = settings or Settings()
        self._pages: set[asyncio.Queue[str | None]] = set()

    def subscribe(self) -> asyncio.Queue[str | None]:
        queue: asyncio.Queue[str | None] = asyncio.Queue(self.settings.queue_size)
        self._pages.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str | None]) -> None:
        self._pages.discard(queue)

    def freshness(self) -> FreshnessMessage:
        now = self.clock()
        last = self.market.last_closed_end()
        walls, flow = self._ages(now)
        stream = self.market.stream
        return FreshnessMessage(
            asset=self.market.asset,
            ts=now,
            data=FreshnessData(
                candles_30s=None if last is None else (now - last).total_seconds(),
                walls=walls,
                flow=flow,
                stream=stream.state,
                since=stream.since,
            ),
        )

    async def run_feed(self) -> None:
        def on_state(live: bool) -> None:
            self.market.set_stream(live, self.clock())

        try:
            async for trade in self._feed(on_state):
                self.market.add(trade)
        except SubscriptionRefused:
            log.exception("Deribit refused the subscription; the stream is closed")
        self.market.close_stream(self.clock())

    async def run_publisher(self) -> None:
        last_freshness = 0.0
        loop = asyncio.get_running_loop()
        while True:
            messages = [m.model_dump_json() for m in self.market.drain(self.clock())]
            if loop.time() - last_freshness >= self.settings.freshness_every:
                last_freshness = loop.time()
                messages.append(self.freshness().model_dump_json())
            for text in messages:
                self._send(text)
            await asyncio.sleep(self.settings.publish_every)

    def _send(self, text: str) -> None:
        for queue in list(self._pages):
            try:
                queue.put_nowait(text)
            except asyncio.QueueFull:
                log.warning("a page fell %d messages behind; dropping it", queue.qsize())
                self._pages.discard(queue)
                queue.get_nowait()
                queue.put_nowait(CLOSED)


def create_app(service: MarketService, static_dir: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        tasks = [
            asyncio.create_task(service.run_feed()),
            asyncio.create_task(service.run_publisher()),
        ]
        yield
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Agentic Day-Trade Lab: monitor", version="1", lifespan=lifespan)

    @app.get("/api/health")
    async def health() -> Health:
        return Health(asset=service.market.asset, stream=service.market.stream.state)

    @app.get("/api/candles")
    async def candles(
        tf: Timeframe,
        start: Annotated[datetime | None, Query(alias="from")] = None,
        end: Annotated[datetime | None, Query(alias="to")] = None,
    ) -> CandleHistory:
        """The candles starting in [from, to) and their indicators; the forming one last.

        Without `from`, the timeframe's default window up to now."""
        now = service.clock()
        until = _utc(end) if end else now + TIMEFRAMES[tf]
        since = _utc(start) if start else now - DEFAULT_WINDOW[tf]
        candles, indicators = service.market.history(tf, since, until)
        return CandleHistory(
            asset=service.market.asset, tf=tf, candles=candles, indicators=indicators
        )

    @app.websocket("/ws/market")
    async def market(ws: WebSocket) -> None:
        await ws.accept()
        queue = service.subscribe()
        try:
            await ws.send_text(service.freshness().model_dump_json())
            while (text := await queue.get()) is not CLOSED:
                await ws.send_text(text)
            await ws.close(code=1013)  # try again later: the page reconnects and reloads
        except WebSocketDisconnect:
            pass
        finally:
            service.unsubscribe(queue)

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="page")
    else:

        @app.get("/", response_class=PlainTextResponse)
        async def no_page() -> str:
            return (
                "The page is not built: run `npm ci && npm run build` in frontend/, "
                "or use `npm run dev` there. The API is at /api/candles and /ws/market.\n"
            )

    return app


def _utc(time: datetime) -> datetime:
    return time.replace(tzinfo=UTC) if time.tzinfo is None else time.astimezone(UTC)
