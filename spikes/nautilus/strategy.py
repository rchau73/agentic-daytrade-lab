"""The spike's strategy: just enough of the playbook's order mechanics to test the engine.

It is NOT the playbook (E4, out of scope): no 5-minute decision, no flow, one tranche. It exists to
exercise the four points of #12 with one class that the backtest and the live node both run:

1. it reads 30-second bars Nautilus builds from trades;
2. it reads the walls as custom data and refuses to act on walls older than 2 minutes (C10);
3. after a 30-second close lower than the one before, it places a buy stop-limit one tick above
   that candle's high; once filled, it places a reduce-only sell stop at the lower of the candle's
   low and the bottom of the put range (PRD playbook, initial stop, Q4);
4. nothing in it knows whether it runs in a backtest or live.
"""

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType, DataType
from nautilus_trader.model.enums import OrderSide, TimeInForce, TriggerType
from nautilus_trader.model.events import OrderFilled
from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Price
from nautilus_trader.trading.strategy import Strategy

from spikes.nautilus.model import NANOS, WALLS_CLIENT, WallData
from spikes.nautilus.rules import WALLS_MAX_AGE, entry_prices, initial_stop, wants_entry

WALLS_MAX_AGE_NS = int(WALLS_MAX_AGE.total_seconds()) * NANOS
"""C10: no entry on walls older than 2 minutes."""


class WallStopConfig(StrategyConfig, frozen=True):
    instrument_id: InstrumentId
    bar_type: BarType
    quantity: int = 100  # USD contracts, multiples of 10
    limit_offset_ticks: int = 4
    """How far above the trigger the stop-limit may fill: the slippage it accepts."""
    max_entries: int = 1


class WallStopStrategy(Strategy):
    def __init__(self, config: WallStopConfig) -> None:
        super().__init__(config)
        self.instrument: Instrument | None = None
        self.walls: WallData | None = None
        self.previous: Bar | None = None
        self.signal: Bar | None = None
        self.entry_id: ClientOrderId | None = None
        self.stop_id: ClientOrderId | None = None
        self.entries = 0
        self.bars: list[Bar] = []
        """Every 30 s bar received: the spike compares them with the lab's own candles."""
        self.walls_seen = 0
        self.notes: list[str] = []
        """What it decided and why, in order: the tests and the ADR's logs read these."""

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.config.instrument_id)
        if self.instrument is None:
            self.log.error(f"no instrument {self.config.instrument_id}")
            self.stop()
            return
        self.subscribe_bars(self.config.bar_type)
        self.subscribe_data(DataType(WallData), client_id=WALLS_CLIENT)

    def on_data(self, data: object) -> None:
        if isinstance(data, WallData):
            self.walls = data
            self.walls_seen += 1
            self._note(
                f"walls spot {data.spot:.0f} put {data.put_low:.0f}-{data.put_high:.0f} "
                f"call {data.call_low:.0f}-{data.call_high:.0f} regime {data.regime}"
            )

    def on_bar(self, bar: Bar) -> None:
        self.bars.append(bar)
        self.log.info(f"30 s bar {bar}")
        previous, self.previous = self.previous, bar
        self._cancel_unfilled_entry()
        if previous is None or self.entries >= self.config.max_entries:
            return
        if not self.portfolio.is_flat(self.config.instrument_id):
            return
        if not wants_entry(float(previous.close), float(bar.close)):
            return
        if not self._walls_fresh(bar.ts_event):
            self._note(f"30 s close lower at {bar.close} but walls stale or missing: no entry")
            return
        self._place_entry(bar)

    def on_order_filled(self, event: OrderFilled) -> None:
        if event.client_order_id == self.entry_id and self.stop_id is None:
            entry = self.cache.order(event.client_order_id)
            if entry is not None and entry.is_closed:  # the last partial fill: protect it all
                self._place_stop()
        elif event.client_order_id == self.stop_id:
            self._note(f"stop filled at {event.last_px}")

    def _walls_fresh(self, now_ns: int) -> bool:
        walls = self.walls
        return walls is not None and walls.has_walls and now_ns - walls.ts_event <= WALLS_MAX_AGE_NS

    def _place_entry(self, bar: Bar) -> None:
        assert self.instrument is not None
        tick = self.instrument.price_increment
        up, at = entry_prices(float(bar.high), float(tick), self.config.limit_offset_ticks)
        trigger, limit = Price(up, tick.precision), Price(at, tick.precision)
        order = self.order_factory.stop_limit(
            instrument_id=self.config.instrument_id,
            order_side=OrderSide.BUY,
            quantity=self.instrument.make_qty(self.config.quantity),
            price=limit,
            trigger_price=trigger,
            trigger_type=TriggerType.LAST_PRICE,
            time_in_force=TimeInForce.GTC,
        )
        self.signal = bar
        self.entry_id = order.client_order_id
        self.entries += 1
        self.submit_order(order)
        self._note(f"buy stop-limit trigger {trigger} limit {limit} after close {bar.close}")

    def _place_stop(self) -> None:
        """Initial stop: the lower of the signal candle's low and the put range's bottom (Q4)."""
        assert self.instrument is not None and self.signal is not None and self.walls is not None
        tick = float(self.instrument.price_increment)
        level = initial_stop(float(self.signal.low), self.walls.put_low, tick)
        trigger = self.instrument.make_price(level)
        order = self.order_factory.stop_market(
            instrument_id=self.config.instrument_id,
            order_side=OrderSide.SELL,
            quantity=self.instrument.make_qty(self.config.quantity),
            trigger_price=trigger,
            trigger_type=TriggerType.LAST_PRICE,
            reduce_only=True,
        )
        self.stop_id = order.client_order_id
        self.submit_order(order)
        self._note(f"entry filled; reduce-only sell stop at {trigger}")

    def _cancel_unfilled_entry(self) -> None:
        """A buy-stop lives for one candle: the next close decides again."""
        if self.entry_id is None:
            return
        order = self.cache.order(self.entry_id)
        if order is not None and order.is_open and order.filled_qty == 0:
            self.cancel_order(order)
            self.entry_id = None
            self.entries -= 1
            self._note("entry not triggered within one candle: cancelled")

    def _note(self, text: str) -> None:
        self.notes.append(text)
        self.log.info(text)

    def on_stop(self) -> None:
        """A spike leaves nothing behind: on testnet a stopped run must not keep a position."""
        self.cancel_all_orders(self.config.instrument_id)
        self.close_all_positions(self.config.instrument_id)
