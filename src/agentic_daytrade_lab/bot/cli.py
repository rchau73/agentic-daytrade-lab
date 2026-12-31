"""`adl-bot`: the bot on Deribit testnet (#109), for the bot's asset (`ADL_ASSET`).

adl-bot run                 # reconcile, then trade: the 5-minute decision, 30 s entries, exits
adl-bot stop                # no new entries, the open position keeps its stops (an owner's pause
                            # set from the monitor stays the owner's, #373)
adl-bot stop --flatten      # the kill switch (C11): cancel, flatten, stay idle
adl-bot start               # entries allowed again (the running bot sees it within a second);
                            # exit 1 when the pause is the owner's, from the monitor (#373)
adl-bot start --owner       # the owner's own override: lifts the owner's pause too
adl-bot status              # stopped or not, the journal read, and the open trade it holds
adl-bot backfill-fill --day D --label L [--write]
                            # #256: journal an order's fills a restart replayed but never wrote,
                            # read with the READ-ONLY key (bot/backfill.py); a dry run by default

`--root` is where the recorders' stores are (read only: candles, walls, flow, books);
`--journal-root` is the bot's own: `<journal-root>/journal/<ASSET>/<day>.jsonl` and the owner's
switch `<journal-root>/control/<ASSET>/stop`. Their defaults are `ADL_DATA_ROOT` and
`ADL_JOURNAL_ROOT` when set (the stack sets them to `/app/data` and `/app/bot`, so `docker exec
<bot> adl-bot status` reads the bot's own journal, #135), else `data` and `--root`.

The owner's manual orders from the monitor (#269) are read from `ADL_MANUAL_DIR` (the `manual`
volume; default `<journal-root>/manual`), executed by this process, and answered in
`<journal-root>/manual/<ASSET>/` (`bot/manual_channel.py`).

The trading key is the bot's sub-account's, DERIBIT_CLIENT_ID / DERIBIT_CLIENT_SECRET with
DERIBIT_ENV=testnet; the order client refuses anything else. Who starts it on testnet (the owner,
or the PM after a deploy) is in docs/process.md.

Exit codes of `run`: 2 no usable key or not testnet, 3 the account holds what the journal does
not name (refused, nothing sent).
"""

import argparse
import asyncio
import contextlib
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from agentic_daytrade_lab.bot.backfill import run_backfill
from agentic_daytrade_lab.bot.control import Control, Mode, owners_pause_message
from agentic_daytrade_lab.bot.journal import BOT, BotJournal, default_roots, read_open_trade
from agentic_daytrade_lab.bot.manual import SWITCH_BY
from agentic_daytrade_lab.bot.manual import journaled as manual_journaled
from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.bot.trading_mode import RuntimeMode
from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.execution.client import StartupRefused, order_client
from agentic_daytrade_lab.shadow.direction_live import DirectionSettings, DirectionShadows
from agentic_daytrade_lab.shadow.dte1_live import Dte1Shadow
from agentic_daytrade_lab.shadow.first_exit_edge_live import EdgeExitShadow
from agentic_daytrade_lab.shadow.flow_exits_live import FlowExitShadow
from agentic_daytrade_lab.shadow.flow_state import FlowStateShadow
from agentic_daytrade_lab.shadow.runner import ShadowRunner
from agentic_daytrade_lab.shadow.settings import RuntimeDefended
from agentic_daytrade_lab.shadow.takeover_path_live import BotPathShadow
from agentic_daytrade_lab.trading.pullback import PullbackSettings

log = logging.getLogger(__name__)

