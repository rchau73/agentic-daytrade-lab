"""`adl-candles`: backfill, record live and cross-check 30-second candles.

adl-candles backfill --instrument BTC-PERPETUAL --start 2026-12-16 --end 2026-12-17
adl-candles check --instrument BTC-PERPETUAL --hours 1
adl-candles record --instrument BTC-PERPETUAL
adl-candles age --instrument BTC-PERPETUAL   # health: exit 0 when the last candle is < 2 min old
adl-candles retain [--dry-run]   # once a day: record the past days' wall touches, roll old
                                 # candles and walls up, delete past 2 years, delete raw flow
                                 # past ADL_RAW_FLOW_DAYS (90) and equity snapshots past 2 years,
                                 # and guard the disk (under 5 GB free: oldest raw flow first);
                                 # cross-asset bars (#328): 30 s past 90 days, 1 min past 2 years
adl-walls record                 # the bot's asset (ADL_ASSET), one row a minute
adl-walls age                    # health: exit 0 when the last wall row is < 3 min old
adl-walls touches --days 7       # the walls' touch records of the last 7 UTC days (today so far)
adl-walls ranges show            # the active range half-widths, their source, today's ranges
adl-walls ranges set --normal 0.15   # change them at runtime: the recorder's next minute (#139)
adl-walls ranges set --side put --quiet 0.15   # only the put ranges' (#166); both when omitted
adl-walls ranges reset           # back to the env widths (ADL_WALL_HALF_WIDTH_PCT_*)
adl-flow record                  # the bot's asset: flow features every second
adl-flow age                     # the flow's age, since last confirmed (C10: at most 1.5 s)
"""

import argparse
import asyncio
import contextlib
import json
import logging
import sys
import time
from collections import deque
from collections.abc import AsyncGenerator, Callable, Iterable, Iterator, Mapping
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.candle_recorder import (
    Between,
    CandleRecorder,
    History,
    Sleep,
    TradeStream,
)
from agentic_daytrade_lab.data.candles import (
    Trade,
    aggregate,
    bucket_start,
    build_candles,
    ohlc_mismatches,
)
from agentic_daytrade_lab.data.deribit import (
    DeribitPublic,
    book_channel,
    live_messages,
    live_trades,
    trades_channel,
)
from agentic_daytrade_lab.data.disk import free_bytes, guard_disk
from agentic_daytrade_lab.data.flow import (
    CONFIRM_EVERY,
    FlowEngine,
    FlowRow,
    build_history,
    confirmation,
    parse_message,
)
from agentic_daytrade_lab.data.range_widths import (
    SIDES,
    RuntimeRanges,
    active_rule,
    change,
    env_widths,
    file_meta,
    migrate_legacy,
    settings_path,
)
from agentic_daytrade_lab.data.retention import (
    RAW_FLOW_DAYS,
    WALL_LADDER,
    Action,
    apply,
    apply_walls,
    clean_account,
    clean_flow,
    retention_plan,
)
from agentic_daytrade_lab.data.sigma import (
    NO_OPEN,
    OPEN_WINDOW,
    SIGMA_GRACE,
    SigmaRow,
    candle_open,
    exchange_open,
    late_sigma_at,
    midnight_of,
    sigma_at,
)
from agentic_daytrade_lab.data.stable_walls import StableShadow
from agentic_daytrade_lab.data.store import (
    DTE1_WALLS,
    ONE_MINUTE,
    AccountStore,
    CandleStore,
    FlowStore,
    RawMessage,
    SigmaStore,
    TouchStore,
    WallStore,
)
from agentic_daytrade_lab.data.touches import WallTouch, table, wall_touches
from agentic_daytrade_lab.data.wall_range import (
    DEFAULT_RANGE_RULE,
    PerSide,
    RangeSettings,
    RangeSide,
    day_type,
    half_width_pct,
    wall_range,
)
from agentic_daytrade_lab.data.walls import snapshot
from agentic_daytrade_lab.data.xmarkets import XmarketStore, clean_xmarkets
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
        raw_days = Settings().raw_flow_days
        return retain(store, datetime.now(UTC).date(), args.dry_run, raw_days=raw_days)
    if args.command == "age":
        return health.check("candles", store.root, args.instrument, datetime.now(UTC), args.max_age)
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


