"""The bot's orders, fills and protective stops as a pure state machine (#100).

No I/O and no clock: Deribit's order updates and trades go in (`on_order`, `on_trade`), and the
orders the bot must send come out as actions (`PlaceStop`, `EditStop`). The client in
`client.py` does the sending; the tests drive this module with recorded-shape messages.

Three rules carry the design:

- **Every order the bot sends has a label** (`adl-<run>-<trade>-<slice>`, its stop the same plus
  `-stop`). A triggered stop-limit comes back from Deribit as a NEW order with a new id and the
  same label (and `trigger_order_id` pointing at the stop-limit); the trades carry that new
  `order_id`. The label (or `trigger_order_id`) links the new id back to its entry. This is the
  link NautilusTrader 1.231 lost on testnet (#12), so its fills were never seen.
- **A fill is protected at once.** As soon as any part of an entry fills, a reduce-only
  stop-market for the filled amount is placed; more fills enlarge it (`private/edit`). A fill
  after the bot cancelled the entry is protected the same way.
- **An exit shrinks the stops it frees** (#108). A partial exit is one reduce-only market order
  whose amount is shared out over named slices (`register_exit`); as it fills, those slices'
  open amounts fall and their stops are resized to match, or cancelled at zero, so the resting
  stops always cover exactly what is still open.
- **Exits on touch rest as reduce-only limits** (#130), one per exit step, labelled
  `adl-<run>-<trade>-x<step>` (`rest_exit`): placed, or moved and resized with `private/edit`,
  or cancelled. Their fills shrink the slices and the stops as a market exit's do. A label that
  rests is edited, never placed again, and a restart links it back by its label.
- **The owner's manual trades** (#269, E9, C13) go through the same state under their own labels:
  an entry `adl-<run>-m<trade>-<n>`, its stop the same plus `-stop`, its target (a reduce-only
  limit resting like an exit on touch) the same plus `-tp`. They are the bot's own (`is_ours`):
  a fill is protected at once, the target's fill shrinks and cancels the stop, a restart adopts
  them. A manual entry may also be a market order (`EntryRequest.market`).
- **Anything the bot did not open halts it.** An order or a fill the bot cannot link to its own
  labels, a protective stop the exchange refused, or an exchange position that differs from the
  bot's own fills: `halted` says why, and no new entry is sent. At a start or a restart
  (#393, decision 2026-12-28: the exchange is the truth, the account is the bot's alone) a
  position the journal does not name becomes a bot trade (`Adoption.found`), and an order it
  does not name is adopted when it fits (`Adoption.aliases`, `adopt_exit`) or cancelled
  (`cancelled`): neither halts.
- **A stop halt ends when the stop rests again** (C7, PRD v3.33,
  `docs/product/decisions/2026-12-24-manual-size-3x.md`). The halt's cause is kept
  (`halt_cause`): a protective stop refused, rejected or unanswered is a `stop` halt, naming its
  stops (`halt_stops`); anything else (a foreign order or trade, a position mismatch, a reconnect)
  is `other`, and an `other` halt overrides a `stop` one. A stop halt lifts (`lift_stop_halt`) once
  the exchange lists each of its stops resting and its position matches the bot's fills; an
  `other` halt stays until a restart.
- **A restart takes over the open trade (#109).** The bot's journal names the entries and exits
  of its open trade (`Adoption`); `adopt` registers them under their own labels, the account's
  trades since the trade began are replayed through `on_trade` (fills, stops fired, exits), and
  `adopt_orders` links the resting orders, keeping each resting stop where the exchange has it.
  Anything the journal does not name still halts it.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

Direction = Literal["buy", "sell"]
LABEL_PREFIX = "adl-"
STOP_SUFFIX = "-stop"
CLOSE_SUFFIX = "close"
EXIT_TAG = "x"
MANUAL_TAG = "m"
"""A manual trade's tag in its labels (#269): `adl-<run>-m<trade>-<n>`."""
TARGET_SUFFIX = "-tp"
"""A manual slice's target (#269): its entry label plus this, a reduce-only limit."""
EPSILON = 1e-9

# Deribit's order_state values
OPEN_STATES = frozenset({"open", "untriggered"})
HaltCause = Literal["stop", "other"]
FINAL_STATES = frozenset({"filled", "cancelled", "rejected"})


def opposite(direction: Direction) -> Direction:
    return "sell" if direction == "buy" else "buy"


def signed(direction: str, amount: float) -> float:
    return amount if direction == "buy" else -amount


@dataclass(frozen=True)
class EntryRequest:
    """One entry slice: a buy/sell stop-limit (`trigger_price` set) or limit, and its stop.

    `price` is the limit price; `stop_price` is where the protective stop-market triggers once
    any part fills. Amounts are in USD for Deribit's inverse perpetual (multiples of 10).

    `manual`: the owner's slice from the monitor (#269): labelled `adl-<run>-m<trade>-<n>`.
    `market`: a market order (manual only); `price` is then the last price, a reference.
    """

    trade: int
    slice: int
    direction: Direction
    amount: float
    price: float
    stop_price: float
    trigger_price: float | None = None
    manual: bool = False
    market: bool = False

    @property
    def order_type(self) -> str:
        if self.market:
            return "market"
        return "limit" if self.trigger_price is None else "stop_limit"


@dataclass(frozen=True)
class PlaceStop:
    """Send a reduce-only stop-market (`private/buy` or `private/sell`)."""

    label: str
    direction: Direction
    amount: float
    trigger_price: float


@dataclass(frozen=True)
class EditStop:
    """Resize or move a resting stop (`private/edit`)."""

    order_id: str
    label: str
    amount: float
    trigger_price: float


