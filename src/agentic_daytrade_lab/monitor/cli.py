"""`adl-monitor`: the live chart page and its API, for the bot's asset (`ADL_ASSET`).

adl-monitor                          # http://127.0.0.1:8000, the page from frontend/dist
adl-monitor --port 8080 --root data  # the stores the recorders write (candles, walls, sigma)

It listens on 127.0.0.1 only unless `--host` says otherwise: the page has no login yet.
At start it reads the stored 30 s candles of the last 5 days, then the trades since the last of
them from Deribit's history (at most `--backfill-hours`), then follows the live trades.
Times & Trades and the DOM (`/ws/flow`, #29) come from a second subscription to mainnet: with
ADL_FLOW_RAW=true and a mainnet read-only key (DERIBIT_MAINNET_READ_CLIENT_ID / _SECRET, #102)
the `trades.*.raw` and `book.*.raw` channels, every change as it happens; otherwise the public
`trades.*.100ms` and `book.*.100ms` ones, and the data-age card says "flow: 100 ms". The testnet
key below is never sent to mainnet (`flow_feed.py`).
The top bar (`/ws/account`, #30) reads the Deribit testnet account with its own read-only key,
DERIBIT_READ_CLIENT_ID / DERIBIT_READ_CLIENT_SECRET (DERIBIT_ENV=testnet), never the trading key;
without one it says "account not connected" and the rest of the page works. B, the DVOL band and
the day and week P&L come from the books `adl-books` writes under `--root` (#106). The gamma card
reads the walls recorder's latest row under `--root`. The bot's trades (#109) and the Detail
page's day (#154, `GET /api/journal`) come from its journal under `--journal-root` (default
`--root`), read only: the monitor never gets its key. The shadow detector's marks (#197) are
read every second from the flow recorder's seconds, the candles and the journal, and go out on
`/ws/flow`. The Performance page (#155,
`GET /api/performance`) reads the books, the equity snapshots the books service stores every
minute under `--root` (`account/<ASSET>/`) and the journal, all read only.
The Settings page (#166, `/api/settings/ranges`) writes only the wall ranges' widths, in
`ADL_SETTINGS_DIR` (else `--root`/settings); in the stack that folder is writable. The owner's
"I'd take this" cases (#203, `/api/cases`) go to `cases.json` in `ADL_CASES_DIR` (else
`--root`/cases): in the stack the `cases` volume, the only other writable mount, which the bot never
mounts. The owner's flow labels (#326, `/api/flow-labels`) go to `ADL_FLOW_LABELS_DIR` (else
`flow-labels/` in the cases folder: the same `cases` volume), one JSONL file per UTC day.
The Research page's "BTC and markets" (#217, `GET /api/research/markets`) reads the
summary `adl-research markets` writes in `--markets-root` (`ADL_MARKETS_ROOT`, else
`research-data`; `<root>/cross_asset/summary.json`), read only.
"""

import argparse
import logging
import os
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candles import Trade
from agentic_daytrade_lab.data.cli import history_until_now
from agentic_daytrade_lab.data.deribit import (
    DeribitPublic,
    StreamState,
    live_trades,
)
from agentic_daytrade_lab.data.store import AccountStore, CandleStore, FlowStore
from agentic_daytrade_lab.monitor.account import AccountService, account_reader, wall_source
from agentic_daytrade_lab.monitor.books import BooksStore, books_inputs
from agentic_daytrade_lab.monitor.flow import Flow
from agentic_daytrade_lab.monitor.flow_feed import FlowSource, mainnet_key
from agentic_daytrade_lab.monitor.market import THIRTY_S, Market, keep_since, seed
from agentic_daytrade_lab.shadow.settings import RuntimeDefended

