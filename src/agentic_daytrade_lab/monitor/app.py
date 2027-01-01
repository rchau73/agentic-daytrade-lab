"""The monitor's server (ADR 0008): `GET /api/candles`, `GET /api/walls`, `GET /api/journal`
(#154), `GET /api/performance` (#155), `/api/settings/ranges` (#166, `range_settings.py`),
`GET /api/trade-review` (#321: one past trade's marks and targets, `trade_review.py`),
`GET /api/replay/book-tape` (#330: the recorded DOM and tape of a past span, `replay.py`),
`GET /api/level-memory` (#348: the flow events kept at their price, `level_memory.py`),
`GET /api/entry-gate` (#347: the entries' flow gate, read only from `trading/entries.py`),
`GET /api/analyst/reports` and `/api/analyst/reports/{id}` (#180, the analyst's reports, read
only), `GET /api/research/markets` (#217: BTC and the traditional markets, read only from the
research store), `/api/cases` (#203: the owner's "I'd take this" cases, `cases.py`),
`/api/settings/trading-mode` (#227: the test-mode switch, `mode_settings.py`),
`GET /api/xmarkets` (#328: the cross-asset bars, read only, `xmarkets.py`), `GET /api/macro`
(#350: the macro panes' 5-minute bars, read only, `macro.py`), `GET /api/shadow`
(#178: the defended-level signals and shadow trades, `shadow.py`), `/api/manual/...` and
`POST /api/bot/auto` (#269: manual trading, relayed to the bot, `manual.py`), `/api/flow-labels`
(#326: the owner's flow labels of a trade's playback, `flow_labels.py`, behind the same guard),
`WS /ws/market`, `WS /ws/flow`, `WS /ws/account`, and the page at `/` (its client-side
routes `/detail`, `/performance`, `/research` and `/settings` get the same `index.html`).

One Deribit subscription feeds one `Market`; a publisher sends what changed to every open page
4 times a second, the data's age once a second, and the walls and the day's sigma when the
recorder writes new ones (`Levels`, read from the stores twice a second). Another (trades and
the book, #29) feeds one `Flow`, published every 100 ms on `/ws/flow`, or every 50 ms when it
reads Deribit's raw channels (#102, `flow_feed.py`); the shadow detector's marks go out on it
about once a second (#197, a `shadow` message, `shadow_live.py`). The top bar's account and
gamma regime (#30) go out every 5 s on `/ws/account`. The bot's trade events and its open trade
(#109) are read from its journal (`TradeJournal`) every publish and sent on `/ws/market`, and so
is the manual desk's state (#269, `manual_state`) when the bot rewrites it, with the bot's own
resting orders (`bot_orders`, from the same file read, sent only when they change).
No authentication yet: it listens on
127.0.0.1 unless told otherwise. Needs the `monitor` extra (FastAPI, uvicorn).
"""