def retain(
    store: CandleStore,
    today: date,
    dry_run: bool,
    flow: FlowStore | None = None,
    walls: WallStore | None = None,
    raw_days: int = RAW_FLOW_DAYS,
    free: Callable[[], int] | None = None,
) -> int:
    """Apply the retention ladder to every instrument's candles and every asset's walls (or only
    print the plan).

    The same daily run deletes raw flow past `raw_days` (90, #240), the account's equity
    snapshots past two years (#155) and the cross-asset bars past theirs (#328), so one
    scheduled job keeps the disk bounded. Then the disk guard (#240) reads the data volume's free
    space (`free`, by default the store's filesystem): under 10 GB it warns, under 5 GB it deletes
    the oldest raw flow days, nothing else.
    It first records the touch statistics of every ended day that has none yet (#104), before
    the walls' 1-minute rows are rolled up.
    """
    flow = flow or FlowStore(store.root)
    walls = walls or WallStore(store.root)
    touches = TouchStore(store.root)
    for asset in walls.assets():
        for day in walls.days(asset).get(ONE_MINUTE, []):
            if day < today and touches.read(asset, day) is None:
                found = day_touches(store, walls, SigmaStore(store.root), asset, day)
                logging.info("%s wall touches %s: %d walls", asset, day, len(found))
                if not dry_run:
                    touches.write(asset, day, found)
    for kind, instrument, day in clean_flow(flow, today, dry_run, raw_days):
        logging.info("%s flow %s %s delete", instrument, kind, day)
    guard_disk(flow, today, free or (lambda: free_bytes(store.root)), dry_run)
    for asset, day in clean_account(AccountStore(store.root), today, dry_run):
        logging.info("%s equity snapshots %s delete", asset, day)
    for symbol, label, day in clean_xmarkets(XmarketStore(store.root), today, dry_run):
        logging.info("%s cross-asset %s bars %s delete", symbol, label, day)
    for instrument in store.instruments():
        plan = retention_plan(store.days(instrument), today)
        _log_plan(instrument, plan)
        if not dry_run:
            apply(store, instrument, plan)
    dte1 = WallStore(walls.root, DTE1_WALLS)  # PRD v3.50: the 1DTE walls, the same ladder
    for store_walls, label in ((walls, "walls"), (dte1, "1DTE walls")):
        for asset in store_walls.assets():
            plan = retention_plan(store_walls.days(asset), today, WALL_LADDER)
            _log_plan(f"{asset} {label}", plan)
            if not dry_run:
                apply_walls(store_walls, asset, plan)
    return 0