log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adl-monitor", description="The live chart page and its API."
    )
    parser.add_argument("--host", default="127.0.0.1", help="no login yet: keep it local")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--root", default="data", help="the recorders' stores: candles, walls, sigma (Parquet)"
    )
    parser.add_argument(
        "--journal-root",
        default=None,
        help="the bot's journal (<journal-root>/journal/<ASSET>/<day>.jsonl); default --root",
    )
    parser.add_argument(
        "--reports-root",
        default=os.environ.get("ADL_REPORTS_ROOT") or None,
        help="the analyst's reports (<reports-root>/reports/analyst/, #180); default --root",
    )
    parser.add_argument(
        "--markets-root",
        default=os.environ.get("ADL_MARKETS_ROOT") or "research-data",
        help="the research store holding cross_asset/summary.json (#217), read only",
    )
    parser.add_argument("--static", default="frontend/dist", help="the built page")
    parser.add_argument(
        "--backfill-hours",
        type=float,
        default=2.0,
        help="read at most this many hours of trades history to fill the gap since the store",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    import uvicorn  # the monitor extra; imported here so --help works without it

    from agentic_daytrade_lab.analyst.report import ReportStore
    from agentic_daytrade_lab.monitor.app import (
        FlowService,
        MarketService,
        bot_link_reader,
        create_app,
        disk_reader,
        gap_reader,
    )
    from agentic_daytrade_lab.monitor.case_store import CaseStore, cases_dir
    from agentic_daytrade_lab.monitor.cases import CasesPage
    from agentic_daytrade_lab.monitor.flow_labels import FlowLabelStore, flow_labels_dir
    from agentic_daytrade_lab.monitor.flow_state import FlowStateLive
    from agentic_daytrade_lab.monitor.journal_day import JournalReader
    from agentic_daytrade_lab.monitor.level_memory import LevelMemory, LevelMemoryReader
    from agentic_daytrade_lab.monitor.level_memory_files import (
        LevelMemoryFiles,
        level_memory_dir,
    )
    from agentic_daytrade_lab.monitor.levels import Levels
    from agentic_daytrade_lab.monitor.macro import (
        DvolFeed,
        MacroReader,
        MacroService,
        deribit_dvol_minutes,
    )
    from agentic_daytrade_lab.monitor.manual import ManualPage
    from agentic_daytrade_lab.monitor.mode_ledger import LedgerReader
    from agentic_daytrade_lab.monitor.performance import Performance
    from agentic_daytrade_lab.monitor.range_settings import RangeSettingsPage
    from agentic_daytrade_lab.monitor.replay import BookTapeReader
    from agentic_daytrade_lab.monitor.shadow_live import ShadowLive
    from agentic_daytrade_lab.monitor.trades import TradeJournal
    from agentic_daytrade_lab.monitor.volume_profile import VolumeProfileReader
    from agentic_daytrade_lab.monitor.xmarkets import XmarketsReader
    from agentic_daytrade_lab.research.cross_asset import CrossAssetStore

    settings = Settings()
    asset = settings.asset
    instrument = f"{asset}-PERPETUAL"
    root = Path(args.root)
    market = start_market(CandleStore(root), asset, instrument, args.backfill_hours)

    def feed(on_state: StreamState) -> AsyncIterator[Trade]:
        return live_trades(instrument, on_state=on_state)

    def ages(now: datetime) -> tuple[float | None, float | None]:
        walls = health.walls_last_time(root, asset, now)
        flow = health.flow_confirmed(root, instrument)  # C10's age (PRD v3.47)
        return (
            None if walls is None else (now - walls).total_seconds(),
            None if flow is None else (now - flow).total_seconds(),
        )

    source = FlowSource(instrument, mainnet_key(settings))
    log.info("flow: %s channels%s", source.kind, f" ({source.reason})" if source.reason else "")

    def flow_feed() -> AsyncGenerator[tuple[str, Any], None]:
        return source.messages()

    journal_root = Path(args.journal_root) if args.journal_root else root
    # The shadow detector's marks every second (#197): read only, the stores and the journal.
    shadow_live = ShadowLive(
        Stores(root, asset, instrument), BotJournal(journal_root, asset), RuntimeDefended(root)
    )
    # #348: the DOM's level memory, fed the live marks and the pulled levels; its live events
    # kept 5 days in the cases volume (owner, 2026-12-28), read back once here
    memory = LevelMemory(datetime.now(UTC), LevelMemoryFiles(level_memory_dir(root), asset))
    memory.load(datetime.now(UTC))
    flow = FlowService(
        Flow(asset), flow_feed, kind=lambda: source.kind, shadow=shadow_live, memory=memory
    )
    service = MarketService(
        market,
        feed,
        ages,
        levels=Levels(root, asset),
        flow_feed=lambda: source.kind,
        trades=TradeJournal(journal_root, asset),
        disk=disk_reader(root),
        gap=gap_reader(root, instrument),
        bot_link=bot_link_reader(journal_root, asset),  # #393: where the bot stamps it
        # #269: manual trading, relayed to the bot through its command channel; never the key
        manual=ManualPage(
            Channel(journal_root, asset), asset, control=Control(journal_root, asset)
        ),
    )
    reader = account_reader(settings, httpx.AsyncClient(timeout=10), currency=asset)
    if isinstance(reader, str):
        log.warning("top bar: %s", reader)
    account = AccountService(
        asset,
        reader,
        # #227: the counted P&L (less the test trades of the journal) and the owner's switch
        inputs=books_inputs(BooksStore(root), asset, LedgerReader(journal_root, asset), root),
        walls=wall_source(root, asset),
    )
    journal = JournalReader(journal_root, asset, BooksStore(root))  # the Detail page (#154)
    performance = Performance(  # the Performance page (#155): books, snapshots, journal
        asset,
        books=BooksStore(root),
        snapshots=AccountStore(root),
        journal=journal,
        settings_root=root,  # the Test panel's switch (#227)
    )
    ranges = RangeSettingsPage(root, asset, settings)  # the Settings page (#166)
    reports = ReportStore(Path(args.reports_root) if args.reports_root else root)  # #180
    cases = CasesPage(CaseStore(cases_dir(root)), asset)  # "I'd take this" (#203)
    app = create_app(
        service,
        Path(args.static),
        flow,
        account,
        journal,
        performance,
        ranges,
        reports,
        cases=cases,
        markets=CrossAssetStore(Path(args.markets_root)),  # #217
        settings_root=root,  # the test-mode switch (#227)
        profile=VolumeProfileReader(Stores(root, asset, instrument)),  # the VPVR (#247)
        flow_labels=FlowLabelStore(flow_labels_dir(root), asset),  # #326
        xmarkets=XmarketsReader(root),  # the cross-asset bars (#328), read only
        flow_state=FlowStateLive(FlowStore(root), instrument, asset),  # #325, in shadow
        replay=BookTapeReader(FlowStore(root), asset, instrument),  # the playback's DOM (#330)
        level_memory=LevelMemoryReader(  # the DOM's level memory (#348), read only
            Stores(root, asset, instrument), BotJournal(journal_root, asset), memory
        ),
        # the macro panes (#350): tv/ and xmarkets/ read only, DVOL from Deribit's public API
        macro=MacroService(
            MacroReader(root), DvolFeed(deribit_dvol_minutes(httpx.AsyncClient(timeout=10), asset))
        ),
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


def start_market(store: CandleStore, asset: str, instrument: str, backfill_hours: float) -> Market:
    now = datetime.now(UTC)
    stored = store.read(instrument, THIRTY_S, keep_since(now), now)
    earliest = now - timedelta(hours=backfill_hours)
    # from the last stored candle's start: its trades tell whether the sequence went on (#369)
    since = max(stored[-1].start, earliest) if stored else earliest
    trades: list[Trade] = []
    if backfill_hours > 0 and now - since > THIRTY_S:
        try:
            trades = list(history_until_now(DeribitPublic(), instrument, since))
        except Exception:
            log.exception("%s: no trades history since %s; starting live", instrument, since)
    closed, forming, last_seq = seed(stored, trades, datetime.now(UTC))
    log.info(
        "%s: %d stored candles, %d trades read since %s",
        instrument,
        len(stored),
        len(trades),
        f"{since:%Y-%m-%d %H:%M:%S}",
    )
    market = Market(asset, closed, started=now, last_seq=last_seq)
    for trade in forming:
        market.add(trade)
    return market


if __name__ == "__main__":
    raise SystemExit(main())