import asyncio
import contextlib
import logging
import shutil
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from agentic_daytrade_lab.analyst.report import ReportStore
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Trade
from agentic_daytrade_lab.data.deribit import StreamState as OnStreamState
from agentic_daytrade_lab.data.deribit import SubscriptionRefused
from agentic_daytrade_lab.data.disk import GB, disk_state
from agentic_daytrade_lab.data.flow import parse_message
from agentic_daytrade_lab.monitor.account import AccountService
from agentic_daytrade_lab.monitor.cases import CasesPage, cases_routes
from agentic_daytrade_lab.monitor.flow import Flow
from agentic_daytrade_lab.monitor.flow_labels import FlowLabelStore, flow_labels_routes
from agentic_daytrade_lab.monitor.flow_state import FlowStateLive
from agentic_daytrade_lab.monitor.journal_day import JournalReader
from agentic_daytrade_lab.monitor.level_memory import LevelMemory, LevelMemoryReader, empty_memory
from agentic_daytrade_lab.monitor.levels import Levels
from agentic_daytrade_lab.monitor.macro import DEFAULT_WINDOW as MACRO_WINDOW
from agentic_daytrade_lab.monitor.macro import MAX_WINDOW as MACRO_MAX
from agentic_daytrade_lab.monitor.macro import RHO_WINDOW, MacroService
from agentic_daytrade_lab.monitor.manual import ManualPage, manual_routes
from agentic_daytrade_lab.monitor.market import TIMEFRAMES, Market
from agentic_daytrade_lab.monitor.mode_settings import trading_mode_routes
from agentic_daytrade_lab.monitor.performance import Performance
from agentic_daytrade_lab.monitor.range_settings import RangeSettingsPage, range_settings_routes
from agentic_daytrade_lab.monitor.replay import BookTapeReader, check_span, empty_replay
from agentic_daytrade_lab.monitor.schema import (
    BOT_LINK_LIMIT_S,
    AnalystReport,
    AnalystReportList,
    BookMessage,
    BookTapeReplay,
    BotLinkData,
    CandleGapData,
    CandleHistory,
    DiskData,
    EntryGateData,
    FlowFeed,
    FlowStateNow,
    FreshnessData,
    FreshnessMessage,
    Health,
    JournalDay,
    LevelMemoryData,
    MacroData,
    MarketData,
    PerformanceData,
    PerformancePeriod,
    PerformanceUnit,
    ShadowDay,
    ShadowLiveMessage,
    Timeframe,
    TradeReview,
    VolumeProfileData,
    WallsHistory,
    XmarketInterval,
    XmarketsData,
)
from agentic_daytrade_lab.monitor.shadow import ShadowReader, settings_fields
from agentic_daytrade_lab.monitor.shadow_live import POLL as SHADOW_POLL
from agentic_daytrade_lab.monitor.shadow_live import ShadowLive
from agentic_daytrade_lab.monitor.trade_review import TradeReviewReader, valid_trade_id
from agentic_daytrade_lab.monitor.trades import TradeJournal
from agentic_daytrade_lab.monitor.volume_profile import VolumeProfileReader
from agentic_daytrade_lab.monitor.volume_profile import empty as no_profile
from agentic_daytrade_lab.monitor.xmarkets import DEFAULT_WINDOW as XMARKETS_WINDOW
from agentic_daytrade_lab.monitor.xmarkets import MAX_WINDOW as XMARKETS_MAX
from agentic_daytrade_lab.monitor.xmarkets import XmarketsReader
from agentic_daytrade_lab.monitor.xmarkets import known as known_symbol
from agentic_daytrade_lab.research.cross_asset import CrossAssetStore, read_markets
from agentic_daytrade_lab.trading.entries import DEFAULT_SETTINGS as ENTRY_SETTINGS

log = logging.getLogger(__name__)

Feed = Callable[[OnStreamState], AsyncIterator[Trade]]
"""The live trades of the bot's instrument; it reports the connection's state as it changes."""
Ages = Callable[[datetime], tuple[float | None, float | None]]
"""The age in seconds of the walls and the flow at a time (None: never recorded)."""
Clock = Callable[[], datetime]
Feeds = Callable[[], AsyncGenerator[tuple[str, Any], None]]
"""(channel, data) from Deribit's trades and book channels of the bot's instrument; called
again to subscribe again (a book sequence gap needs a new snapshot)."""
FeedKind = Callable[[], FlowFeed | None]
"""Which channels feed the flow now ("raw" or "100ms"); None: no flow stream."""
DiskReader = Callable[[], DiskData | None]
"""The data volume's free space now (#240); None: it cannot be read."""
GapReader = Callable[[datetime], CandleGapData | None]
BotLinkReader = Callable[[datetime], BotLinkData | None]
"""The newest hole in the 30 s candles at a time (#294); None: no hole, or it cannot be read."""
RAW_PUBLISH_EVERY = 0.05
"""On the raw channels the flow goes out as it comes, at most every 50 ms (#102)."""
MEMORY_FLUSH_EVERY = 5.0
"""The level memory's changes go to its day files about this often (s), from the shadow loop."""

DEFAULT_WINDOW: dict[Timeframe, timedelta] = {
    # What each chart loads (the owner, 2026-12-19): 30 s 2 days, 5 min 3 days, 15 min and
    # 1 h 7 days. Each opens zoomed on less (handoff); the rest is there to pan to.
    "30s": timedelta(days=2),
    "5m": timedelta(days=3),
    "15m": timedelta(days=7),
    "1h": timedelta(days=7),
}
WALLS_WINDOW = timedelta(days=1)
"""`GET /api/walls` without `from`: the last day (the 15 min chart opens on it)."""
CLOSED = None  # put in a page's queue when the server drops it
PAGE_ROUTES = ("/detail", "/performance", "/research", "/settings", "/help", "/help/{chapter}")
"""The page's client-side routes (#154, #166, #180; #372 Help and its chapters): the server answers
them with `index.html`."""


def no_ages(now: datetime) -> tuple[float | None, float | None]:
    return None, None


def no_flow() -> FlowFeed | None:
    return None


def no_disk() -> DiskData | None:
    return None


