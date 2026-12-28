"""`adl-guard` (#124): is it safe to load this machine now? Exit 0 quiet, 1 busy, reasons printed.

A redeploy restarts the recorders the bot reads, and a heavy job (the coding benchmark, an image
build) can slow the host until the stack stops answering. Neither may happen while it matters:

- **busy** when the last price is within one range width of any ranked wall range (ranks 1-3 a
  side, all traded since #164): inside the range, or within its half-width either side of it
  (call 45,272.5-45,727.5, half-width 227.5: busy from 45,045 to 45,955);
- **busy** while the bot has an order request in flight (`health/<ASSET>-orders.json`, at most
  `IN_FLIGHT_MAX_AGE_S` old): sent and not yet answered (#393);
- **not busy for a trade open** (#393, decision 2026-12-28 "the exchange is the truth": deploys
  may restart with a trade open, the crash tests pass): it is named in the quiet line, "a
  restart resumes it";
- **busy** when the data is stale or missing: then it cannot tell;
- otherwise **quiet**.

    adl-guard --root /app/data --journal-root /app/bot   # in the stack, on the monitor's mounts

It only reads the stores: the 30-second candles (the last close is the price), the newest wall
row and the bot's journal. `scripts/deploy.sh guard` runs it in the stack; `deploy.sh up` and
`scripts/bench-night.sh` ask it before they load the machine.
"""

import argparse
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.bot.journal import BotJournal, default_roots, read_open_trade
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.trading.playbook import ranked_walls

THIRTY_S = timedelta(seconds=30)
QUIET, BUSY = 0, 1


@dataclass(frozen=True)
class Verdict:
    busy: list[str]
    quiet: list[str]

    @property
    def code(self) -> int:
        return BUSY if self.busy else QUIET

    def lines(self) -> list[str]:
        if self.busy:
            also = [f"also: {'; '.join(self.quiet)}"] if self.quiet else []
            return [f"busy: {reason}" for reason in self.busy] + also
        return [f"quiet: {'; '.join(self.quiet)}"]


def wall_reasons(price: float, row: WallRow) -> tuple[list[str], list[str]]:
    """(busy, quiet) reasons for the price against every ranked call and put range (#164).

    Busy names each range the price is at ("inside the call range 47,952.0-48,048.0 (Call 3)");
    quiet names, per side, the distance to the nearest range's guard band.
    """
    busy: list[str] = []
    quiet: list[str] = []
    for side in ("call", "put"):
        walls = ranked_walls(row, side)
        if not walls:
            quiet.append(f"no {side} wall")
            continue
        gaps: list[tuple[float, str]] = []
        for wall in walls:
            low, high = wall.bounds
            half = (high - low) / 2
            name = f"{side.capitalize()} {wall.rank}"
            shown = f"the {side} range {low:,.1f}-{high:,.1f} ({name})"
            if low <= price <= high:
                busy.append(f"price {price:,.1f} inside {shown}")
            elif low - half <= price <= high + half:
                busy.append(f"price {price:,.1f} within one range width of {shown}")
            else:
                gap = low - half - price if price < low else price - (high + half)
                gaps.append((gap, name))
        if gaps and len(gaps) == len(walls):
            gap, name = min(gaps)
            quiet.append(f"{gap:,.0f} from the {side} range's guard band ({name}, the nearest)")
    return busy, quiet


def check(root: Path, journal_root: Path, asset: str, now: datetime) -> Verdict:
    busy: list[str] = []
    quiet: list[str] = []
    instrument = f"{asset}-PERPETUAL"

    # The price: the last closed 30-second candle, if fresh.
    last_end = health.candles_last_end(root, instrument, now)
    price: float | None = None
    if last_end is None:
        busy.append(f"data stale: no {instrument} candles (cannot tell)")
    elif (now - last_end).total_seconds() > health.MAX_AGE_S["candles"]:
        age = (now - last_end).total_seconds()
        busy.append(f"data stale: the last {instrument} candle is {age:.0f} s old (cannot tell)")
    else:
        candles = CandleStore(root).read(instrument, THIRTY_S, last_end - 2 * THIRTY_S, last_end)
        price = candles[-1].close if candles else None
        if price is None:
            busy.append(f"data stale: no {instrument} price (cannot tell)")

    # The walls: the newest row, if fresh and with walls.
    row = newest_wall_row(root, asset, now)
    if row is None:
        busy.append(f"data stale: no {asset} wall row (cannot tell)")
    elif (now - row.time).total_seconds() > health.MAX_AGE_S["walls"]:
        age = (now - row.time).total_seconds()
        busy.append(f"data stale: the last {asset} wall row is {age:.0f} s old (cannot tell)")
    elif row.reason:
        busy.append(f"no walls: {row.reason} (cannot tell)")
    elif price is not None:
        at_wall, away = wall_reasons(price, row)
        busy += at_wall
        quiet += away

    # The bot: an order request in flight holds a deploy (#393), a trade open does not: a restart
    # resumes it from the journal and the exchange. Read by the same function as `adl-bot
    # status` (#135), and named.
    try:
        flight = health.orders_in_flight(journal_root, asset)
    except (OSError, ValueError, KeyError) as error:
        flight = None
        busy.append(f"the bot's in-flight flag cannot be read ({error}): cannot tell")
    if flight is not None and flight[0] > 0:
        count, at = flight
        age = (now - at).total_seconds()
        if age <= health.IN_FLIGHT_MAX_AGE_S:
            busy.append(f"the bot has {count} order request(s) in flight (since {age:.0f} s)")
        else:
            quiet.append(f"an in-flight flag {age:.0f} s old: the bot stopped mid-request")
    report = read_open_trade(journal_root, asset, now)
    if report.trade is None:
        quiet.append(report.headline())
    else:
        quiet.append(f"the bot has {report.headline()}: a restart resumes it (#393)")
    manual = BotJournal(journal_root, asset).open_manual_trade(now)  # #269: the owner's
    if manual is not None:
        quiet.append(f"the owner has manual trade {manual} open: a restart resumes it (#393)")
    return Verdict(busy, quiet)


def newest_wall_row(root: Path, asset: str, now: datetime) -> WallRow | None:
    """The newest 1-minute wall row at or before `now`: today's, else yesterday's."""
    store = WallStore(root)
    today = now.astimezone(UTC).date()
    for day in (today, today - timedelta(days=1)):
        rows = [r for r in store.read(asset, day) if r.time <= now]
        if rows:
            return rows[-1]
    return None


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adl-guard",
        description="Exit 0 quiet, 1 busy (a wall, an order in flight, stale data).",
    )
    data_root, journal_default = default_roots()
    parser.add_argument(
        "--root", default=data_root, help="the recorders' stores, read only (ADL_DATA_ROOT, data)"
    )
    parser.add_argument(
        "--journal-root",
        default=journal_default,
        help="the bot's journal, read only (ADL_JOURNAL_ROOT, else --root)",
    )
    parser.add_argument(
        "--asset", default=os.environ.get("ADL_ASSET", "BTC"), help="default: ADL_ASSET, else BTC"
    )
    args = parser.parse_args(argv)
    root = Path(args.root)
    journal_root = Path(args.journal_root) if args.journal_root else root
    verdict = check(root, journal_root, args.asset, now or datetime.now(UTC))
    for line in verdict.lines():
        print(line)
    return verdict.code


if __name__ == "__main__":
    raise SystemExit(main())
