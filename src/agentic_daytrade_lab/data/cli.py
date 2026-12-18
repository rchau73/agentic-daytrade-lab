"""`adl-candles`: backfill, record live and cross-check 30-second candles.

adl-candles backfill --instrument BTC-PERPETUAL --start 2026-12-16 --end 2026-12-17
adl-candles check --instrument BTC-PERPETUAL --hours 1
adl-candles record --instrument BTC-PERPETUAL
adl-candles retain [--dry-run]   # once a day: roll old candles up, delete past 2 years
"""

import argparse
import asyncio
import logging
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.candles import (
    Candle,
    Trade,
    aggregate,
    bucket_start,
    build_candles,
    ohlc_mismatches,
)
from agentic_daytrade_lab.data.deribit import DeribitPublic, live_trades
from agentic_daytrade_lab.data.retention import apply, retention_plan
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import snapshot
from agentic_daytrade_lab.data.zero_dte import Get, http_get

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
TICKS = {"BTC-PERPETUAL": 0.5, "ETH-PERPETUAL": 0.05}


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    store = CandleStore(Path(args.root))
    if args.command == "backfill":
        return backfill(store, args.instrument, _day(args.start), _day(args.end))
    if args.command == "check":
        return check(args.instrument, args.hours)
    if args.command == "retain":
        return retain(store, datetime.now(UTC).date(), args.dry_run)
    asyncio.run(record(store, args.instrument))
    return 0


def backfill(store: CandleStore, instrument: str, start: datetime, end: datetime) -> int:
    """Rebuild 30-second and 5-minute candles from the trades history, one day at a time."""
    api = DeribitPublic()
    day = start
    while day < end:
        until = min(day + timedelta(days=1), end)
        trades = list(api.trades(instrument, day, until))
        candles = build_candles(trades, THIRTY_S, now=until)
        store.write(instrument, candles)
        store.write(instrument, aggregate(candles, FIVE_MIN))
        logging.info(
            "%s %s: %d trades → %d candles", instrument, day.date(), len(trades), len(candles)
        )
        day = until
    return 0


def retain(store: CandleStore, today: date, dry_run: bool) -> int:
    """Apply the retention ladder to every instrument in the store (or only print the plan)."""
    for instrument in store.instruments():
        plan = retention_plan(store.days(instrument), today)
        for action in plan:
            into = f" into {action.into}" if action.into else ""
            logging.info(
                "%s %s %s %s%s", instrument, action.kind, action.interval, action.day, into
            )
        if not dry_run:
            apply(store, instrument, plan)
    return 0


def check(instrument: str, hours: int) -> int:
    """Acceptance check: our 30 s candles, rebuilt to 5 min, against Deribit's 5-minute OHLC."""
    api = DeribitPublic()
    end = bucket_start(datetime.now(UTC), FIVE_MIN)
    start = end - timedelta(hours=hours)
    ours = aggregate(build_candles(api.trades(instrument, start, end), THIRTY_S, end), FIVE_MIN)
    theirs = [c for c in api.chart(instrument, start, end, minutes=5) if c.start < end]
    mismatches, compared = ohlc_mismatches(ours, theirs, TICKS.get(instrument, 0.0))
    for m in mismatches:
        print(f"{m.start:%H:%M} {m.field}: ours {m.ours} vs Deribit {m.theirs}")
    print(f"{compared} five-minute candles compared, {len(mismatches)} prices off by > 1 tick")
    return 1 if mismatches or not compared else 0


async def record(store: CandleStore, instrument: str) -> None:
    """Live: closed 30 s candles of the current UTC day, rewritten after each close."""
    day_trades: list[Trade] = []
    written_until: datetime | None = None
    async for trade in live_trades(instrument):
        if day_trades and trade.time.date() != day_trades[-1].time.date():
            _flush(store, instrument, day_trades, trade.time)
            day_trades = []
        day_trades.append(trade)
        closed = bucket_start(trade.time, THIRTY_S)
        if written_until is None or closed > written_until:
            _flush(store, instrument, day_trades, closed)
            written_until = closed


def _flush(store: CandleStore, instrument: str, trades: list[Trade], now: datetime) -> None:
    candles: list[Candle] = build_candles(trades, THIRTY_S, now)
    if candles:
        store.write(instrument, candles)
        store.write(instrument, aggregate(candles, FIVE_MIN))


WALL_PERIOD_S = 60


def walls_main(argv: list[str] | None = None) -> int:
    """`adl-walls record`: the bot's asset (`ADL_ASSET`) and half-width come from the settings."""
    parser = argparse.ArgumentParser(prog="adl-walls", description="Record the 0DTE walls.")
    parser.add_argument("command", choices=["record"])
    parser.add_argument("--root", default="data", help="where Parquet files go (gitignored)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    record_walls(WallStore(Path(args.root)), settings.asset, settings.wall_half_width_pct)
    return 0


def record_walls(
    store: WallStore,
    asset: str,
    half_width_pct: float,
    get: Get = http_get,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    ticks: int | None = None,
) -> None:
    """Once a minute, store one row; `ticks` limits the loop (tests), None runs until stopped.

    A failed fetch is logged and the minute is skipped: a recorder that dies at 03:00 leaves a
    day-long hole, one that skips a minute leaves a minute.
    """
    done = 0
    while ticks is None or done < ticks:
        now = clock().replace(second=0, microsecond=0)
        try:
            store.append(snapshot(asset, now, get, half_width_pct))
        except Exception:
            logging.exception("walls %s %s: fetch failed, trying again next minute", asset, now)
        done += 1
        if ticks is None or done < ticks:
            sleep(WALL_PERIOD_S - clock().second)


def _day(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="adl-candles", description=__doc__.splitlines()[0])
    parser.add_argument("--root", default="data", help="where Parquet files go (gitignored)")
    sub = parser.add_subparsers(dest="command", required=True)
    retain_cmd = sub.add_parser("retain", help="roll candles up by age and delete past 2 years")
    retain_cmd.add_argument("--dry-run", action="store_true", help="print the plan, change nothing")
    for name in ("backfill", "check", "record"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--instrument", default="BTC-PERPETUAL")
        if name == "backfill":
            cmd.add_argument("--start", required=True, help="UTC day, e.g. 2026-12-16")
            cmd.add_argument("--end", required=True, help="UTC day, exclusive")
        if name == "check":
            cmd.add_argument("--hours", type=int, default=1)
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
