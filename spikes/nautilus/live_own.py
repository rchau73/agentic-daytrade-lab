"""#12 point 3 again, through our own order client (#100) instead of Nautilus's Deribit adapter.

    .venv/bin/python -m spikes.nautilus.live_own --minutes 10

Trades 10 USD of BTC-PERPETUAL on Deribit **testnet**, on the bot's own sub-account: the key is
`DERIBIT_CLIENT_ID` / `DERIBIT_CLIENT_SECRET` with `DERIBIT_ENV=testnet`, read from the
environment or `.env` by `Settings` (never a flag, never logged). Any other environment is
refused before a connection is opened.

What runs:

- **The decisions** of `WallStopStrategy` (`strategy.py`), through the same rule functions
  (`rules.py`): after a 30-second close lower than the one before, a buy stop-limit one tick above
  that candle's high (limit 4 ticks higher); an entry not triggered within one candle is
  cancelled at the next close; no entry on walls older than 2 minutes (C10); at most
  `--max-entries` entries (the strategy's `max_entries`, 1).
- **The protective stop** is the order client's: a reduce-only stop-market at the lower of the
  signal candle's low and the put range's bottom (Q4), placed as soon as ANY part of the entry
  fills and enlarged with each further fill (Nautilus's strategy waited for the whole fill).
- **The 30 s candles** come from testnet's public trades through the lab's own `build_candles`
  (off-book trades excluded), because a stop triggers on the book it rests in; **the walls**
  from mainnet's option chain each minute (`walls.snapshot`): testnet's open interest is not a
  market. NautilusTrader is not imported: the 30 s bars are the lab's, and the orders ours.

At the end (or Ctrl-C) it cancels its orders, closes its own position with a reduce-only market
order, and prints, per entry, whether every filled USD was covered by a resting stop.
Accept (#100) when the log shows, for each filled entry: `fill entry ... seen N ms after the
trade` (N < 1000) followed by `protective stop ... resting`, the summary says every entry was
protected, and no key value appears anywhere in the log.
"""

import argparse
import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.candles import Candle, Trade, bucket_start, build_candles
from agentic_daytrade_lab.data.deribit import TESTNET_WS, live_trades
from agentic_daytrade_lab.data.walls import WallRow, snapshot
from agentic_daytrade_lab.data.zero_dte import http_get
from agentic_daytrade_lab.execution.client import (
    DeribitError,
    DeribitOrderClient,
    StartupRefused,
    TradingHalted,
    order_client,
)
from agentic_daytrade_lab.execution.state import EntryRequest
from spikes.nautilus.rules import TICK, entry_prices, initial_stop, walls_fresh, wants_entry

log = logging.getLogger("spikes.nautilus.live_own")

INSTRUMENT = "BTC-PERPETUAL"
INTERVAL = timedelta(seconds=30)
SMALLEST = 10.0  # USD: BTC-PERPETUAL's minimum amount


class CandleCloser:
    """Trades in, closed 30 s candles out (the lab's `build_candles`, one bucket at a time)."""

    def __init__(self, interval: timedelta = INTERVAL, skip_first: bool = True) -> None:
        self.interval = interval
        self._skip = skip_first
        """The run starts mid-bucket: its first candle has only part of the trades."""
        self._bucket: datetime | None = None
        self._trades: list[Trade] = []

    def add(self, trade: Trade) -> list[Candle]:
        start = bucket_start(trade.time, self.interval)
        closed: list[Candle] = []
        if self._bucket is not None and start > self._bucket:
            closed = build_candles(self._trades, self.interval, now=start)
            self._trades = []
            if self._skip:
                closed, self._skip = [], False
        if self._bucket is None or start >= self._bucket:
            self._bucket = start
            self._trades.append(trade)
        return closed