def no_gap(now: datetime) -> CandleGapData | None:
    return None


def no_bot_link(now: datetime) -> BotLinkData | None:
    return None


def bot_link_reader(root: Path, asset: str) -> BotLinkReader:
    """The bot's link to the exchange (#393) from its connected stamp (`health.bot_connected_at`,
    under the journal root): read again only when the file changed; a stamp that cannot be read
    is logged and gives no answer."""
    cache: dict[str, Any] = {"key": None, "at": None}
    path = health.bot_health_path(root, asset)

    def read(now: datetime) -> BotLinkData | None:
        try:
            stat = path.stat()
            key = (stat.st_mtime_ns, stat.st_size)
            if key != cache["key"]:
                cache["at"], cache["key"] = health.bot_connected_at(root, asset), key
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError):
            log.exception("bot link: cannot read %s", path)
            return None
        at: datetime | None = cache["at"]
        if at is None:
            return None
        age = max(0.0, (now - at).total_seconds())
        return BotLinkData(connected_at=at, age_s=age, connected=age <= BOT_LINK_LIMIT_S)

    return read


def gap_reader(root: Path, instrument: str) -> GapReader:
    """The newest hole in the recorder's 30 s candles of the last 24 h (#294). The day files are
    read again only when one changed (the recorder rewrites today's every 30 s): a few thousand
    timestamps, not every second. A file that cannot be read is logged and gives no answer."""
    cache: dict[str, Any] = {"key": None, "holes": []}

    def read(now: datetime) -> CandleGapData | None:
        paths = health.candle_file_paths(root, instrument, now)
        try:
            key = tuple((p, p.stat().st_mtime_ns, p.stat().st_size) for p in paths if p.exists())
            if key != cache["key"]:
                cache["holes"], cache["key"] = health.candle_holes(paths), key
        except (OSError, ValueError):
            log.exception("candle gap: cannot read %s", paths)
            return None
        hole = health.newest_candle_hole(cache["holes"], now)
        if hole is None:
            return None
        start, end = hole
        return CandleGapData(start=start, end=end, seconds=(end - start).total_seconds())

    return read


def disk_reader(root: Path) -> DiskReader:
    """The free space of the filesystem holding `root` (#240): in the container, the data volume
    the monitor mounts read only, the same one the recorders fill. `statvfs`: cheap every second."""

    def read() -> DiskData | None:
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            return None
        return DiskData(
            free_gb=round(usage.free / GB, 1),
            total_gb=round(usage.total / GB, 1),
            state=disk_state(usage.free),
        )

    return read


@dataclass
class Settings:
    publish_every: float = 0.25  # forming candles at most 4 times a second (ADR 0008)
    freshness_every: float = 1.0
    levels_every: float = 0.5  # new walls reach the page within a second of being written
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
        levels: Levels | None = None,
        flow_feed: FeedKind = no_flow,
        trades: TradeJournal | None = None,
        disk: DiskReader = no_disk,
        manual: ManualPage | None = None,
        gap: GapReader = no_gap,
        bot_link: BotLinkReader = no_bot_link,
    ) -> None:
        self.market = market
        self._gap = gap
        self._bot_link = bot_link
        self.manual = manual
        """The manual desk (#269): its routes, and its state pushed on `/ws/market`."""
        self._disk = disk
        self.trades = trades
        self._flow_feed = flow_feed
        self._feed = feed
        self._ages = ages
        self.levels = levels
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
                flow_feed=self._flow_feed(),
                disk=self._disk(),
                candle_gap=self._gap(now),
                bot_link=self._bot_link(now),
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

    def on_connect(self) -> list[str]:
        """What a page gets first: the data's age, the current walls and sigma, then the bot's
        trade events of yesterday and today and its open trade."""
        out = [self.freshness().model_dump_json()]
        if self.levels is not None:
            out.extend(m.model_dump_json() for m in self.levels.snapshot(self.clock()))
        if self.trades is not None:
            out.extend(m.model_dump_json() for m in self.trades.snapshot(self.clock()))
        if self.manual is not None:
            out.extend(m.model_dump_json() for m in self.manual.messages(self.clock(), force=True))
        return out

    async def run_publisher(self) -> None:
        last_freshness = last_levels = 0.0
        loop = asyncio.get_running_loop()
        while True:
            messages = [m.model_dump_json() for m in self.market.drain(self.clock())]
            if loop.time() - last_freshness >= self.settings.freshness_every:
                last_freshness = loop.time()
                messages.append(self.freshness().model_dump_json())
            if self.levels is not None and loop.time() - last_levels >= self.settings.levels_every:
                last_levels = loop.time()
                try:
                    changed = self.levels.refresh(self.clock())
                except Exception:  # a file caught half-written: read it again next time
                    log.exception("could not read the walls or the sigma")
                    changed = []
                messages.extend(m.model_dump_json() for m in changed)
            if self.trades is not None:  # every publish: a trade event is on the page within 1 s
                try:
                    events = self.trades.refresh(self.clock())
                except Exception:
                    log.exception("could not read the bot's journal")
                    events = []
                messages.extend(m.model_dump_json() for m in events)
            if self.manual is not None:  # #269: the desk's state and the bot's orders, if changed
                try:
                    desk = self.manual.messages(self.clock())
                except Exception:
                    log.exception("could not read the manual state")
                    desk = []
                messages.extend(m.model_dump_json() for m in desk)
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