@dataclass(frozen=True)
class CancelStop:
    """Cancel a resting stop whose slice an exit closed completely (`private/cancel`)."""

    order_id: str
    label: str


Action = PlaceStop | EditStop | CancelStop


@dataclass(frozen=True)
class PlaceExit:
    """Send a reduce-only limit exit (`private/buy` or `private/sell`, #130)."""

    label: str
    direction: Direction
    amount: float
    price: float


@dataclass(frozen=True)
class EditExit:
    """Move or resize a resting exit (`private/edit`). `amount` is the order's whole amount:
    what it already filled plus what should still rest."""

    order_id: str
    label: str
    amount: float
    price: float


ExitAction = PlaceExit | EditExit


@dataclass
class ExitOrder:
    """A reduce-only limit exit resting at a level (#130), as the exchange last reported it."""

    label: str
    direction: Direction
    amount: float  # the order's whole amount, as asked (placed or edited)
    price: float
    order_ids: list[str] = field(default_factory=list)
    order_states: dict[str, str] = field(default_factory=dict)
    filled_by_orders: dict[str, float] = field(default_factory=dict)
    cancel_sent: bool = False
    refused: bool = False

    @property
    def live_order_id(self) -> str | None:
        return self.order_ids[-1] if self.order_ids else None

    @property
    def state(self) -> str:
        if self.refused:
            return "rejected"
        if not self.order_ids:
            return "placing"
        return self.order_states.get(self.order_ids[-1], "placing")

    @property
    def filled(self) -> float:
        """What the live order has filled (its `filled_amount`)."""
        order_id = self.live_order_id
        return 0.0 if order_id is None else self.filled_by_orders.get(order_id, 0.0)

    @property
    def remaining(self) -> float:
        return max(self.amount - self.filled, 0.0)

    @property
    def resting(self) -> bool:
        return self.state in OPEN_STATES and not self.cancel_sent


@dataclass(frozen=True)
class Adoption:
    """The open trade the journal names, for the bot to take over after a restart (#109).

    `entries`: every entry order the journal says was sent, (label, request), with the stop the
    journal last gave it. `exits`: every exit order sent, (label, [(entry label, USD), ...]).
    `since_ms`: the account's trades are replayed from this time (the trade's start).
    """

    entries: tuple[tuple[str, EntryRequest], ...]
    exits: tuple[tuple[str, tuple[tuple[str, float], ...]], ...]
    since_ms: int
    found: tuple[tuple[str, float, float], ...] = ()
    """#393: (entry label, USD, average price) of a position found on the exchange that the
    journal did not name: filled before `since_ms`, so no replayed trade explains it."""
    aliases: tuple[tuple[str, str], ...] = ()
    """#393: (order id, the bot's label) of an order found on the exchange and adopted (a stop,
    an exit): its own label is not the bot's, its id links it."""


@dataclass(frozen=True)
class Reconciliation:
    """What a start, a resume or a reconnect read on the exchange and did about it (#393): the
    journal's `reconciled` part. `orders` are the open orders' labels (an order with none by
    its id); `fills` the account's trades replayed; `sent` the stops placed or changed to match
    ("place <label>", "edit <label>", "cancel <label>")."""

    position: float
    orders: tuple[str, ...] = ()
    fills: tuple[str, ...] = ()
    sent: tuple[str, ...] = ()

    def record(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "orders": list(self.orders),
            "fills": list(self.fills),
            "sent": list(self.sent),
        }


@dataclass(frozen=True)
class Found:
    """#393: what an account the journal names nothing of holds at start: the position (signed
    USD), its average price on the exchange (None: not given) and the open orders."""

    position: float
    average: float | None
    orders: tuple[Mapping[str, Any], ...]


def order_names(orders: Iterable[Mapping[str, Any]]) -> tuple[str, ...]:
    """The open orders as the journal names them: their label, else their id."""
    return tuple(str(o.get("label") or o.get("order_id")) for o in orders)


def action_names(actions: Iterable["Action"]) -> tuple[str, ...]:
    """What a reconciliation sent, one word and the stop's label each."""
    verbs = {"PlaceStop": "place", "EditStop": "edit", "CancelStop": "cancel"}
    return tuple(f"{verbs[type(a).__name__]} {a.label}" for a in actions)


@dataclass
class Stop:
    label: str
    direction: Direction
    trigger_price: float
    amount: float  # what the bot asked the exchange for (placed or edited)
    order_ids: list[str] = field(default_factory=list)
    order_states: dict[str, str] = field(default_factory=dict)
    filled_by_trades: float = 0.0
    filled_by_orders: dict[str, float] = field(default_factory=dict)
    exchange_trigger: float | None = None
    """The trigger price the exchange last reported for it."""
    fired: bool = False
    """Triggered or (partly) filled: it is closing the position, so it is never edited again."""
    refused: bool = False
    cancel_sent: bool = False
    """Its slice was closed by exits and the bot asked the exchange to cancel it."""

    @property
    def state(self) -> str:
        """placing (sent, no answer yet), then Deribit's order_state of its newest order."""
        if self.refused:
            return "rejected"
        if not self.order_ids:
            return "placing"
        return self.order_states.get(self.order_ids[-1], "placing")

    @property
    def filled(self) -> float:
        return max(self.filled_by_trades, sum(self.filled_by_orders.values()))

    @property
    def resting(self) -> bool:
        return not self.fired and self.state in OPEN_STATES