TICK = 0.25  # seconds between ticks: a fill reaches the journal, and the page, within a second


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adl-bot", description="The bot on Deribit testnet.")
    data_root, journal_default = default_roots()
    parser.add_argument(
        "--root", default=data_root, help="the recorders' stores, read only (ADL_DATA_ROOT, data)"
    )
    parser.add_argument(
        "--journal-root",
        default=journal_default,
        help="the bot's journal and switch (ADL_JOURNAL_ROOT, else --root)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="reconcile with the exchange, then trade")
    off = sub.add_parser("stop", help="no new entries; the open position keeps its stops")
    off.add_argument("--flatten", action="store_true", help="the kill switch: cancel, flatten")
    on = sub.add_parser("start", help="entries allowed again")
    on.add_argument(
        "--owner",
        action="store_true",
        help="the owner's own override: also lift a pause the owner set from the monitor (#373)",
    )
    sub.add_parser("status", help="stopped or not, and the open trade")
    fill = sub.add_parser(
        "backfill-fill",
        help="journal an order's fills a restart missed (#256), read with the read-only key",
    )
    fill.add_argument("--day", required=True, type=date.fromisoformat, help="the UTC day's file")
    fill.add_argument("--label", required=True, help="the order's label, as on the exchange")
    fill.add_argument("--write", action="store_true", help="append (default: print only)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = Settings()
    asset = settings.asset
    root = Path(args.root)
    journal_root = Path(args.journal_root) if args.journal_root else root
    control = Control(journal_root, asset)
    journal = BotJournal(journal_root, asset)
    if args.command == "stop":
        return stop(control, asset, "flatten" if args.flatten else "pause", datetime.now(UTC))
    if args.command == "start":
        return start(control, asset, owner=args.owner)
    if args.command == "status":
        return status(journal_root, asset, control, datetime.now(UTC))
    if args.command == "backfill-fill":
        return asyncio.run(run_backfill(settings, journal, args.day, args.label, args.write))
    return asyncio.run(run(settings, root, journal, control))


def stop(control: Control, asset: str, mode: Mode, now: datetime) -> int:
    """`deploy.sh stop-bot`. A pause the owner set stays the owner's (#373): a PM's pause on top
    of it would let the PM's start-bot clear it. The kill switch replaces any pause."""
    current = control.read_stop()
    if mode == "pause" and current is not None and current.owners_pause:
        print(f"bot {asset}: already paused by the owner; the pause stays the owner's")
        return 0
    control.stop(mode, by=SWITCH_BY, at=now)
    print(f"bot {asset}: stopped ({mode}); the running bot acts on it within a second")
    return 0


def start(control: Control, asset: str, owner: bool) -> int:
    """`deploy.sh start-bot`: entries allowed again. A pause the owner set from the monitor
    stays until the owner lifts it (#373, the owner 2026-12-28): refused (exit 1) unless
    `--owner`, the owner's own override. The PM's pause and the kill switch clear as before."""
    current = control.read_stop()
    if current is not None and current.owners_pause and not owner:
        print(f"bot {asset}: {owners_pause_message(current)}", file=sys.stderr)
        return 1
    control.start()
    print(f"bot {asset}: entries allowed")
    return 0


def status(journal_root: Path, asset: str, control: Control, now: datetime) -> int:
    """The switch and the open trade, read as the guard reads it (#135). Exit 1 when there is
    no journal where it looked: "none" would then be a guess, not the journal's answer."""
    report = read_open_trade(journal_root, asset, now)
    print(f"bot {asset}: {control.read() or 'trading'}")
    print(f"journal: {report.journal}{'' if report.found else ' (missing: wrong --journal-root?)'}")
    print(report.headline())
    for line in report.details():
        print(f"  {line}")
    return 0 if report.found else 1


async def run(settings: Settings, root: Path, journal: BotJournal, control: Control) -> int:
    asset = settings.asset
    instrument = f"{asset}-PERPETUAL"
    now = datetime.now(UTC)
    open_trade = journal.open_trade(now)
    open_manual = manual_journaled(journal, now)  # #269: a manual trade resumes under its run
    run_id = open_trade.run if open_trade else open_manual.run if open_manual else None
    made = order_client(settings, instrument, run=run_id)
    if isinstance(made, str):
        log.error("not trading: %s", made)
        journal.write(now, BOT, status="refused", reason=made)
        return 2
    stores = Stores(root, asset, instrument)
    # Defended levels in shadow mode (#178): the stores and the journal only, no order client.
    shadow = ShadowRunner(stores, journal, RuntimeDefended(root))
    # The owner's test-mode switch (#227): the settings volume, reread every minute.
    # Pullback slices (#222): ADL_PULLBACK_SLICES=off|shadow|live, live by default (v3.36).
    pullback = PullbackSettings(mode=settings.pullback_slices)
    log.info("pullback slices: %s", pullback.mode)
    log.info("edge first exit shadow: %s", "on" if settings.edge_exit_shadow else "off")
    log.info("direction shadows: %s", "on" if settings.direction_shadows else "off")
    bot = Bot(
        made,
        stores,
        journal,
        control,
        shadow=shadow,
        trading_mode=RuntimeMode(root),
        pullback_settings=pullback,
        # The flow-trailed last target and the reversal exit (#248): shadow, journal only.
        flow_exits=FlowExitShadow(stores, journal),
        # The range edge as the pullbacks' first target (PRD v3.43): shadow, journal only;
        # ADL_EDGE_EXIT_SHADOW=false switches it off.
        edge_exit=EdgeExitShadow(stores, journal) if settings.edge_exit_shadow else None,
        # The bot's own path after the owner takes a trade over (PRD E9): shadow, journal only.
        takeover_path=BotPathShadow(stores, journal),
        # The sigma distance and the Wyckoff phase on every decision, and the direction shadows
        # "sigma defence" and "phase A" (PRD v3.48): journal only; ADL_DIRECTION_SHADOWS=false
        # switches the shadows off (the recording stays).
        direction=DirectionShadows(
            stores, journal, DirectionSettings(enabled=settings.direction_shadows)
        ),
        # The 1DTE walls (PRD v3.50): the playbook on the next day's expiry's walls, its own
        # simulated trade, journal only; ADL_DTE1_SHADOW=false switches it off.
        dte1=Dte1Shadow(stores, journal, DirectionSettings(enabled=settings.dte1_shadow)),
        # The open trade's flow state (#325): shadow, a `flow state` line per change.
        flow_state=FlowStateShadow(journal),
        manual_channel=Channel(journal.root, asset),  # #269: the monitor's manual commands
    )
    try:
        await bot.start(now)
    except StartupRefused as refused:
        log.error("not trading: %s", refused)
        return 3
    log.info("bot %s running as run %s", asset, made.state.run)
    try:
        while True:
            try:
                await bot.tick(datetime.now(UTC))
            except Exception:  # one bad tick must not stop the protection of the position
                log.exception("tick failed; the next one reads everything again")
            await asyncio.sleep(TICK)
    finally:
        with contextlib.suppress(Exception):
            journal.write(datetime.now(UTC), BOT, status="stopped", reason="process ended")
        await made.close()  # the orders on the exchange stay: the stops keep protecting


if __name__ == "__main__":
    raise SystemExit(main())