def create_app(
    service: MarketService,
    static_dir: Path | None = None,
    flow: "FlowService | None" = None,
    account: AccountService | None = None,
    journal: JournalReader | None = None,
    performance: Performance | None = None,
    ranges: RangeSettingsPage | None = None,
    reports: ReportStore | None = None,
    shadow: ShadowReader | None = None,
    cases: CasesPage | None = None,
    markets: CrossAssetStore | None = None,
    settings_root: Path | None = None,
    profile: VolumeProfileReader | None = None,
    flow_labels: FlowLabelStore | None = None,
    xmarkets: XmarketsReader | None = None,
    flow_state: FlowStateLive | None = None,
    replay: BookTapeReader | None = None,
    level_memory: LevelMemoryReader | None = None,
    macro: MacroService | None = None,
) -> FastAPI:
    """The app. `journal` reads the bot's journal for the Detail page; by default the one the
    trade events come from (`service.trades`). `performance` reads the books, the equity
    snapshots and the journal for the Performance page; by default the journal only. `ranges`
    serves the Settings page (#166); `reports` the analyst's reports for the Research page
    (#180), none without it. `shadow` reads the shadow lines of the same journal (#178).
    `cases` reads and writes the owner's cases journal (#203), none without it. `markets` reads
    BTC and the traditional markets' summary (#217), none without it. `settings_root`: the root
    whose settings folder holds the test-mode switch (#227), none without it. `profile` computes
    the anchored and the day's volume profiles (#247, #390); without it, empty ones. `flow_labels`
    stores the owner's flow labels (#326, `/api/flow-labels`); its writes need the manual desk's
    guard, so it is refused without `service.manual`. `xmarkets` reads the cross-asset bars
    (#328); without it, none and no health line. `flow_state` reads the live flow state from
    the recorder's last seconds (#325); without it, no reading. `replay` reads the recorded DOM
    and tape for the trade playback (#330); without it, nothing recorded. `level_memory` reads
    the flow events kept at their price for the DOM (#348); without it, none. `macro` reads the
    macro panes' bars (#350); without it, no series."""
    if flow_labels is not None and service.manual is None:
        raise ValueError("the flow labels' writes need the manual desk's guard (service.manual)")
    if ranges is not None and service.manual is None:
        # #382: the wall ranges' writes and preview go through the same guard
        raise ValueError("the wall ranges' writes need the manual desk's guard (service.manual)")
    if (cases is not None or settings_root is not None) and service.manual is None:
        # #370: the cases' and the test-mode switch's writes go through the same guard
        raise ValueError("the cases' and the trading mode's writes need the manual desk's guard")
    if journal is None and service.trades is not None:
        journal = JournalReader(service.trades.root, service.trades.asset)
    if shadow is None and service.trades is not None:
        shadow = ShadowReader(service.trades.root, service.trades.asset)
    if performance is None:
        performance = Performance(service.market.asset, journal=journal)
    review = (
        TradeReviewReader(BotJournal(service.trades.root, service.trades.asset))
        if service.trades is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        tasks = [
            asyncio.create_task(service.run_feed()),
            asyncio.create_task(service.run_publisher()),
        ]
        if flow is not None:
            tasks += [
                asyncio.create_task(flow.run_feed()),
                asyncio.create_task(flow.run_publisher()),
            ]
            if flow.shadow is not None:
                tasks.append(asyncio.create_task(flow.run_shadow()))
        if account is not None:
            tasks.append(asyncio.create_task(account.run()))
        yield
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if flow is not None:
            await flow.flush_memory()  # the level memory's last changes (#348), in a thread

    app = FastAPI(title="Agentic Day-Trade Lab: monitor", version="1", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)  # a day of walls is ~1 MB of JSON

    @app.get("/api/health")
    def health() -> Health:
        """A plain `def` (a thread): the cross-asset line reads one small file (#328)."""
        status = None
        if xmarkets is not None:
            try:
                status = xmarkets.status(service.clock())
            except (OSError, ValueError):
                log.exception("could not read the cross-asset recorder's latest.json")
        return Health(
            asset=service.market.asset, stream=service.market.stream.state, xmarkets=status
        )

    @app.get("/api/xmarkets")
    def xmarkets_bars(
        symbol: Annotated[str, Query(max_length=20)],
        interval: XmarketInterval = "1m",
        start: Annotated[datetime | None, Query(alias="from")] = None,
        end: Annotated[datetime | None, Query(alias="to")] = None,
    ) -> XmarketsData:
        """One cross-asset symbol's bars starting in [from, to) (#328), read only; without
        `from`, the last day. `symbol` DXY: the synthetic dollar index. An unknown symbol, or a
        window longer than 7 days, is a 422.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        if not known_symbol(symbol):
            raise HTTPException(status_code=422, detail=f"symbol: not a recorded symbol {symbol}")
        now = service.clock()
        until = _utc(end) if end else now + timedelta(minutes=1)
        since = _utc(start) if start else until - XMARKETS_WINDOW
        if since >= until or until - since > XMARKETS_MAX:
            raise HTTPException(status_code=422, detail="from/to: at most 7 days, from before to")
        if xmarkets is None:
            return XmarketsData(
                symbol=symbol, market="", interval=interval, found=False, bars=[], dxy=[],
                caveat=None, as_of=now,
            )  # fmt: skip
        return xmarkets.read(symbol, interval, since, until, now)

    @app.get("/api/macro")
    async def macro_bars(
        start: Annotated[datetime | None, Query(alias="from")] = None,
        end: Annotated[datetime | None, Query(alias="to")] = None,
    ) -> MacroData:
        """The macro panes' 5-minute bars starting in [from, to) (#350), read only; without
        `from`, the last day. A window longer than 2 days is a 422. DVOL is asked of Deribit
        (at most once a minute, `macro.DvolFeed`); the files are read in a thread, so the
        stream never stalls."""
        now = service.clock()
        until = _utc(end) if end else now + timedelta(minutes=1)
        since = _utc(start) if start else until - MACRO_WINDOW
        if since >= until or until - since > MACRO_MAX:
            raise HTTPException(status_code=422, detail="from/to: at most 2 days, from before to")
        if macro is None:
            return MacroData(start=since, end=until, as_of=now, series=[])
        read_from = min(since, min(until, now) - RHO_WINDOW)
        candles, _ = service.market.history("5m", read_from, until)
        btc = {c.start: c.close for c in candles if c.closed}
        dvol, problem = await macro.dvol.minutes(read_from, until, now)
        return await asyncio.to_thread(macro.reader.read, since, until, now, btc, dvol, problem)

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

    @app.get("/api/walls")
    def walls(
        start: Annotated[datetime | None, Query(alias="from")] = None,
        end: Annotated[datetime | None, Query(alias="to")] = None,
    ) -> WallsHistory:
        """The wall rows computed in [from, to), oldest first; without `from`, the last day.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        now = service.clock()
        until = _utc(end) if end else now + timedelta(minutes=1)
        since = _utc(start) if start else now - WALLS_WINDOW
        rows = service.levels.history(since, until) if service.levels else []
        return WallsHistory(asset=service.market.asset, walls=rows)

    @app.get("/api/journal")
    def journal_day(day: Annotated[date, Query(alias="date")]) -> JournalDay:
        """The bot's journal of one UTC day (`date=YYYY-MM-DD`), its rows and its trades, read
        only (#154). A day with no file is an empty day, not an error.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        now = service.clock()
        if journal is None:
            return JournalDay(
                asset=service.market.asset,
                day=day.isoformat(),
                journal_found=False,
                day_found=False,
                trades=[],
                events=[],
                last_line=None,
                as_of=now,
            )
        return journal.day(day, now)

    @app.get("/api/shadow")
    def shadow_day(day: Annotated[date, Query(alias="date")]) -> ShadowDay:
        """The defended-level signals and shadow trades of one UTC day (#178), read only from
        the bot's journal. Shadow mode: hypothetical trades, never orders, never in the books.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        now = service.clock()
        if shadow is None:
            return ShadowDay(
                asset=service.market.asset,
                day=day.isoformat(),
                journal_found=False,
                signals=[],
                trades=[],
                as_of=now,
                **settings_fields(),
            )
        return shadow.day(day, now)

    @app.get("/api/trade-review")
    def trade_review(
        trade: Annotated[str, Query(max_length=20)],
        day: Annotated[date, Query(alias="date")],
    ) -> TradeReview:
        """One trade for the Overview's review mode (#321): its marks and every change of its
        exit targets, read only from its own day files (`date`: the day it closed, as the
        Performance page gives it; never a scan of the history). A trade number that is not
        digits is a 422; one with no line in those days comes back with `found` false.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        if not valid_trade_id(trade):
            raise HTTPException(status_code=422, detail="trade: a bot trade number (digits)")
        now = service.clock()
        if review is None:
            return TradeReview(
                asset=service.market.asset, trade_id=trade, found=False, side=None,
                mode="counted", rule=None, reason=None, decided_at=None, first_fill=None,
                last_fill=None, closed_at=None, events=[], targets=[], days_read=[], as_of=now,
            )  # fmt: skip
        return review.read(trade, day, now)

    @app.get("/api/flow-state")
    def flow_state_now() -> FlowStateNow:
        """Both directions' flow state now (#325), in shadow: the Overview's chip. A plain
        `def` (a thread): the recent file's read never stalls the streams."""
        now = service.clock()
        if flow_state is None:
            return FlowStateNow(
                asset=service.market.asset, as_of=now, newest_end=None, stale=True, buy=None,
                sell=None,
            )  # fmt: skip
        return flow_state.read(now)

    @app.get("/api/level-memory")
    def level_memory_now() -> LevelMemoryData:
        """The flow events of the last 5 UTC days by level, with their revisits (#348): the
        DOM's memory marks. A plain `def` (a thread): the journal and candle reads never stall
        the streams."""
        now = service.clock()
        if level_memory is None:
            return empty_memory(service.market.asset, now)
        return level_memory.read(now)

    @app.get("/api/entry-gate")
    def entry_gate() -> EntryGateData:
        """The entries' flow gate (#347): the ratio, net and half-life the bot's gate reads, for
        the Flow card. Read only: the values are tier 2 and change only with the owner."""
        return EntryGateData(
            version=ENTRY_SETTINGS.version,
            min_ratio=ENTRY_SETTINGS.gate_min_ratio,
            min_net_usd=ENTRY_SETTINGS.gate_min_net,
            half_life_s=ENTRY_SETTINGS.gate_half_life.total_seconds(),
        )

    @app.get("/api/replay/book-tape")
    def replay_book_tape(
        start: Annotated[datetime, Query(alias="from")],
        end: Annotated[datetime, Query(alias="to")],
    ) -> BookTapeReplay:
        """The recorded DOM (one book a second) and trades of [from, to), at most 5 minutes, for
        the trade playback (#330); read only the files of that span (`replay.py`).

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        since, until = _utc(start), _utc(end)
        try:
            check_span(since, until)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if replay is None:
            return empty_replay(service.market.asset, since, until)
        return replay.read(since, until)

    @app.get("/api/volume-profile")
    def volume_profile(at: datetime | None = None) -> VolumeProfileData:
        """The anchored volume profile now (#247): the anchor, the bins of the closed 30 s
        candles since it, the POC, the value area and the node. Drawn only. With `at` (#321,
        the trade review), as it stood then: the same bounded read, ending at that time (never
        after now).

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        now = service.clock()
        when = min(_utc(at), now) if at is not None else now
        if profile is None:
            return no_profile(service.market.asset, when)
        return profile.read(when)

    @app.get("/api/volume-profile/day")
    def volume_profile_day(at: datetime | None = None) -> VolumeProfileData:
        """The day's volume profile now (#390): the same bins, 30 s computation, POC and value
        area as the anchored one, from 00:00 UTC; the DOM draws it and its buy minus sell per
        price, the 5 min and 30 s charts beside the anchored one (#396). Cached for its 30 s step
        (`VolumeProfileReader.read_day`). Drawn only. With `at` (#396, the trade playback), as it
        stood then, from 00:00 UTC of that day (never after now), not cached.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        now = service.clock()
        when = min(_utc(at), now) if at is not None else now
        if profile is None:
            return no_profile(service.market.asset, when)
        return profile.read_day(when, cache=at is None)

    @app.get("/api/performance")
    def performance_period(
        period: PerformancePeriod = "1d", unit: PerformanceUnit = "btc"
    ) -> PerformanceData:
        """The accumulated P&L, the coin balance and the closed trades of a period, bucketed,
        with the summary tiles (#155). A period or unit outside the lists is a 422.

        A plain `def`: FastAPI runs it in a thread, so reading the files never stalls the
        stream."""
        return performance.read(period, unit, service.clock())

    @app.get("/api/analyst/reports")
    def analyst_reports() -> AnalystReportList:
        """The analyst's reports, newest first (#180), read only. `found` false: no folder."""
        if reports is None:
            return AnalystReportList(reports=[], found=False, unreadable=[])
        return reports.list()

    @app.get("/api/analyst/reports/{report}")
    def analyst_report(report: str) -> AnalystReport:
        """One report by its id (`2026-12-19`, `2026-12-19-week`); 404 when there is none."""
        try:
            found = reports.read(report) if reports is not None else None
        except ValueError as error:
            raise HTTPException(status_code=500, detail=f"report {report} unreadable") from error
        if found is None:
            raise HTTPException(status_code=404, detail=f"no report {report}")
        return found

    @app.get("/api/research/markets")
    def research_markets() -> MarketData:
        """BTC and the traditional markets (#217): the correlations, the regime and how old
        they are (stale past 3 US trading days). Read only; `found` false before the job ran."""
        return read_markets(markets, service.clock())

    @app.websocket("/ws/market")
    async def market(ws: WebSocket) -> None:
        await ws.accept()
        queue = service.subscribe()
        try:
            for first in service.on_connect():
                await ws.send_text(first)
            while (text := await queue.get()) is not CLOSED:
                await ws.send_text(text)
            await ws.close(code=1013)  # try again later: the page reconnects and reloads
        except WebSocketDisconnect:
            pass
        finally:
            service.unsubscribe(queue)

    if ranges is not None:
        range_settings_routes(app, ranges, service.clock)
    if settings_root is not None:
        trading_mode_routes(app, settings_root, service.clock)
    if cases is not None:
        cases_routes(app, cases, service.clock)
    if service.manual is not None:
        manual_routes(app, service.manual, service.clock)
    if flow_labels is not None:
        # #326, behind the manual guard; #371: an "I'd enter" stamp also saves a ★ case
        flow_labels_routes(app, flow_labels, service.clock, cases)
    if flow is not None:
        _flow_route(app, flow)
    if account is not None:
        _account_route(app, account)

    if static_dir is not None and static_dir.is_dir():
        index = static_dir / "index.html"

        async def page() -> FileResponse:
            return FileResponse(index)

        for route in PAGE_ROUTES:
            app.add_api_route(route, page, include_in_schema=False)
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="page")
    else:

        @app.get("/", response_class=PlainTextResponse)
        async def no_page() -> str:
            return (
                "The page is not built: run `npm ci && npm run build` in frontend/, "
                "or use `npm run dev` there. "
                "The API is at /api/candles, /api/walls, /ws/market and /ws/flow.\n"
            )

    return app


def _utc(time: datetime) -> datetime:
    return time.replace(tzinfo=UTC) if time.tzinfo is None else time.astimezone(UTC)


class FlowService:
    """Times & Trades and the DOM (#29): the flow feed, its `Flow`, and the pages on `/ws/flow`.

    A page that falls `queue_size` messages behind is dropped; it reconnects and starts again
    from a new snapshot, as on `/ws/market`. `kind` says which channels the feed reads: on the
    raw ones (#102) what changed goes out every `raw_publish_every` (50 ms) instead of 100 ms.
    """

    def __init__(
        self,
        flow: Flow,
        feed: Feeds,
        clock: Clock = lambda: datetime.now(UTC),
        publish_every: float = 0.1,  # trades batched and the book at most 10 times a second
        queue_size: int = 2000,
        kind: FeedKind = lambda: "100ms",
        raw_publish_every: float = RAW_PUBLISH_EVERY,
        shadow: ShadowLive | None = None,
        shadow_every: float = SHADOW_POLL,
        memory: LevelMemory | None = None,
    ) -> None:
        self.flow = flow
        self.shadow = shadow
        self.memory = memory
        """The DOM's level memory (#348): fed the live marks and the pulled levels, or None."""
        """The shadow's marks every second (#197): a `shadow` message, or None (not sent)."""
        self.shadow_every = shadow_every
        self._shadow_latest: str | None = None
        self.memory_flush_every = MEMORY_FLUSH_EVERY
        self._memory_flushed: datetime | None = None
        self._feed = feed
        self.kind = kind
        self.clock = clock
        self.publish_every = publish_every
        self.raw_publish_every = raw_publish_every
        self.queue_size = queue_size
        self._pages: set[asyncio.Queue[str | None]] = set()

    def subscribe(self) -> tuple[asyncio.Queue[str | None], list[str]]:
        """A new page's queue and its first messages: the recent trades and the book as the
        other pages have it. Taken together, with no await between, so nothing falls between."""
        queue: asyncio.Queue[str | None] = asyncio.Queue(self.queue_size)
        self._pages.add(queue)
        first = [m.model_dump_json() for m in self.flow.welcome(self.clock())]
        if self._shadow_latest is not None:
            first.append(self._shadow_latest)
        return queue, first

    def unsubscribe(self, queue: asyncio.Queue[str | None]) -> None:
        self._pages.discard(queue)

    async def run_feed(self) -> None:
        """Feed the flow; subscribe again on a book sequence gap (only a snapshot repairs it)."""
        try:
            while await self._consume():
                log.warning("%s: book sequence gap; subscribing again", self.flow.asset)
        except SubscriptionRefused:
            log.exception("Deribit refused the flow subscription; no tape or book")

    async def _consume(self) -> bool:
        async with contextlib.aclosing(self._feed()) as messages:
            async for channel, data in messages:
                for event in parse_message(channel, data):
                    if isinstance(event, Trade):
                        self.flow.add_trade(event)
                    elif not self.flow.add_book(event):
                        return True
        return False

    async def run_publisher(self) -> None:
        while True:
            now = self.clock()
            for message in self.flow.drain(now):
                self._broadcast(message.model_dump_json())
                if self.memory is not None and isinstance(message, BookMessage):
                    self.memory.on_pulled(now, message.data.pulled, self.flow.mid())
            raw = self.kind() == "raw"
            await asyncio.sleep(self.raw_publish_every if raw else self.publish_every)

    async def run_shadow(self) -> None:
        """The shadow's per-second loop (#197, `shadow_live.py`): each look runs in a thread, so
        its file reads never stall the streams; a failure is logged and the next look goes on."""
        if self.shadow is None:
            return
        while True:
            now = self.clock()
            try:
                data = await asyncio.to_thread(self.shadow.step, now)
            except Exception:
                log.exception("shadow marks: a look failed; the next one reads again")
                data = None
            if data is not None:
                if self.memory is not None:
                    self.memory.on_live(data.marks)
                message = ShadowLiveMessage(asset=self.flow.asset, ts=now, data=data)
                self._shadow_latest = message.model_dump_json()
                self._broadcast(self._shadow_latest)
            flushed = self._memory_flushed
            if flushed is None or (now - flushed).total_seconds() >= self.memory_flush_every:
                self._memory_flushed = now
                await self.flush_memory()
            await asyncio.sleep(self.shadow_every)

    async def flush_memory(self) -> None:
        """The level memory's changed events to its day files (owner, 2026-12-28), in a thread:
        the event loop only marked them. A failure is logged; the next flush writes them."""
        if self.memory is None or self.memory.files is None:
            return
        try:
            await asyncio.to_thread(self.memory.flush, self.clock())
        except Exception:
            log.exception("level memory: a flush failed; the next one writes the changes")

    def _broadcast(self, text: str) -> None:
        for queue in list(self._pages):
            try:
                queue.put_nowait(text)
            except asyncio.QueueFull:
                log.warning("a flow page fell %d behind; dropping it", queue.qsize())
                self._pages.discard(queue)
                queue.get_nowait()
                queue.put_nowait(CLOSED)


def _flow_route(app: FastAPI, flow: FlowService) -> None:
    @app.websocket("/ws/flow")
    async def flow_socket(ws: WebSocket) -> None:
        await ws.accept()
        queue, first = flow.subscribe()
        try:
            for welcome in first:
                await ws.send_text(welcome)
            while (text := await queue.get()) is not CLOSED:
                await ws.send_text(text)
            await ws.close(code=1013)
        except WebSocketDisconnect:
            pass
        finally:
            flow.unsubscribe(queue)


def _account_route(app: FastAPI, account: AccountService) -> None:
    @app.websocket("/ws/account")
    async def account_socket(ws: WebSocket) -> None:
        await ws.accept()
        queue, first = account.subscribe()
        try:
            for latest in first:
                await ws.send_text(latest)
            while (text := await queue.get()) is not CLOSED:
                await ws.send_text(text)
            await ws.close(code=1013)
        except WebSocketDisconnect:
            pass
        finally:
            account.unsubscribe(queue)