@dataclass
class Entry:
    request: EntryRequest
    label: str
    order_ids: list[str] = field(default_factory=list)
    """The entry's ids, oldest first: the stop-limit's, then the order its trigger created."""
    order_states: dict[str, str] = field(default_factory=dict)
    refused: bool = False
    filled_by_trades: float = 0.0
    filled_by_orders: dict[str, float] = field(default_factory=dict)
    cancel_requested: bool = False
    stop: Stop | None = None
    exited: float = 0.0
    """USD of this slice closed by the bot's exits (#108): its stop protects only the rest."""
    late: str | None = None
    """Why a stop-limit went out as a plain limit (#216): the price had already passed its
    trigger, within the slice's allowed slip. None: sent as asked."""
    gone: str | None = None
    """#398: why an adopted entry is closed though no order of it was ever seen: a restart
    found it neither resting nor filled (cancelled by the gate, replaced by the next slice, or
    never sent). Its state is then "cancelled", never "sending"."""
    found_price: float | None = None
    """#393: a position found on the exchange: its average price there (no fill of its own)."""

    @property
    def filled(self) -> float:
        """Filled amount: from the trades, or the orders' `filled_amount` if those came first."""
        return max(self.filled_by_trades, sum(self.filled_by_orders.values()))

    @property
    def open_amount(self) -> float:
        """What is still open of the slice: filled, less what the exits closed."""
        return max(self.filled - self.exited, 0.0)

    @property
    def state(self) -> str:
        """sending (no answer yet), then Deribit's order_state of its newest order."""
        if self.refused:
            return "rejected"
        if self.gone is not None and not self.order_ids:
            return "cancelled"
        if not self.order_ids:
            return "sending"
        return self.order_states.get(self.order_ids[-1], "sending")

    @property
    def live_order_id(self) -> str | None:
        """The id to cancel: the newest one (after a trigger, the order it created)."""
        return self.order_ids[-1] if self.order_ids else None

    @property
    def done(self) -> bool:
        return self.state in FINAL_STATES

    @property
    def protected(self) -> bool:
        """Nothing open, or a resting stop covers every open USD (or the stop already fired)."""
        if self.open_amount <= EPSILON:
            return True
        stop = self.stop
        if stop is None:
            return False
        if stop.fired:
            return True
        return stop.resting and stop.amount + EPSILON >= self.open_amount


@dataclass
class Fill:
    """A fill the bot linked to one of its orders; `latency_ms` is filled in by the client."""

    label: str
    kind: Literal["entry", "stop", "close"]
    order_id: str
    trade_id: str
    direction: str
    amount: float
    price: float
    timestamp_ms: int
    fee: float | None = None
    """The exchange's fee on this trade, in `fee_currency` (the coin on an inverse perpetual;
    negative: a rebate); None when the trade did not carry one (#215)."""
    fee_currency: str | None = None
    liquidity: str | None = None
    """Deribit's `liquidity`: "M" (maker) or "T" (taker); None when not given."""