@dataclass
class OwnWallStop:
    """`WallStopStrategy`'s decisions, with orders through the bot's own order client."""

    orders: DeribitOrderClient
    amount: float = SMALLEST
    limit_offset_ticks: int = 4
    max_entries: int = 1
    tick: float = TICK
    walls: WallRow | None = None
    previous: Candle | None = None
    entry_label: str | None = None
    entries: int = 0
    trade: int = 0
    sent: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def on_walls(self, row: WallRow) -> None:
        self.walls = row
        if row.put_low is not None and row.call_high is not None:
            self._note(
                f"walls spot {row.spot or 0:.0f} put {row.put_low:.0f}-{row.put_high or 0:.0f} "
                f"call {row.call_low or 0:.0f}-{row.call_high:.0f} regime {row.regime}"
            )

    async def on_candle(self, candle: Candle) -> None:
        log.info(
            "30 s candle %s O %g H %g L %g C %g, %d trades",
            f"{candle.start:%H:%M:%S}",
            candle.open,
            candle.high,
            candle.low,
            candle.close,
            candle.trades,
        )
        previous, self.previous = self.previous, candle
        await self._cancel_unfilled_entry()
        if previous is None or self.entries >= self.max_entries:
            return
        if self.orders.state.position != 0:
            return
        if not wants_entry(previous.close, candle.close):
            return
        walls = self.walls
        has_walls = walls is not None and walls.put_low is not None and walls.call_high is not None
        if not walls_fresh(walls.time if walls else None, has_walls, candle.end):
            self._note(f"30 s close lower at {candle.close} but walls stale or missing: no entry")
            return
        assert walls is not None and walls.put_low is not None
        await self._place_entry(candle, walls.put_low)

    async def _place_entry(self, candle: Candle, put_low: float) -> None:
        trigger, limit = entry_prices(candle.high, self.tick, self.limit_offset_ticks)
        stop = initial_stop(candle.low, put_low, self.tick)
        self.trade += 1
        request = EntryRequest(
            trade=self.trade,
            slice=1,
            direction="buy",
            amount=self.amount,
            price=limit,
            trigger_price=trigger,
            stop_price=stop,
        )
        try:
            entry = await self.orders.place_entry(request)
        except DeribitError as error:
            self._note(f"entry refused by Deribit ({error}): no entry this candle")
            return
        except TradingHalted as error:
            self._note(f"no entry: trading halted ({error})")
            return
        self.entry_label = entry.label
        self.entries += 1
        self.sent.append(entry.label)
        self._note(
            f"buy stop-limit trigger {trigger:g} limit {limit:g} after close {candle.close:g}; "
            f"stop on fill at {stop:g}"
        )

    async def _cancel_unfilled_entry(self) -> None:
        """A buy-stop lives for one candle: the next close decides again."""
        if self.entry_label is None:
            return
        entry = self.orders.state.entries[self.entry_label]
        if not entry.done and entry.filled == 0:
            await self.orders.cancel_entry(entry.label)
            self.entry_label = None
            self.entries -= 1
            self._note("entry not triggered within one candle: cancelled")

    async def stop(self) -> None:
        """A spike leaves nothing behind: cancel its orders, close its own position."""
        with contextlib.suppress(DeribitError, ConnectionError, TimeoutError):
            await self.orders.cancel_all()
        try:
            closed = await self.orders.close_position()
            if closed:
                self._note(f"position of {closed:g} USD closed at the end of the run")
        except (DeribitError, TradingHalted, ConnectionError, TimeoutError) as error:
            log.error("could not close the position: %s; close it in the testnet UI", error)

    def summary(self) -> list[str]:
        """One line per entry sent: filled, and whether a resting stop covered every fill."""
        lines = []
        state = self.orders.state
        for label in self.sent:
            entry = state.entries[label]
            stop = entry.stop
            if entry.filled == 0:
                lines.append(f"{label}: not filled ({entry.state})")
                continue
            covered = "NOT PROTECTED"
            if stop is not None and (stop.fired or stop.amount >= entry.filled):
                covered = (
                    f"protected by {stop.label} ({stop.amount:g} USD at {stop.trigger_price:g})"
                )
            lines.append(f"{label}: filled {entry.filled:g} USD, {covered}")
        return lines

    def _note(self, text: str) -> None:
        self.notes.append(text)
        log.info("%s", text)


async def walls_every_minute(
    strategy: OwnWallStop, asset: str = "BTC", get: Callable[..., object] = http_get
) -> None:
    """The current minute's walls now, then one row at the top of every minute (mainnet)."""
    loop = asyncio.get_running_loop()
    while True:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        try:
            row = await loop.run_in_executor(None, snapshot, asset, now, get)
            strategy.on_walls(row)
        except Exception as error:  # a missing minute, not a crash (as the recorder does)
            log.warning("walls %s: fetch failed (%s); next minute", f"{now:%H:%M}", error)
        wait = now + timedelta(minutes=1) - datetime.now(UTC)
        await asyncio.sleep(max(1.0, wait.total_seconds()))


async def candles_from_testnet(strategy: OwnWallStop) -> None:
    closer = CandleCloser()
    async for trade in live_trades(INSTRUMENT, url=TESTNET_WS):
        for candle in closer.add(trade):
            await strategy.on_candle(candle)


async def run(minutes: float, amount: float, max_entries: int) -> int:
    made = order_client(Settings(), INSTRUMENT)
    if isinstance(made, str):
        log.error("%s", made)
        return 2
    orders = made
    try:
        await orders.start()
    except StartupRefused as refused:
        log.error("not trading: %s", refused)
        return 3
    strategy = OwnWallStop(orders, amount=amount, max_entries=max_entries)
    feeds = [
        asyncio.create_task(walls_every_minute(strategy)),
        asyncio.create_task(candles_from_testnet(strategy)),
    ]
    try:
        done, _ = await asyncio.wait(feeds, timeout=minutes * 60)
        for task in done:
            task.result()  # a feed that died: raise its error
    finally:
        for task in feeds:
            task.cancel()
        await strategy.stop()
        lines = strategy.summary()
        log.info("summary: %d entries sent", len(lines))
        for line in lines:
            log.info("  %s", line)
        if any("NOT PROTECTED" in line for line in lines) or orders.halted:
            log.error("NOT every filled entry was protected, or trading halted: %s", orders.halted)
        elif any("filled" in line and "not filled" not in line for line in lines):
            log.info("every filled entry was protected by a resting reduce-only stop")
        await orders.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--amount", type=float, default=SMALLEST, help="USD per entry")
    parser.add_argument("--max-entries", type=int, default=1)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    # Never a frame dump: the auth message carries the key.
    logging.getLogger("websockets").setLevel(logging.WARNING)
    try:
        return asyncio.run(run(args.minutes, args.amount, args.max_entries))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