def day_touches(
    candles: CandleStore, walls: WallStore, sigmas: SigmaStore, asset: str, day: date
) -> list[WallTouch]:
    """One UTC day's touch records, from its 30 s candles, wall rows and sigma on disk."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    bars = candles.read(f"{asset}-PERPETUAL", THIRTY_S, start, start + timedelta(days=1))
    sigma = sigmas.read(asset, day)
    return wall_touches(
        asset,
        day,
        bars,
        walls.read(asset, day),
        sigma.sd if sigma else None,
        sigma.late if sigma else None,
    )


def show_touches(root: Path, asset: str, today: date, days: int) -> str:
    """The touch records of the last `days` UTC days, oldest first, as a table.

    An ended day is read from its file, or computed and written when it has none; today is
    computed so far and never written (it is not over).
    """
    candles, walls, touches = CandleStore(root), WallStore(root), TouchStore(root)
    out: list[WallTouch] = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        found = touches.read(asset, day) if day < today else None
        if found is None:
            found = day_touches(candles, walls, SigmaStore(root), asset, day)
            if day < today and found:
                touches.write(asset, day, found)
        out.extend(found)
    return table(out)


def _log_plan(name: str, plan: list[Action]) -> None:
    for action in plan:
        into = f" into {action.into}" if action.into else ""
        logging.info("%s %s %s %s%s", name, action.kind, action.interval, action.day, into)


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


async def record(
    store: CandleStore,
    instrument: str,
    live: TradeStream | None = None,
    history: History | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    between: Between | None = None,
    sleep: Sleep = asyncio.sleep,
) -> None:
    """Live: closed 30 s candles of the current UTC day, rewritten after each close
    (`CandleRecorder`).

    A restart (a crash, a deploy) keeps the day so far (#35): the day's candles already on disk
    are kept, and the trades since the last of them are read from the trades history before the
    stream starts; trades the stream repeats are skipped by trade sequence. With nothing on disk
    for the day (a first start) it records live at once; `backfill` fills the hours before. A
    hole in the trade sequence (a lost feed, #294) is backfilled from the trades history
    (`between`; by default the history `history` reads), and stays a gap, never flat fillers,
    when it cannot be.
    """
    if history is None:
        history = lambda since: history_until_now(DeribitPublic(), instrument, since)  # noqa: E731
        # Its own client, a request per 0.1 s at most: the backfill runs in a worker thread.
        gaps = DeribitPublic(min_interval=0.1)
        between = between or (lambda start, end: gaps.trades(instrument, start, end))
    elif between is None:
        read = history
        between = lambda start, end: [t for t in read(start) if t.time < end]  # noqa: E731
    recorder = CandleRecorder(
        store,
        instrument,
        live or (lambda: live_trades(instrument)),
        history,
        between,
        clock,
        sleep=sleep,
    )
    await recorder.run()


WALL_PERIOD_S = 60
RANGE_NAMES = ("quiet", "normal", "high")


def walls_main(argv: list[str] | None = None) -> int:
    """`adl-walls record`: the bot's asset (`ADL_ASSET`) comes from the settings; the range
    half-widths from `settings/wall_ranges.json` when valid, else the settings (#139), each side
    its own (#166).

    It also records the day's sigma (#85) at 00:00 UTC, from the same chain, or a late one (#119).
    `adl-walls ranges show|set|reset [--side call|put]` reads and changes the half-widths with no
    restart.
    """
    parser = argparse.ArgumentParser(
        prog="adl-walls", description="Record the 0DTE walls; show how the price touched them."
    )
    parser.add_argument("command", choices=["record", "age", "touches", "ranges"])
    parser.add_argument(
        "action", nargs="?", choices=["show", "set", "reset"], help="ranges: what to do (show)"
    )
    parser.add_argument("--root", default="data", help="where Parquet files go (gitignored)")
    parser.add_argument("--max-age", type=float, help="age: seconds still healthy (180)")
    parser.add_argument("--days", type=int, default=7, help="touches: UTC days to show (7)")
    for name in RANGE_NAMES:
        parser.add_argument(f"--{name}", type=float, help=f"ranges set: the {name} half-width, %%")
    parser.add_argument(
        "--side", choices=SIDES, help="ranges: only the call or the put ranges (both when omitted)"
    )
    args = parser.parse_args(argv)
    if args.action is not None and args.command != "ranges":
        parser.error(f"{args.command} takes no action")
    given = {n: getattr(args, n) for n in RANGE_NAMES if getattr(args, n) is not None}
    if given and args.action != "set":
        parser.error("--quiet/--normal/--high go with `ranges set`")
    if args.action == "set" and not given:
        parser.error("ranges set needs at least one of --quiet, --normal, --high")
    if args.side is not None and args.command != "ranges":
        parser.error("--side goes with `ranges`")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    root = Path(args.root)
    if args.command == "age":
        return health.check("walls", root, settings.asset, datetime.now(UTC), args.max_age)
    if args.command == "touches":
        print(show_touches(root, settings.asset, datetime.now(UTC).date(), args.days))
        return 0
    if args.command == "ranges":
        migrate_legacy(root)
        action = args.action or "show"
        now = datetime.now(UTC)
        return ranges(root, settings.asset, settings, action, given, now, args.side)
    migrate_legacy(root)  # a #139 file in <root>/settings moves to ADL_SETTINGS_DIR (#166)
    sigmas, candles = SigmaStore(root), CandleStore(root)
    rule = RuntimeRanges(root, settings)
    dte1 = WallStore(root, DTE1_WALLS)  # PRD v3.50: the 1DTE walls in shadow
    record_walls(WallStore(root), settings.asset, rule, sigmas=sigmas, candles=candles, dte1=dte1)
    return 0


def ranges(
    root: Path,
    asset: str,
    settings: RangeSettings,
    action: str,
    given: dict[str, float],
    now: datetime,
    side: RangeSide | None = None,
) -> int:
    """`adl-walls ranges show|set|reset [--side call|put]` (#139, #166).

    `set` changes the given widths of one side, or of both with no `--side`, and keeps the rest.
    `reset` with no `--side` removes the file (the env widths, both sides); with `--side`, that
    side goes back to the env widths and the other keeps its own. The walls recorder rereads the
    file each minute: a change applies from its next minute, with no restart. Exit 0 done, 2
    refused (the reason on stderr; nothing written).
    """
    if action == "show":
        print(show_ranges(root, asset, settings, now, side))
        return 0
    before = active_rule(root, settings)
    if action == "reset" and side is None:
        _, after = change(root, settings, None, now)
        print(f"wall ranges: back to the env widths: {after.widths.text()}")
        print("the walls recorder uses them from its next minute")
        return 0
    if action == "reset":
        given = asdict(env_widths(settings))
    widths = before.widths.with_values(side, **given)
    try:
        _, after = change(root, settings, widths, now)
    except ValueError as error:
        print(f"adl-walls ranges {action}: refused, nothing written: {error}", file=sys.stderr)
        return 2
    print(f"wall ranges: {before.widths.text()} ({before.source}) -> {after.widths.text()} (file)")
    print(f"written to {settings_path(root)}; the walls recorder uses them from its next minute")
    return 0


def show_ranges(
    root: Path, asset: str, settings: RangeSettings, now: datetime, only: RangeSide | None = None
) -> str:
    """The active widths and their source, and today's day type and ranges (one side's: `only`).

    Today's ranges are the latest wall row's walls with the active half-width of their side: what
    the next minute's row will hold if the walls stay. Stored rows keep the width they used.
    """
    rule = active_rule(root, settings)
    widths = rule.widths
    if only is not None:
        lines = [f"wall ranges, {only}: {widths.of(only).text()}"]
    else:
        lines = [f"wall ranges: {widths.text()}"]
    if rule.source == "file":
        changed_at, by = file_meta(root)
        when = f", changed {changed_at} by {by or '?'}" if changed_at else ""
        lines.append(f"source: file {settings_path(root)}{when}")
    else:
        lines.append("source: env (ADL_WALL_HALF_WIDTH_PCT_*, else the defaults)")
    if rule.problem:
        lines.append(f"file ignored: {rule.problem}")
    today = now.astimezone(UTC).date()
    sides = SIDES if only is None else (only,)
    width = {s: half_width_pct(today, rule.for_side(s)) for s in SIDES}
    kind = day_type(today, rule.holidays)
    if only is None and width["call"] == width["put"]:
        lines.append(f"today {today} (UTC): {kind} day, ± {width['call']:.2f} %")
    else:
        each = ", ".join(f"{s} ± {width[s]:.2f} %" for s in sides)
        lines.append(f"today {today} (UTC): {kind} day, {each}")
    rows = WallStore(root).read(asset, today)
    latest = rows[-1] if rows else None
    walls: list[tuple[RangeSide, float | None]] = (
        [] if latest is None else [("call", latest.call_wall), ("put", latest.put_wall)]
    )
    for name, wall in walls:
        if wall is not None and name in sides:
            low, high = wall_range(wall, width[name])
            lines.append(f"  {name} wall {wall:,.1f}: {low:,.1f} - {high:,.1f}")
    if latest is None:
        lines.append(f"  no {asset} wall row today yet")
    return "\n".join(lines)


def once(get: Get) -> Get:
    """`get` with each URL fetched once: one minute's walls, 1DTE walls and sigma share a
    response. A failed fetch is not kept, so the next caller tries again."""
    seen: dict[str, Mapping[str, Any]] = {}

    def cached(url: str) -> Mapping[str, Any]:
        if url not in seen:
            seen[url] = get(url)
        return seen[url]

    return cached


def record_walls(
    store: WallStore,
    asset: str,
    rule: RangeSettings | RuntimeRanges,
    get: Get = http_get,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    ticks: int | None = None,
    sigmas: SigmaStore | None = None,
    candles: CandleStore | None = None,
    dte1: WallStore | None = None,
) -> None:
    """Once a minute, store one row; `ticks` limits the loop (tests), None runs until stopped.

    A failed fetch is logged and the minute is skipped: a recorder that dies at 03:00 leaves a
    day-long hole, one that skips a minute leaves a minute. With `sigmas`, the day's sigma is also
    recorded once a day (`record_sigma`), apart from the walls: one failing never stops the other.
    It is tried on every start and each minute until the day is settled, so a restart after the
    grace window records a late sigma (#119); `candles` is where the day's open is looked up first.

    With `RuntimeRanges` as the `rule`, the half-widths are reread every minute (#139): a change
    the owner makes applies from the next minute's row, with no restart.

    Beside today's walls each row carries the stable walls in shadow (#249, `StableShadow`: the
    `strong` and `safe` rules fed every strike of the chain). Their rankers live in this loop's
    memory only: after a restart they start fresh and take each side's leader at once.

    With `dte1` (PRD v3.50), the 1DTE walls are stored there too, from the same response: each
    minute's fetches go through `once`, so the chain is requested once. No stable walls for them.
    """
    stable = StableShadow()
    done = 0
    sigma_day: date | None = None  # the day whose sigma is settled (recorded, or known to be none)
    while ticks is None or done < ticks:
        now = clock().replace(second=0, microsecond=0)
        minute_get = once(get)
        minute_rule: RangeSettings | PerSide = DEFAULT_RANGE_RULE
        try:
            minute_rule = rule.current() if isinstance(rule, RuntimeRanges) else rule
            store.append(snapshot(asset, now, minute_get, minute_rule, stable))
        except Exception:
            logging.exception("walls %s %s: fetch failed, trying again next minute", asset, now)
        if dte1 is not None:
            try:
                dte1.append(snapshot(asset, now, minute_get, minute_rule, dte=1))
            except Exception:
                logging.exception("1DTE walls %s %s: not stored this minute", asset, now)
        if sigmas is not None and sigma_day != now.date():
            try:
                if record_sigma(sigmas, asset, now, minute_get, candles):
                    sigma_day = now.date()
            except Exception:
                logging.exception("sigma %s %s: fetch failed, trying again next minute", asset, now)
        done += 1
        if ticks is None or done < ticks:
            sleep(WALL_PERIOD_S - clock().second)


def record_sigma(
    store: SigmaStore, asset: str, now: datetime, get: Get, candles: CandleStore | None = None
) -> bool:
    """Record the day's sigma at `now` if it has none; True when the day is settled.

    Within `SIGMA_GRACE` of 00:00 UTC it is taken on time (the price now is the open); a failed
    fetch is raised so the caller retries the next minute, and a chain with no IV is tried again
    until the grace window ends. After it, a late sigma (#119): the exact open from the candle
    store or Deribit, the IV now, marked `late`. A recorded sigma is never rewritten.
    """
    day = now.date()
    if store.read(asset, day) is not None:
        return True
    if now - midnight_of(day) < SIGMA_GRACE:
        row, reason = sigma_at(asset, now, get)
        if row is None:
            logging.warning("sigma %s %s: no sigma at %s: %s", asset, day, now, reason)
            return False
    else:
        logging.warning("sigma %s %s: none taken at 00:00 UTC; recording a late one", asset, day)
        row, reason = _late_sigma(asset, now, get, candles)
        if row is None:
            logging.warning("sigma %s %s: no day sigma: %s", asset, day, reason)
            return True
    store.write(row)
    logging.info(
        "sigma %s %s: open %.2f, IV %.4f at %s%s, 1 sd %.2f",
        asset,
        day,
        row.open,
        row.iv,
        row.iv_at,
        " (late)" if row.late else "",
        row.sd,
    )
    return True


def _late_sigma(
    asset: str, now: datetime, get: Get, candles: CandleStore | None
) -> tuple[SigmaRow | None, str | None]:
    """The late sigma: the open from the candle store's first 30 s candle, else from Deribit."""
    day = now.date()
    midnight = midnight_of(day)
    found = None
    if candles is not None:
        bars = candles.read(f"{asset}-PERPETUAL", THIRTY_S, midnight, midnight + OPEN_WINDOW)
        found = candle_open(bars, day)
    if found is None:
        found = exchange_open(asset, day, get)
    if found is None:
        return None, NO_OPEN
    return late_sigma_at(asset, day, found, now, get)


FLUSH_EVERY = timedelta(minutes=1)
RECENT_ROWS = 120
"""The last 2 minutes of rows, rewritten every second for the bot (#109): the flow
confirmation reads the 30 s before a close the moment it closes."""
Stream = Callable[[], AsyncGenerator[tuple[str, Any], None]]
TradeHistory = Callable[[], Iterable[Trade]]
"""The day's trades before the stream (blocking: REST pages), read in a thread (#412)."""
OVERLAP_MARGIN = timedelta(minutes=1)
"""History trades this long before the stream started are kept by sequence to take out the
overlap with the stream: far more than the stream's 100 ms batches can lag."""


def flow_main(argv: list[str] | None = None) -> int:
    """`adl-flow`: the flow of the bot's asset (`ADL_ASSET`), on its perpetual."""
    parser = argparse.ArgumentParser(prog="adl-flow", description="Record the flow features.")
    parser.add_argument("command", choices=["record", "age"])
    parser.add_argument("--root", default="data", help="where Parquet files go (gitignored)")
    parser.add_argument(
        "--no-warm-up",
        action="store_true",
        help="skip reading today's trades history first (the CVD then starts at launch)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    instrument = f"{Settings().asset}-PERPETUAL"
    store = FlowStore(Path(args.root))
    if args.command == "age":
        age = store.age(instrument, datetime.now(UTC))
        print(f"{instrument} flow: " + ("never recorded" if age is None else f"{age} old"))
        return 0 if age is not None and age <= timedelta(seconds=1) else 1
    history: TradeHistory | None = None
    if not args.no_warm_up:
        midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

        def history() -> Iterable[Trade]:
            return history_until_now(DeribitPublic(), instrument, midnight)

    channels = [trades_channel(instrument), book_channel(instrument)]
    with contextlib.suppress(KeyboardInterrupt):  # Ctrl-C: the last rows are flushed first
        asyncio.run(record_flow(store, instrument, lambda: live_messages(channels), history))
    return 0


def history_until_now(
    api: DeribitPublic,
    instrument: str,
    start: datetime,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    close_enough: timedelta = timedelta(seconds=5),
) -> Iterator[Trade]:
    """Trades from `start` until the history has caught up with the clock.

    Reading a late day takes minutes, and trades keep happening meanwhile: each pass reads from
    where the last one ended, until a pass covers less than `close_enough`. What the stream then
    repeats is skipped by trade sequence; what falls between (about a second) is missing from
    the CVD.
    """
    since = start
    while True:
        until = clock()
        yield from api.trades(instrument, since, until)
        if until - since < close_enough:
            return
        since = until


async def record_flow(
    store: FlowStore,
    instrument: str,
    stream: Stream,
    history: TradeHistory | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    flush_every: timedelta = FLUSH_EVERY,
    sleep: Sleep = asyncio.sleep,
) -> FlowEngine:
    """Live: raw messages and a feature row every second, for one instrument.

    - Every message is kept raw, so the features can be recomputed later (`flow.replay`).
    - A row is closed every second by the clock, even with no message, and `latest.json` is
      rewritten with its end.
    - Every 250 ms (`CONFIRM_EVERY`) `latest.json` also gets `confirmed`: up to when the recorder
      is up to date with the exchange (`flow.confirmation`, the newest message's exchange time).
      C10's age counts from it (PRD v3.47), so the one-second step of the rows no longer reads
      as a delay; a lost connection, a book gap or the recorder behind still goes stale within
      C10's limit (1.5 s).
    - Rows and raw messages are written to Parquet once a minute; a crash loses at most that.
      The last 2 minutes of rows are also rewritten every second (`recent.parquet`, #109).
    - A book sequence gap (a missed change) drops the connection and subscribes again, since
      only a new snapshot can repair the book; the seconds in between are marked `book_ok` False.
    - Live at once (#412): the day's `history` (the CVD since 00:00 UTC, the last hour's trade
      sizes) is read in a thread while the live seconds are already closed. Until it is in, the
      rows' CVD and large prints are None. Replaying it first held the first live second back
      about 6.5 minutes after every restart. Both durations are logged.
    Returns the engine when the stream ends (tests; live, it never does). `sleep` is the
    ticker's and the confirmation's wait (a test passes one that only yields).
    """
    started = clock()
    engine = FlowEngine(warming=history is not None)
    raw: list[RawMessage] = []
    rows: list[FlowRow] = []
    recent: deque[FlowRow] = deque(maxlen=RECENT_ROWS)
    last_flush = clock()

    def flush() -> None:
        if raw:
            store.write_raw(instrument, raw)
            raw.clear()
        if rows:
            store.write_features(instrument, rows)
            rows.clear()

    first_live = True
    last_end: datetime | None = None
    confirmed: datetime | None = None

    def confirm() -> None:
        """Write a newer confirmation, if the recorder is up to date (C10, PRD v3.47)."""
        nonlocal confirmed
        found = confirmation(engine.newest_event, last_end, engine.book_ok, clock())
        if last_end is None or found is None or (confirmed is not None and found <= confirmed):
            return
        confirmed = found
        store.write_latest(instrument, last_end, confirmed)

    def tick() -> None:
        nonlocal last_flush, first_live, last_end
        now = clock()
        closed = engine.close(now)
        if closed and first_live:
            first_live = False
            logging.info(
                "%s: first live second after %.1f s", instrument, (now - started).total_seconds()
            )
        if closed:
            rows.extend(closed)
            recent.extend(closed)
            store.write_recent(instrument, list(recent))  # before latest.json: the bot reads
            last_end = closed[-1].end  # the age, then the rows
            store.write_latest(instrument, last_end, confirmed)
            confirm()
        if now - last_flush >= flush_every:
            flush()
            last_flush = now

    async def every_second() -> None:
        while True:
            await sleep(1 - clock().microsecond / 1_000_000)
            tick()

    async def confirm_often() -> None:
        while True:
            await sleep(CONFIRM_EVERY.total_seconds())
            confirm()

    ticker = asyncio.create_task(every_second())
    confirmer = asyncio.create_task(confirm_often())
    warming: asyncio.Task[None] | None = None
    if history is not None:
        warming = asyncio.create_task(_warm_up(engine, instrument, history, started, clock))
    try:
        while await _consume(stream, engine, raw, clock):
            logging.warning("%s: book sequence gap; subscribing again for a snapshot", instrument)
    finally:
        ticker.cancel()
        confirmer.cancel()
        if warming is not None:
            warming.cancel()
        tick()
        flush()
    return engine


async def _warm_up(
    engine: FlowEngine,
    instrument: str,
    history: TradeHistory,
    started: datetime,
    clock: Callable[[], datetime],
) -> None:
    """Read the day's history in a thread, then hand it to the engine on the loop (#412).

    The engine is only touched here, on the event loop, never from the thread. A failure is
    logged and the history fields stay None (never guessed): the live fields are unaffected.
    """
    try:
        built = await asyncio.to_thread(lambda: build_history(history(), started - OVERLAP_MARGIN))
        engine.apply_history(built)
    except Exception:
        logging.exception("%s warm-up failed: the CVD and large prints stay empty", instrument)
        return
    logging.info(
        "%s warm-up done: %d trades in %.1f s; the CVD and large prints are live",
        instrument,
        built.trades,
        (clock() - started).total_seconds(),
    )


async def _consume(
    stream: Stream, engine: FlowEngine, raw: list[RawMessage], clock: Callable[[], datetime]
) -> bool:
    """Feed the stream to the engine; True when it stopped on a book gap (reconnect)."""
    async with contextlib.aclosing(stream()) as messages:
        async for channel, data in messages:
            raw.append(RawMessage(clock(), channel, json.dumps(data, separators=(",", ":"))))
            for event in parse_message(channel, data):
                if isinstance(event, Trade):
                    engine.add_trade(event)
                    continue
                was_ok = engine.book_ok
                engine.add_book(event)
                if was_ok and not engine.book_ok:
                    return True
    return False


def _day(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="adl-candles", description=__doc__.splitlines()[0])
    parser.add_argument("--root", default="data", help="where Parquet files go (gitignored)")
    sub = parser.add_subparsers(dest="command", required=True)
    retain_cmd = sub.add_parser(
        "retain", help="roll candles and walls up by age and delete past 2 years"
    )
    retain_cmd.add_argument("--dry-run", action="store_true", help="print the plan, change nothing")
    for name in ("backfill", "check", "record", "age"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--instrument", default="BTC-PERPETUAL")
        if name == "age":
            cmd.add_argument("--max-age", type=float, help="seconds still healthy (120)")
        if name == "backfill":
            cmd.add_argument("--start", required=True, help="UTC day, e.g. 2026-12-16")
            cmd.add_argument("--end", required=True, help="UTC day, exclusive")
        if name == "check":
            cmd.add_argument("--hours", type=int, default=1)
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