class ExecutionState:
    """Everything the bot knows about its own orders on one instrument, in one run."""

    def __init__(self, instrument: str, run: str) -> None:
        self.instrument = instrument
        self.run = run
        self.entries: dict[str, Entry] = {}
        self._by_order: dict[str, str] = {}  # order id -> label (entry, stop or close)
        self._trades: set[str] = set()
        self.closes: dict[str, float] = {}  # close-order label -> filled (signed)
        self.exit_plans: dict[str, list[list[Any]]] = {}
        """Exit label -> [[entry label, USD still to take off it], ...], in the order given."""
        self.exit_orders: dict[str, ExitOrder] = {}
        """Resting exit label (`-x<step>`) -> its reduce-only limit (#130)."""
        self.halted: str | None = None
        self.halt_cause: HaltCause | None = None
        """Why `halted`: `stop` (a protective stop refused or dropped: it may lift, C7) or
        `other` (stays until a restart). None with `halted` set directly: `other`."""
        self.halt_stops: set[str] = set()
        """A stop halt's protective stop labels: each must rest again before it lifts."""
        self.fills: list[Fill] = []
        """Every fill linked to the bot's own orders, in arrival order (the run's log reads it)."""
        self.cancelled_unknown: set[str] = set()
        """#393: the ids of orders found on the exchange that the bot cancelled (they did not
        fit the position): their updates are not foreign any more."""

    # --- labels -------------------------------------------------------------------------------

    def entry_label(self, request: EntryRequest) -> str:
        trade = f"{MANUAL_TAG}{request.trade}" if request.manual else str(request.trade)
        return f"{LABEL_PREFIX}{self.run}-{trade}-{request.slice}"

    def target_label(self, entry_label: str) -> str:
        """A manual slice's target (#269): its entry label plus `-tp`."""
        return entry_label + TARGET_SUFFIX

    def is_manual_label(self, label: str | None) -> bool:
        """A manual trade's order (#269): its entry, its stop or its target."""
        if not self.is_ours(label):
            return False
        parts = str(label).removeprefix(f"{LABEL_PREFIX}{self.run}-").split("-")
        return len(parts) >= 2 and parts[0].startswith(MANUAL_TAG) and parts[0][1:].isdigit()

    def is_target_label(self, label: str) -> bool:
        return label.endswith(TARGET_SUFFIX) and self.is_manual_label(label)

    def close_label(self, n: int) -> str:
        return f"{LABEL_PREFIX}{self.run}-{CLOSE_SUFFIX}-{n}"

    def exit_label(self, trade: int, step: int) -> str:
        """A resting exit's label (#130): one per trade and exit step, reused as it moves."""
        return f"{LABEL_PREFIX}{self.run}-{trade}-{EXIT_TAG}{step}"

    def is_exit_label(self, label: str) -> bool:
        """A resting exit's label: the bot's `-x<step>` (#130), or a manual target `-tp` (#269)."""
        if self.is_target_label(label):
            return True
        tail = label.removeprefix(f"{LABEL_PREFIX}{self.run}-").rsplit("-", 1)[-1]
        return self.is_ours(label) and tail.startswith(EXIT_TAG) and tail[1:].isdigit()

    def is_ours(self, label: str | None) -> bool:
        return bool(label) and str(label).startswith(f"{LABEL_PREFIX}{self.run}-")

    def fill_price(self, label: str) -> float | None:
        """The entry's average fill price from its fills (USD-weighted harmonic: an inverse
        contract), or None before any fill is seen."""
        fills = [(f.amount, f.price) for f in self.fills if f.label == label]
        found = self.entries[label].found_price if label in self.entries else None
        if found is not None:  # #393: the exchange's average, then its fills since
            entry = self.entries[label]
            fills.insert(0, (entry.filled - sum(a for a, _ in fills), found))
            fills = [(a, p) for a, p in fills if a > EPSILON]
        usd = sum(a for a, _ in fills)
        return usd / sum(a / p for a, p in fills) if usd > EPSILON else None

    # --- what the bot does --------------------------------------------------------------------

    def register_entry(self, request: EntryRequest) -> Entry:
        """Called BEFORE the order is sent, so a fill racing the answer is still recognised."""
        label = self.entry_label(request)
        if label in self.entries:
            raise ValueError(f"{label}: an entry with this trade and slice already exists")
        if request.trigger_price is not None:
            if request.direction == "buy" and request.stop_price >= request.trigger_price:
                raise ValueError(f"{label}: a long's stop must be below its trigger")
            if request.direction == "sell" and request.stop_price <= request.trigger_price:
                raise ValueError(f"{label}: a short's stop must be above its trigger")
        entry = Entry(request=request, label=label)
        self.entries[label] = entry
        return entry

    def register_close(self) -> str:
        """A label for a reduce-only order that closes the bot's position (registered first)."""
        label = self.close_label(len(self.closes) + 1)
        self.closes[label] = 0.0
        return label

    def register_exit(self, allocations: Mapping[str, float]) -> tuple[str, Direction, float]:
        """A partial exit (#108): its label, side and amount, shared out over the given slices.

        Registered BEFORE the reduce-only order is sent. As it fills, each slice in turn (in the
        order given) loses up to its share, and its stop is resized to what stays open.
        """
        direction = self._exit_direction(allocations)
        label = self.register_close()
        self.exit_plans[label] = [[name, amount] for name, amount in allocations.items()]
        return label, direction, sum(allocations.values())

    def rest_exit(
        self, label: str, allocations: Mapping[str, float], price: float
    ) -> ExitAction | None:
        """A resting exit at `price` for the given slices' amounts (#130): what to send, if any.

        A label already resting is edited (moved or resized), never placed again; its plan is
        what is still to fill. Registered BEFORE the order is sent, as every exit.
        """
        if not self.is_exit_label(label):
            raise ValueError(f"{label} is not a resting exit label of run {self.run}")
        direction = self._exit_direction(allocations)
        amount = sum(allocations.values())
        order = self.exit_orders.get(label)
        if order is not None and order.state == "placing" and not order.refused:
            return None  # sent, no answer yet: the next plan sees it
        self.closes.setdefault(label, 0.0)
        self.exit_plans[label] = [[name, usd] for name, usd in allocations.items()]
        if order is not None and order.resting:
            order_id = order.live_order_id
            assert order_id is not None
            same_price = abs(order.price - price) <= EPSILON
            if same_price and abs(order.remaining - amount) <= EPSILON:
                return None
            # The record follows the exchange's answer (`on_order`), so a refused edit is
            # asked again by the next plan.
            return EditExit(order_id, label, order.filled + amount, price)
        self.exit_orders[label] = ExitOrder(label, direction, amount, price)
        return PlaceExit(label, direction, amount, price)

    def request_exit_cancel(self, label: str) -> str | None:
        """The order id to cancel for a resting exit, if it rests. Its late fills still count."""
        order = self.exit_orders.get(label)
        if order is None or not order.resting:
            return None
        order.cancel_sent = True
        return order.live_order_id

    def exit_failed(self, label: str) -> None:
        """The exchange refused a resting exit: nothing rests under its label."""
        order = self.exit_orders.get(label)
        if order is not None and not order.order_ids:
            order.refused = True

    @property
    def resting_exits(self) -> dict[str, ExitOrder]:
        """The exits resting on the exchange now, by label."""
        return {label: o for label, o in self.exit_orders.items() if o.resting}

    def _exit_direction(self, allocations: Mapping[str, float]) -> Direction:
        if not allocations:
            raise ValueError("an exit needs at least one slice")
        directions = set()
        for label, amount in allocations.items():
            entry = self.entries.get(label)
            if entry is None:
                raise ValueError(f"{label}: no such entry")
            if amount <= EPSILON or amount > entry.open_amount + EPSILON:
                raise ValueError(
                    f"{label}: cannot exit {amount:g} USD of {entry.open_amount:g} open"
                )
            directions.add(entry.request.direction)
        if len(directions) != 1:
            raise ValueError("an exit's slices must all be on the same side")
        return opposite(directions.pop())

    def adopt(self, adoption: Adoption) -> None:
        """Register the journal's entries and exits under their own labels (a restart, #109).

        Their fills come next, from the account's trades (`on_trade`), and their resting orders
        from `adopt_orders`. A label of another run is refused: the client runs under the run
        that opened the trade.
        """
        for label, request in adoption.entries:
            if not self.is_ours(label) or label.endswith(STOP_SUFFIX):
                raise ValueError(f"{label} is not an entry label of run {self.run}")
            self.entries.setdefault(label, Entry(request=request, label=label))
        for label, allocations in adoption.exits:
            if not self.is_ours(label):
                raise ValueError(f"{label} is not an exit label of run {self.run}")
            self.closes.setdefault(label, 0.0)
            self.exit_plans.setdefault(label, [[name, amount] for name, amount in allocations])
        for label, amount, price in adoption.found:
            entry = self.entries[label]
            entry.filled_by_trades = amount
            entry.found_price = price
        for order_id, label in adoption.aliases:
            self._by_order[order_id] = label
            base = label.removesuffix(STOP_SUFFIX)
            if label.endswith(STOP_SUFFIX) and base in self.entries:
                entry = self.entries[base]
                if entry.stop is None:  # linked by `adopt_orders`, its size and price from it
                    entry.stop = Stop(
                        label,
                        opposite(entry.request.direction),
                        entry.request.stop_price,
                        0.0,
                    )

    def knows(self, order: Mapping[str, Any]) -> bool:
        """The order is the bot's (#393): linked by its id, its label or its trigger's. One the
        journal does not name is not, though its label carries the run (a lost line)."""
        order_id = str(order.get("order_id"))
        if order_id in self._by_order or order.get("trigger_order_id") in self._by_order:
            return True
        label = order.get("label")
        if not self.is_ours(label):
            return False
        text = str(label)
        base = text.removesuffix(STOP_SUFFIX)
        return (
            text in self.entries
            or text in self.closes
            or (text.endswith(STOP_SUFFIX) and base in self.entries)
        )

    def adopt_exit(self, label: str) -> None:
        """#393: a resting exit of the open trade under its own label that the journal never
        named (its line lost): kept, its fill taken off the open slices, latest first."""
        self.closes.setdefault(label, 0.0)
        self.exit_plans.setdefault(label, [])

    def cancelled(self, order_id: str) -> None:
        """#393: an order found on the exchange and cancelled: its updates are not foreign."""
        self.cancelled_unknown.add(order_id)

    def adopt_orders(self, open_orders: Sequence[Mapping[str, Any]]) -> list[Action]:
        """Link the resting orders after a restart; the stop orders still needed (#109).

        A resting stop stays at the exchange's trigger price (a break-even move made before the
        restart is kept, never undone); only its size follows what is open. A slice with no
        resting stop for what is open gets one at the journal's stop. Anything not the bot's
        halts it, as `on_order` does.
        """
        for order in open_orders:
            # linked only: what it asks for is decided below, with the exchange's prices. A
            # protection here would mark a stop cancelled or moved that is never sent (#393)
            self._on_order(order, protect=False)
        actions: list[Action] = []
        for entry in self.entries.values():
            stop = entry.stop
            if stop is not None and stop.resting and stop.exchange_trigger is not None:
                stop.trigger_price = stop.exchange_trigger
            if stop is not None and stop.resting:
                actions += self._protect(entry)
            elif stop is None and entry.open_amount > EPSILON:
                actions += self._protect(entry)  # #393: a found position with no stop: placed
        asked = {a.label for a in actions}
        return actions + [a for a in self.retry_unplaced_stops() if a.label not in asked]

    def close_unseen(self, reason: str) -> list[str]:
        """After a restart's replay and linking (#398): every adopted entry with no order on the
        exchange and no fill is closed (`Entry.gone`), so none stays "sending" forever. Returns
        their labels, in order."""
        closed = []
        for entry in self.entries.values():
            if entry.order_ids or entry.refused or entry.gone is not None:
                continue
            if entry.filled > EPSILON:
                continue
            entry.gone = reason
            closed.append(entry.label)
        return closed

    def retry_unplaced_stops(self) -> list[Action]:
        """After a reconnect: a stop whose answer was lost and that no open order shows."""
        actions: list[Action] = []
        for entry in self.entries.values():
            stop = entry.stop
            if stop is not None and not stop.order_ids and not stop.refused:
                if entry.open_amount <= EPSILON:
                    continue
                stop.amount = max(stop.amount, entry.open_amount)
                actions.append(
                    PlaceStop(stop.label, stop.direction, stop.amount, stop.trigger_price)
                )
        return actions

    def missing_stop(self, label: str) -> bool:
        """The slice has USD open and its protective stop is not on the exchange: refused,
        rejected or cancelled, and not fired (C7). A stop still on its way is not missing."""
        entry = self.entries.get(label)
        if entry is None or entry.open_amount <= EPSILON:
            return False
        stop = entry.stop
        if stop is None:
            return False  # the fill's answer places it (`_protect`)
        if stop.fired or stop.resting:
            return False
        return stop.state != "placing"

    def replace_stop(self, label: str) -> PlaceStop | None:
        """A missing protective stop (`missing_stop`) asked again, for what is open now."""
        if not self.missing_stop(label):
            return None
        entry = self.entries[label]
        stop = entry.stop
        assert stop is not None
        stop.refused = False
        stop.cancel_sent = False
        stop.amount = entry.open_amount
        return PlaceStop(stop.label, stop.direction, stop.amount, stop.trigger_price)

    def request_cancel(self, label: str) -> str | None:
        """The order id to cancel, if any. The entry stays tracked: a late fill is protected."""
        entry = self.entries[label]
        entry.cancel_requested = True
        return None if entry.done else entry.live_order_id

    def movable_entry(self, label: str, trigger_price: float, stop_price: float) -> str | None:
        """The order id of a stop-limit entry that may still move (#129): resting untriggered,
        nothing filled, no cancel asked. Raises ValueError for a stop on the wrong side."""
        entry = self.entries[label]
        request = entry.request
        if request.direction == "buy" and stop_price >= trigger_price:
            raise ValueError(f"{label}: a long's stop must be below its trigger")
        if request.direction == "sell" and stop_price <= trigger_price:
            raise ValueError(f"{label}: a short's stop must be above its trigger")
        if (
            request.trigger_price is None
            or entry.cancel_requested
            or entry.filled > EPSILON
            or entry.state != "untriggered"
        ):
            return None
        return entry.live_order_id

    def movable_limit_entry(self, label: str) -> str | None:
        """The order id of a plain limit entry that may still move (#269, a manual one): resting,
        nothing filled, no cancel asked."""
        entry = self.entries[label]
        request = entry.request
        if (
            request.trigger_price is not None
            or request.market
            or entry.cancel_requested
            or entry.filled > EPSILON
            or entry.state != "open"
        ):
            return None
        return entry.live_order_id

    def entry_moved(self, label: str, trigger_price: float | None, price: float) -> None:
        """The exchange accepted the move: the entry's request follows it (a restart reads it)."""
        entry = self.entries[label]
        entry.request = replace(entry.request, price=price, trigger_price=trigger_price)

    def move_stop(self, label: str, trigger_price: float) -> list[Action]:
        """Move an entry's protective stop (e.g. to break-even). Placed later if none rests yet."""
        entry = self.entries[label]
        stop = entry.stop
        if stop is None:
            entry.request = _with_stop(entry.request, trigger_price)
            return []
        stop.trigger_price = trigger_price
        return self._protect(entry)  # placing: its answer re-checks against the new price

    def mark_gone(self, open_ids: set[str]) -> None:
        """After a cancel-all: every order the state thinks open but the exchange no longer lists
        is cancelled (a fill on it still arrives as a trade and is counted then)."""
        for entry in self.entries.values():
            for order_id in [i for i in entry.order_ids if i not in open_ids]:
                if entry.order_states.get(order_id) in OPEN_STATES:
                    entry.order_states[order_id] = "cancelled"
            stop = entry.stop
            if stop is not None:
                for order_id in [i for i in stop.order_ids if i not in open_ids]:
                    if stop.order_states.get(order_id) in OPEN_STATES:
                        stop.order_states[order_id] = "cancelled"
        for order in self.exit_orders.values():
            for order_id in [i for i in order.order_ids if i not in open_ids]:
                if order.order_states.get(order_id) in OPEN_STATES:
                    order.order_states[order_id] = "cancelled"

    def stop_failed(self, label: str, reason: str) -> None:
        """The exchange refused or never answered a protective stop: no new entries."""
        entry = self.entries.get(label.removesuffix(STOP_SUFFIX))
        if entry is not None and entry.stop is not None and not entry.stop.resting:
            entry.stop.refused = True
        self.halt(f"protective stop {label} failed: {reason}", stop=label)

    def forget_refused(self, label: str) -> None:
        """Drop an entry the exchange refused, nothing sent nor filled, so the same slice may
        go out again in another form (#216: a limit after a passed trigger)."""
        entry = self.entries.get(label)
        if entry is not None and entry.refused and not entry.order_ids:
            del self.entries[label]

    def entry_failed(self, label: str, reason: str) -> None:
        """The exchange refused the entry itself: nothing filled, nothing to protect."""
        entry = self.entries[label]
        if not entry.order_ids and entry.filled <= EPSILON:
            entry.refused = True

    def halt(self, reason: str, stop: str | None = None) -> None:
        """No new entry. `stop`: the protective stop whose refusal or loss halts (C7: the halt
        may lift when it rests again); else any other cause, which only a restart ends and which
        overrides a stop halt."""
        if stop is not None:
            if self.halted is None:
                self.halted, self.halt_cause = reason, "stop"
            if self.halt_cause == "stop":
                self.halt_stops.add(stop)
            return
        if self.halted is None or self.halt_cause == "stop":
            self.halted, self.halt_cause = reason, "other"
            self.halt_stops.clear()

    @property
    def stop_halt(self) -> bool:
        """Halted only by protective stops (C7): it may lift (`lift_stop_halt`)."""
        return self.halted is not None and self.halt_cause == "stop"

    def halt_stops_resting(self) -> bool:
        """Every stop of a stop halt rests by the bot's own view (or its slice is gone): worth
        asking the exchange."""
        return self.stop_halt and all(self._stop_resting(label) for label in self.halt_stops)

    def _stop_resting(self, label: str) -> bool:
        entry = self.entries.get(label.removesuffix(STOP_SUFFIX))
        return entry is not None and entry.stop is not None and entry.stop.resting

    def lift_stop_halt(
        self, open_orders: Iterable[Mapping[str, Any]], exchange_size: float
    ) -> str | None:
        """C7 (PRD v3.33): end a stop halt when the exchange, read back, lists every one of its
        stops resting and its position matches the bot's own fills. Returns the journal's line
        ("halt lifted: stop <label> resting, position matches"), or None while it stays. A
        mismatch turns it into an `other` halt (a restart ends it); an `other` halt never lifts."""
        if not self.stop_halt:
            return None
        mismatch = self.check_position(exchange_size)
        if mismatch is not None:
            self.halt(f"while a stop halt, {mismatch}")
            return None
        listed = {
            str(o.get("label")): o
            for o in open_orders
            if o.get("instrument_name", self.instrument) == self.instrument
        }
        for label in self.halt_stops:
            order = listed.get(label)
            if order is None or str(order.get("order_state", "")) not in OPEN_STATES:
                return None
            if not self._stop_resting(label):
                return None
        stops = ", ".join(sorted(self.halt_stops))
        self.halted, self.halt_cause = None, None
        self.halt_stops.clear()
        return f"halt lifted: stop {stops} resting, position matches"

    # --- what the exchange says ---------------------------------------------------------------

    def on_order(self, order: Mapping[str, Any]) -> list[Action]:
        """One order object: an answer to buy/sell/edit, or a `user.orders.*.raw` update."""
        return self._on_order(order, protect=True)

    def _on_order(self, order: Mapping[str, Any], protect: bool) -> list[Action]:
        """`on_order`; with `protect` False the order is only linked (a restart's adoption):
        its slice's stop is decided afterwards, from what the exchange holds."""
        if order.get("instrument_name", self.instrument) != self.instrument:
            return []
        order_id = str(order["order_id"])
        if order_id in self.cancelled_unknown:
            return []  # #393: found, did not fit, cancelled by the bot
        label = self._owner(order_id, order.get("label"), order.get("trigger_order_id"))
        if label is None:
            self.halt(
                f"order {order_id} ({order.get('order_type')}, label "
                f"{order.get('label') or 'none'}) was not opened by the bot"
            )
            return []
        self._by_order[order_id] = label
        state = str(order.get("order_state", ""))
        filled = float(order.get("filled_amount") or 0.0)
        if label in self.closes:
            if self.is_exit_label(label):
                self._exit_order_update(label, order_id, state, filled, order)
            return []
        entry = self.entries.get(label)
        if entry is not None:
            if order_id not in entry.order_ids:
                entry.order_ids.append(order_id)
            if state:
                entry.order_states[order_id] = state
            entry.filled_by_orders[order_id] = filled
            return self._protect(entry) if protect else []
        entry = self.entries[label.removesuffix(STOP_SUFFIX)]
        stop = entry.stop
        assert stop is not None
        if order_id not in stop.order_ids:
            stop.order_ids.append(order_id)
        if state:
            stop.order_states[order_id] = state
        if state == "triggered" or order.get("trigger_order_id") or filled > EPSILON:
            stop.fired = True
        if state in OPEN_STATES and not stop.fired:
            if order.get("amount") is not None:
                stop.amount = float(order["amount"])
            if order.get("trigger_price") is not None:
                stop.exchange_trigger = float(order["trigger_price"])
        stop.filled_by_orders[order_id] = filled
        if state == "rejected":
            self.halt(f"protective stop {stop.label} rejected by the exchange", stop=stop.label)
            return []
        return self._protect(entry) if protect else []

    def on_trade(self, trade: Mapping[str, Any]) -> list[Action]:
        """One of the account's own trades (`user.trades.*.raw`, or an order's answer)."""
        if trade.get("instrument_name", self.instrument) != self.instrument:
            return []
        trade_id = str(trade["trade_id"])
        if trade_id in self._trades:
            return []
        self._trades.add(trade_id)
        order_id = str(trade["order_id"])
        if order_id in self.cancelled_unknown:
            # #393: a fill racing the cancel of a found order: not the bot's, so the position
            # check (before each entry, after a reconnect) sees it and halts
            return []
        label = self._owner(order_id, trade.get("label"), None)
        amount = float(trade["amount"])
        direction = str(trade["direction"])
        if label is None:
            self.halt(
                f"trade {trade_id} ({direction} {amount:g}) on order {order_id} was not the bot's"
            )
            return []
        self._by_order[order_id] = label
        kind: Literal["entry", "stop", "close"] = (
            "close" if label in self.closes else "entry" if label in self.entries else "stop"
        )
        self.fills.append(
            Fill(
                label=label,
                kind=kind,
                order_id=order_id,
                trade_id=trade_id,
                direction=direction,
                amount=amount,
                price=float(trade["price"]),
                timestamp_ms=int(trade.get("timestamp", 0)),
                fee=_optional_float(trade.get("fee")),
                fee_currency=None
                if trade.get("fee_currency") is None
                else str(trade["fee_currency"]),
                liquidity=None if trade.get("liquidity") is None else str(trade["liquidity"]),
            )
        )
        if kind == "close":
            self.closes[label] += signed(direction, amount)
            return self._apply_exit(label, amount)
        if kind == "entry":
            entry = self.entries[label]
            if order_id not in entry.order_ids:
                entry.order_ids.append(order_id)
            entry.filled_by_trades += amount
            return self._protect(entry)
        stop = self.entries[label.removesuffix(STOP_SUFFIX)].stop
        assert stop is not None
        if order_id not in stop.order_ids:
            stop.order_ids.append(order_id)
        stop.filled_by_trades += amount
        stop.fired = True
        return []

    def _exit_order_update(
        self, label: str, order_id: str, state: str, filled: float, order: Mapping[str, Any]
    ) -> None:
        """A resting exit's order update: a restart's open order (#130) creates its record."""
        current = self.exit_orders.get(label)
        if current is None:
            direction = str(order.get("direction", "sell"))
            current = ExitOrder(
                label,
                "buy" if direction == "buy" else "sell",
                float(order.get("amount") or 0.0),
                float(order.get("price") or 0.0),
            )
            self.exit_orders[label] = current
        if order_id not in current.order_ids:
            current.order_ids.append(order_id)
            current.refused = False  # an answer lost on a dropped connection: it did rest
        if state:
            current.order_states[order_id] = state
        current.filled_by_orders[order_id] = filled
        if state in OPEN_STATES:
            if order.get("amount") is not None:
                current.amount = float(order["amount"])
            if order.get("price") is not None:
                current.price = float(order["price"])

    def _owner(self, order_id: str, label: Any, trigger_order_id: Any) -> str | None:
        """The label of the bot's order this id belongs to, or None (not the bot's)."""
        if order_id in self._by_order:
            return self._by_order[order_id]
        if trigger_order_id is not None and str(trigger_order_id) in self._by_order:
            return self._by_order[str(trigger_order_id)]  # the order a triggered stop created
        if not self.is_ours(label):
            return None
        text = str(label)
        if text in self.entries or text in self.closes:
            return text
        base = text.removesuffix(STOP_SUFFIX)
        if text.endswith(STOP_SUFFIX) and base in self.entries and self.entries[base].stop:
            return text
        if CLOSE_SUFFIX in text.removeprefix(f"{LABEL_PREFIX}{self.run}-"):
            self.closes.setdefault(text, 0.0)
            return text
        return None

    def _apply_exit(self, label: str, amount: float) -> list[Action]:
        """An exit's fill takes its amount off the planned slices, and their stops follow."""
        actions: list[Action] = []
        for share in self.exit_plans.get(label, []):
            if amount <= EPSILON:
                break
            take = min(amount, share[1])
            if take <= EPSILON:
                continue
            share[1] -= take
            amount -= take
            entry = self.entries[share[0]]
            entry.exited += take
            actions += self._protect(entry)
        # More than planned (a resting exit's plan is what is still to fill, and a restart
        # replays its earlier fills too): the rest comes off the other open slices, latest first.
        for entry in reversed(list(self.entries.values())):
            if amount <= EPSILON:
                break
            take = min(amount, entry.open_amount)
            if take <= EPSILON:
                continue
            amount -= take
            entry.exited += take
            actions += self._protect(entry)
        return actions

    def _protect(self, entry: Entry) -> list[Action]:
        """The protective stop for what is open: place it, enlarge it, or shrink it after exits."""
        open_amount = entry.open_amount
        stop = entry.stop
        request = entry.request
        if stop is None:
            if open_amount <= EPSILON:
                return []
            entry.stop = Stop(
                label=entry.label + STOP_SUFFIX,
                direction=opposite(request.direction),
                trigger_price=request.stop_price,
                amount=open_amount,
            )
            return [
                PlaceStop(entry.stop.label, entry.stop.direction, open_amount, request.stop_price)
            ]
        if not stop.resting:
            return []  # placing: its answer re-checks; fired, cancelled or refused: nothing to do
        if open_amount <= EPSILON:
            if entry.exited <= EPSILON or stop.cancel_sent:
                return []
            stop.cancel_sent = True  # the exits closed the whole slice: its stop has no job
            return [CancelStop(stop.order_ids[-1], stop.label)]
        moved = (
            stop.exchange_trigger is not None
            and abs(stop.exchange_trigger - stop.trigger_price) > EPSILON
        )
        shrink = entry.exited > EPSILON and open_amount < stop.amount - EPSILON
        if open_amount > stop.amount + EPSILON or shrink or moved:
            stop.amount = open_amount if shrink else max(stop.amount, open_amount)
            stop.exchange_trigger = stop.trigger_price
            return [EditStop(stop.order_ids[-1], stop.label, stop.amount, stop.trigger_price)]
        return []

    # --- reconciliation -----------------------------------------------------------------------

    @property
    def position(self) -> float:
        """The bot's own position from its own fills, in USD (negative: short)."""
        total = sum(self.closes.values())
        for entry in self.entries.values():
            total += signed(entry.request.direction, entry.filled)
            if entry.stop is not None:
                total += signed(entry.stop.direction, entry.stop.filled)
        return total

    def unprotected(self) -> list[str]:
        """Labels of entries with filled USD that no resting stop covers."""
        return [label for label, entry in self.entries.items() if not entry.protected]

    def check_position(self, exchange_size: float) -> str | None:
        """Why the exchange's position differs from the bot's own fills, or None."""
        if abs(exchange_size - self.position) > EPSILON:
            return (
                f"the exchange position is {exchange_size:g} USD but the bot's own fills "
                f"make {self.position:g} USD"
            )
        return None

    def reconcile_orders(self, open_orders: Iterable[Mapping[str, Any]]) -> list[Action]:
        """After a reconnect: every open order must be the bot's; feed them in as updates."""
        actions: list[Action] = []
        for order in open_orders:
            actions += self.on_order(order)
        return actions


def found_at_start(
    instrument: str, position_size: float, open_orders: Iterable[Mapping[str, Any]]
) -> str | None:
    """At startup with no journaled trade, what the account holds that the journal does not
    name, or None when flat with no order. Since #393 (decision 2026-12-28) it is the bot's:
    the bot adopts it (`bot/found.py`), no longer refuses."""
    reasons = []
    if abs(position_size) > EPSILON:
        side = "long" if position_size > 0 else "short"
        reasons.append(f"a {side} position of {abs(position_size):g} USD on {instrument}")
    orders = list(open_orders)
    if orders:
        shown = ", ".join(
            f"{o.get('order_id')} ({o.get('order_type')}, label {o.get('label') or 'none'})"
            for o in orders[:5]
        )
        more = "" if len(orders) <= 5 else f" and {len(orders) - 5} more"
        reasons.append(f"{len(orders)} open order(s) on {instrument}: {shown}{more}")
    if not reasons:
        return None
    return (
        "the account holds "
        + " and ".join(reasons)
        + " that the bot's journal does not name: the bot adopts what fits, cancels the rest"
    )


def position_size(position: Mapping[str, Any]) -> float:
    """`private/get_position`'s size, signed (negative: short), whatever sign Deribit sends."""
    size = float(position.get("size") or 0.0)
    if position.get("direction") == "sell" and size > 0:
        return -size
    return size


def _with_stop(request: EntryRequest, stop_price: float) -> EntryRequest:
    return replace(request, stop_price=stop_price)


def _optional_float(value: Any) -> float | None:
    """A number the exchange may leave out (a trade's `fee`), None when absent or unreadable."""
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None
