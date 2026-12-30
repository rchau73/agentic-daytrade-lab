"""The monitor's messages (ADR 0008): one JSON shape for every stream, version `v`.

    {"v": 1, "type": "candle", "asset": "BTC", "ts": "2026-12-18T14:35:12.250Z", "data": {...}}

These Pydantic models are the source of truth; `frontend/src/schema.ts` is generated from them
(`python -m agentic_daytrade_lab.monitor.schema_ts`) and CI fails when the two drift apart.
Adding a field is not a version bump; removing or renaming one is.

#27 has `candle`, `indicator` and `freshness`; #28 adds `walls` and `sigma`; #29 adds `trade` and
`book` (`WS /ws/flow`); #30 adds the others; #109 adds `trade_event` and `open_trade`, read from the
bot's journal; #197 adds `shadow` on `WS /ws/flow` (the shadow detector's marks every second);
#269 adds `manual_state`, and the bot's trade lines add `bot_orders` (its own resting orders).
"""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator

VERSION: Literal[1] = 1

Timeframe = Literal["30s", "5m", "15m", "1h"]
StreamState = Literal["live", "reconnecting", "closed"]
SwingKind = Literal["high", "low"]
TradeSide = Literal["buy", "sell"]
Regime = Literal["positive", "negative", "neutral"]
SizeReason = Literal["weekend", "holiday", "year-end"]
TradingMode = Literal["counted", "test"]
"""The owner's switch (#227, C12): a trade opened in `test` counts in no metric."""
FlowFeed = Literal["raw", "100ms"]
"""Which Deribit channels feed `/ws/flow` (#102): raw (every change, a mainnet key) or 100 ms."""
DiskState = Literal["ok", "low", "critical"]
"""The data volume's free space (#240): ok >= 10 GB, low < 10 GB, critical < 5 GB."""
TradeEventKind = Literal["signal", "entry", "exit", "stop"]
OpenTradeStatus = Literal["watching", "building", "open"]
"""watching: a look-to decision, no slice yet; building: slices being added; open: the exits."""


def iso_ms(time: datetime) -> str:
    """UTC, ISO 8601, milliseconds, with a Z: the one time format of every message."""
    utc = time.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


UtcTime = Annotated[datetime, PlainSerializer(iso_ms, return_type=str)]
"""A time, sent as `iso_ms` (the TypeScript side sees a string)."""


class _Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, json_schema_serialization_defaults_required=True
    )


class CandleData(_Model):
    """One candle; `closed` is false while it is still forming.

    Volumes are in USD, as Deribit counts the inverse perpetual's amounts; `volume_btc` is the
    same volume in the asset's coin (USD / the candle's typical price), for the volume pane.
    """

    tf: Timeframe
    start: UtcTime
    open: float
    high: float
    low: float
    close: float
    volume: float
    buy_volume: float
    sell_volume: float
    volume_btc: float
    closed: bool


class IndicatorData(_Model):
    """The indicators of the candle that starts at `start`, from `data/indicators.py`.

    None during an indicator's warm-up. `delta` is buy minus sell volume in the coin (BTC).
    #416: `sma200` is the SMA of the timeframe's last 200 closed candles (display only: no rule
    reads it), None before the 200th; `sma200_needs` the closed candles it still waits for (0
    once it is drawn), for the chart's legend.
    `swing` is set once the swing is known (5 candles after it on 5 minutes, 2 on the other
    timeframes), so a candle's indicator can be sent again with its swing.
    """

    tf: Timeframe
    start: UtcTime
    ema9: float | None
    sma20: float | None
    sma200: float | None
    sma200_needs: int
    vwap: float
    vwap_p1: float
    vwap_m1: float
    vwap_p2: float
    vwap_m2: float
    rsi14: float | None
    delta: float
    swing: SwingKind | None


class DiskData(_Model):
    """The free space of the data volume (#240), read by the monitor on its own mount.

    `state`: "ok" at 10 GB or more, "low" under 10 GB (the top bar warns), "critical" under 5 GB
    (the retention service then deletes the oldest raw flow days, never anything else). In GB of
    10^9 bytes, as `df -H` prints them.
    """

    free_gb: float
    total_gb: float
    state: DiskState


class CandleGapData(_Model):
    """The newest hole in the recorder's 30 s candles of the last 24 h (#294).

    A time the recorder's feed was lost and the backfill from Deribit's trades history did not
    fill (or has not yet): its candles are missing, never flat fillers. `seconds`: its length.
    """

    start: UtcTime
    end: UtcTime
    seconds: float


class BotLinkData(_Model):
    """The bot's link to the exchange (#393): its order client's last connected stamp
    (`data/health.py`, renewed every 10 s while connected and reconciled), its age by the
    server's clock, and `connected`: the stamp at most `BOT_LINK_LIMIT_S` old. Not connected:
    the page says "Bot offline since <connected_at> BRT" (an outage, or the bot not running)."""

    connected_at: UtcTime
    age_s: float
    connected: bool


BOT_LINK_LIMIT_S: float = 30.0
"""Three missed stamps (`bot/trader.py` HEALTH_EVERY, 10 s): the bot is not connected."""


class FreshnessData(_Model):
    """The age in seconds of each feed C10 reads (None: never seen), and the stream's state.

    The browser shows these ages as they are: it never computes an age from its own clock.
    `flow_feed` (#102): which channels feed Times & Trades and the DOM, "raw" or "100ms" (the
    data-age card says "flow: 100 ms"); None when the monitor has no flow stream.
    `disk` (#240): the data volume's free space; None when the monitor cannot read it.
    `candle_gap` (#294): the newest hole in the 30 s candles of the last 24 h; None without one.
    `bot_link` (#393): the bot's link to the exchange; None when the bot never stamped one.
    """

    candles_30s: float | None
    walls: float | None
    flow: float | None
    stream: StreamState
    since: UtcTime
    flow_feed: FlowFeed | None = None
    disk: DiskData | None = None
    candle_gap: CandleGapData | None = None
    bot_link: BotLinkData | None = None


class RankedWallData(_Model):
    """One of the top 3 walls of a side (#84): its strike `wall` and its range [low, high].

    The walls are ranked by gamma exposure on their side of the price (#104). `oi` is the side's
    open interest at the strike in BTC (call OI for a call wall, put OI for a put wall) and `gex`
    its gamma exposure in USD: the chart's label shows both ("Put 1 · 640 BTC OI" and the gamma
    in $M). Both are null for walls recorded before #104.
    """

    rank: int
    wall: float
    low: float
    high: float
    oi: float | None
    gex: float | None


class StableWallsData(_Model):
    """One stable rule's walls of the row (#249), in shadow: never traded.

    The same shape as the row's own `put` and `call`.
    """

    put: list[RankedWallData]
    call: list[RankedWallData]


class WallsData(_Model):
    """The 0DTE walls computed at `computed_at` (the walls recorder's minute row).

    Empty `put` and `call` mean "no walls yet" (no 0DTE chain); `expiry` and `regime` are then
    None. `flip` is None when the gamma profile never crosses zero.

    `stable_strong` and `stable_safe` (#249): the stable walls the recorder writes in shadow
    beside today's (the study's two rules, `docs/research/stable-walls.md`), for the chart's
    "Walls" selector. Not traded. None for a row with none (written before #249, or no chain).
    """

    computed_at: UtcTime
    expiry: UtcTime | None
    regime: Regime | None
    flip: float | None
    put: list[RankedWallData]
    call: list[RankedWallData]
    stable_strong: StableWallsData | None = None
    stable_safe: StableWallsData | None = None


class SigmaData(_Model):
    """The day's implied range (#85): `levels` maps "-2"..."2" to a price, "0" being the open.

    `late` (#119): the recorder missed 00:00 UTC, so the open is the day's but the IV was taken
    at `iv_at`, later in the day. `iv_at` is null for a sigma recorded before #119.

    `open_pct` (#157): the open ±0.5, 1, 1.5 and 2 %, "+0.5"…"+2.0" and "-0.5"…"-2.0" → price
    rounded to 0.1 USD, computed here so the browser does no price arithmetic (ADR 0008).
    """

    day: date
    open: float
    iv: float
    sd: float
    levels: dict[str, float]
    open_pct: dict[str, float]
    late: bool
    iv_at: UtcTime | None


class TradeStopData(_Model):
    """One resting protective stop price of the trade and the USD it covers."""

    price: float
    amount: float


class TradeEventData(_Model):
    """What the chart draws for the bot's trade (#109), as the bot journaled it.

    `kind`: `signal` (the 5-minute decision, a blue square, `label` "Look to buy" or "Look to
    sell"), `entry` (a slice's first fill, a blue ▲ `E1`-`E5`), `exit` (an exit step's fill, an
    orange ▼ `X1`-`X5` by step, "Close" for a close-all, "Stop" when protective stops fire) and
    `stop` (the resting stops changed: `stops` lists every price and the USD it covers, empty
    once the trade is flat; `price` is the one covering the most). `side` is the trade's ("buy":
    long). `trade_id` is null for a signal that opened no trade. `mode` "test": a test trade's
    (#227, C12), drawn with its own marker; it counts in no metric.
    """

    kind: TradeEventKind
    time: UtcTime
    price: float | None
    side: TradeSide
    label: str
    trade_id: str | None
    amount: float | None
    stops: list[TradeStopData]
    reason: str | None
    mode: TradingMode = "counted"


class TradeExitStepData(_Model):
    """One exit step of the open trade (#191), from the bot's `exit order` and `fill` lines.

    Money in USD. `taken` is what the step's orders filled, at `taken_price` (their
    USD-weighted harmonic average; null before a fill); `resting` is what its reduce-only limit
    still has on the book, at `resting_price` (0 and null when none rests).
    """

    step: int
    taken: float
    taken_price: float | None
    resting: float
    resting_price: float | None


class OpenTradeData(_Model):
    """The open-trade card (#109): the bot's open trade, from its journal's latest line.

    Money in USD. `average_entry` is the trade's (USD-weighted harmonic, as Deribit's inverse
    perpetual), null before the first fill; `slices` filled of `max_slices`; `filled` what was
    bought (sold) and `open` what is still open; `exits` the exit steps sent (1-5);
    `exit_steps` each step taken or resting, by step (#191). `mode` "test": a test trade (#227).
    """

    trade_id: str
    status: OpenTradeStatus
    side: TradeSide
    decided_at: UtcTime
    range_low: float
    range_high: float
    average_entry: float | None
    slices: int
    max_slices: int
    filled: float
    open: float
    stops: list[TradeStopData]
    exits: list[int]
    exit_steps: list[TradeExitStepData]
    as_of: UtcTime
    mode: TradingMode = "counted"


class _Envelope(_Model):
    v: Literal[1] = VERSION
    asset: str
    ts: UtcTime


class CandleMessage(_Envelope):
    type: Literal["candle"] = "candle"
    data: CandleData


class IndicatorMessage(_Envelope):
    type: Literal["indicator"] = "indicator"
    data: IndicatorData


class FreshnessMessage(_Envelope):
    type: Literal["freshness"] = "freshness"
    data: FreshnessData


class WallsMessage(_Envelope):
    type: Literal["walls"] = "walls"
    data: WallsData


class SigmaMessage(_Envelope):
    """The day's sigma; `data` is null for a day with no IV (no sigma lines that day)."""

    type: Literal["sigma"] = "sigma"
    data: SigmaData | None


class TradeEventMessage(_Envelope):
    type: Literal["trade_event"] = "trade_event"
    data: TradeEventData


class OpenTradeMessage(_Envelope):
    """The open trade; `data` is null when the bot holds none."""

    type: Literal["open_trade"] = "open_trade"
    data: OpenTradeData | None


ManualRole = Literal["entry", "stop", "target"]
"""A manual order's part in its slice's OCO bracket (#269)."""
ManualOrderType = Literal["stop_limit", "limit", "market", "stop_market"]
ManualOrderStatus = Literal["planned", "sending", "resting"]
"""planned: the bracket leg rests only from the entry's fill (C7); sending: no answer yet;
resting: on the exchange."""
ManualResultStatus = Literal["done", "refused", "expired", "error", "pending"]
BotSwitch = Literal["trading", "pause", "flatten"]
"""The bot's control switch (`bot/control.py`): trading, paused (auto off), or the kill switch."""
TakeoverReason = Literal["stop too far", "target too far", "flow turned against", "news", "other"]
"""Why the owner took a bot trade over, or changed it after (PRD E9 "Taking over a bot trade",
decision 2026-12-28 item 6): the pick list; free text goes in `note`."""
TakeoverChange = Literal["move", "cancel", "flatten"]
"""A change the owner made to a taken-over trade, that an optional reason may follow."""
TAKEOVER_NOTE_MAX = 200
"""The free text beside a takeover's reason, at most this many characters."""


class ManualOrderData(_Model):
    """One order of the manual trade (#269): a pending entry, or a slice's stop or target.

    `label` is the order's (`adl-<run>-m<trade>-<n>`, `-stop`, `-tp`): what move and cancel
    name. `side` is the order's own direction; `slice` its slice's number; `entry_label` the
    slice's entry. `price` is where the chart draws its line: a stop-limit's trigger, a limit's
    price, a stop's trigger, a target's limit. `status` "planned": a stop or target that rests
    from the entry's fill. `pinned`: a target the owner moved (it no longer follows the rules'
    re-reads); `levels` the exit levels a target comes from ("X1", "X5"; empty: the 50-point
    fallback), `reason` why."""

    label: str
    role: ManualRole
    slice: int
    side: TradeSide
    type: ManualOrderType
    price: float
    trigger_price: float | None
    amount: float
    filled: float
    status: ManualOrderStatus
    entry_label: str
    pinned: bool
    levels: list[str]
    reason: str | None


class ManualTradeData(_Model):
    """The manual position (#269): side, slices open, USD filled and open, the average entry
    (USD-weighted harmonic) and the unrealised P&L at the last price, in BTC and USD."""

    trade_id: str
    side: TradeSide
    opened_at: UtcTime
    slices: int
    filled: float
    open: float
    average_entry: float | None
    unrealized_pnl_btc: float | None
    unrealized_pnl_usd: float | None


class ManualBookData(_Model):
    """The manual book (C13): the manual trades' net P&L today and this week in BTC, their
    limits (-0.5 % and -1.5 % of B, negative), and `blocked` with the reason at a limit.

    `goal_btc` (PRD v3.33): the manual daily goal, +1 % of B in BTC, not scaled with the 3x
    manual size; `goal_progress` the day's P&L over it (0.32: 32 %; negative on a losing day,
    above 1 past the goal). Shown, not a lock. None with no B (and from a bot before v3.33)."""

    day_pnl_btc: float | None
    week_pnl_btc: float | None
    daily_drawdown_btc: float | None
    weekly_drawdown_btc: float | None
    blocked: bool
    reason: str | None
    goal_btc: float | None = None
    goal_progress: float | None = None


class BotAutoData(_Model):
    """The bot's automatic trading (#269): `on` false is the pause switch `deploy.sh stop-bot`
    writes (no new bot entries, its open trade kept); `switch` the control file as read;
    `since` and `by` the last change the bot saw."""

    on: bool
    switch: BotSwitch
    since: UtcTime | None
    by: str | None


class BotOrderData(_Model):
    """One order of the bot's own run as the bot holds it (the bot's trade lines): read only on the
    charts and in the Open trade box. `role`: an entry (a slice, a re-entry, a pullback slice, the
    breakout add), a slice's protective stop, or an exit step's target.

    Generic: any order of the run that rests (or was just sent) with its `role`; `kind` says
    which part of the trade it is in the bot's words ("entry", "re-entry", "pullback",
    "breakout add", "stop", "exit", "runner"). `name` is the slice's or step's mark when known
    ("E2", "X3"); `slice` the entry's slice number, `step` the exit step. `price` is where the
    chart draws its line: a stop order's trigger, a limit's price. `amount` is the USD still
    resting (0 for a planned target). `status` "planned": not an order yet (the runner's
    target, read at each 5-minute close). `levels` the exit levels a target comes from ("X2",
    "X1"+"X2" merged); `reason` why the order is there (the stop's rule, the target's level)."""

    label: str
    trade_id: str
    role: ManualRole
    kind: str
    name: str | None
    slice: int | None
    step: int | None
    side: TradeSide
    type: ManualOrderType
    price: float
    trigger_price: float | None
    amount: float
    status: ManualOrderStatus
    levels: list[str]
    reason: str | None


class BotOrdersData(_Model):
    """The bot's own resting orders (the `bot_orders` message): its trade's entries, stops and
    targets as the bot holds them, rebuilt with the manual state the bot already writes.

    `trade_id` and `side` are the open bot trade's (null with none: `orders` may still list a
    leftover order of the run). `stale`: the bot has not written its state for 5 s."""

    run: str | None
    trade_id: str | None
    side: TradeSide | None
    orders: list[BotOrderData]
    stale: bool = False


class TakenOverData(_Model):
    """The open bot trade the owner took over (PRD E9 "Taking over a bot trade", decision
    2026-12-28): when (`at`, UTC), at what price (`price`, the last price the bot read; null when
    it read none), why (`reason`, `note`) and by whom. The bot no longer manages it; it stays in
    the bot's book."""

    trade_id: str
    at: UtcTime
    price: float | None
    reason: TakeoverReason
    note: str | None
    by: str


class ManualStateData(_Model):
    """`GET /api/manual/state` and the `manual_state` message (#269): the manual desk as the bot
    sees it.

    `enabled` false: the manual controls are disabled, `disabled_reason` says why (the bot has a
    trade open, the manual book's limit, a release blackout, stale data, the kill switch, the bot
    not running...). `stale`: the bot has not written its state for 5 s (it is not running).
    `orders` every pending entry, stop and target of the manual trade; `trade` its position.
    `bot_orders`: the bot's own trade's orders, carried in the same file so the monitor reads
    nothing more (sent as their own `bot_orders` message); null from a bot before it."""

    asset: str
    as_of: UtcTime
    run: str | None
    stale: bool
    enabled: bool
    disabled_reason: str | None
    bot_trade_open: bool
    last_price: float | None
    slice_usd: float | None
    max_slices: int
    trade: ManualTradeData | None
    orders: list[ManualOrderData]
    book: ManualBookData
    auto: BotAutoData
    bot_orders: BotOrdersData | None = None
    taken_over: TakenOverData | None = None
    """The open bot trade the owner took over (PRD E9): then `trade` and `orders` are that
    trade's position and resting orders (its stops one per price, its exit targets), managed
    with the desk's actions; null otherwise."""
    take_over_ready: bool = False
    """Take over is possible now: a bot trade is open, not taken over, and Auto is off."""
    take_over_refusal: str | None = None
    """Why Take over is not possible while a bot trade is open (Auto on, the kill switch, the
    order client down); null with no bot trade or when it is possible."""


class ManualResult(_Model):
    """The answer to a manual POST (#269). `status` "done" (`ok`), "refused" (a rule or the
    market said no: `reason`), "expired" (the bot did not read it within 5 s: never executed),
    "error" (the exchange refused it), "pending" (no answer within 2 s: watch the state).
    `label`: the order placed or acted on."""

    id: str
    kind: str
    status: ManualResultStatus
    ok: bool
    reason: str | None
    label: str | None
    at: UtcTime


class ManualOrderRequest(_Model):
    """`POST /api/manual/order`: one slice, `side` buy (long) or sell (short), at `price` (the
    kind follows it: a buy above the last price is a stop-limit, below it a limit) or at market
    (`market` true, no price)."""

    side: TradeSide
    price: float | None = None
    market: bool = False


class ManualMoveRequest(_Model):
    """`POST /api/manual/move`: the order's label and its new price."""

    order: str
    price: float


class ManualCancelRequest(_Model):
    """`POST /api/manual/cancel`: a pending entry's label (its bracket goes with it)."""

    order: str


class BotAutoRequest(_Model):
    """`POST /api/bot/auto`: the bot's automatic trading on or off."""

    on: bool


class BotTakeOverRequest(_Model):
    """`POST /api/bot/take-over` (PRD E9 "Taking over a bot trade"): the open bot trade becomes
    the owner's; `reason` from the pick list, `note` free text (at most 200 characters)."""

    reason: TakeoverReason
    note: str | None = Field(default=None, max_length=TAKEOVER_NOTE_MAX)


class TakeoverReasonRequest(_Model):
    """`POST /api/bot/take-over/reason`: the optional reason for a change the owner just made to
    a taken-over trade (`change`, and the order's `order` label for a move or a cancel). Sent
    after the change, never before it: a reason never holds an action back."""

    change: TakeoverChange
    order: str | None = None
    reason: TakeoverReason
    note: str | None = Field(default=None, max_length=TAKEOVER_NOTE_MAX)


class ManualSession(_Model):
    """`GET /api/manual/session`: the page's token for the manual POSTs (`X-ADL-Token`)."""

    token: str


class ManualStateMessage(_Envelope):
    """The manual desk (#269); `data` null when the bot never wrote one."""

    type: Literal["manual_state"] = "manual_state"
    data: ManualStateData | None


class BotOrdersMessage(_Envelope):
    """The bot's own resting orders, sent when they change (read from the manual state file the
    monitor already reads); `data` null when the bot never wrote one."""

    type: Literal["bot_orders"] = "bot_orders"
    data: BotOrdersData | None


MarketMessage = Annotated[
    CandleMessage
    | IndicatorMessage
    | FreshnessMessage
    | WallsMessage
    | SigmaMessage
    | TradeEventMessage
    | OpenTradeMessage
    | ManualStateMessage
    | BotOrdersMessage,
    Field(discriminator="type"),
]
"""What `WS /ws/market` sends."""


class CandleHistory(_Model):
    """`GET /api/candles`: the window's candles and their indicators, oldest first.

    The last candle may still be forming (`closed` false).
    """

    asset: str
    tf: Timeframe
    candles: list[CandleData]
    indicators: list[IndicatorData]


class WallsHistory(_Model):
    """`GET /api/walls`: the wall rows computed in the window, oldest first."""

    asset: str
    walls: list[WallsData]


class XmarketsStatus(_Model):
    """The cross-asset recorder's freshness (#328), in `GET /api/health`: the newest 1-minute
    bar's end across the symbols, its age in seconds, and the symbols whose newest bar is older
    than `stale_after_s` (180 s)."""

    last_bar_end: UtcTime | None
    age_s: float | None
    stale: list[str]
    stale_after_s: float


class Health(_Model):
    """`GET /api/health`: the server answers, and the state of its Deribit stream.

    `xmarkets` (#328): the cross-asset recorder's freshness; None when the monitor does not read
    it, or it never wrote."""

    asset: str
    stream: StreamState
    xmarkets: XmarketsStatus | None = None


# --- WS /ws/flow (#29): Times & Trades and the DOM --------------------------------------------

Level = tuple[float, float]
"""One book level: [price (USD), size (in the coin, BTC)]."""


class TapeTrade(_Model):
    """One trade on Times & Trades. `amount` is in USD, as Deribit counts the perpetual.

    `amount_btc` is the amount in the coin (`amount` / `price`): the tapes filter on it in the
    browser (#113: >= 1 and >= 0.1 BTC by default). `large`: 20 BTC or more (bold on the tape).
    `block`: a block trade or a combo leg, off the book: shown, but in no aggression figure.
    `seq` (#113): Deribit's trade sequence, which orders the fills of one millisecond (one
    aggressive order sweeping several levels), so the page shows its first and last price;
    0 when the exchange gave none.
    """

    id: str
    seq: int
    time: UtcTime
    price: float
    amount: float
    amount_btc: float
    side: TradeSide
    large: bool
    block: bool


class TradeData(_Model):
    """The trades since the last `trade` message (every 100 ms), oldest first.

    The first one a page gets holds the last 5 minutes, so the tapes and the aggression bar
    are full from the start.
    """

    trades: list[TapeTrade]


class BookData(_Model):
    """The order book within 3,000 USD of the mid, sizes in the coin, best level first.

    `snapshot` true: `bids` and `asks` are the whole book. False: only the levels that changed
    since the last message, a size of 0 meaning the level is gone. `added` and `pulled`: the
    levels where at least 5 BTC was added, or left without trading there, since the last message
    ([price, BTC]); the page flags them for 1 second. `tick_size`: the instrument's price step.
    """

    snapshot: bool
    tick_size: float
    bids: list[Level]
    asks: list[Level]
    added: list[Level]
    pulled: list[Level]


DeltaBucket = tuple[int, float]
"""[size in hundredths of BTC, rounded down; net BTC (buy - sell)] (#113)."""


class DayDeltaData(_Model):
    """The UTC day's net aggression by order size, for the cumulative delta since 00:00 (#113).

    Fills of one millisecond and one side are one aggressive order (as the tapes aggregate
    them); each order's buy (+) or sell (-) BTC is summed in the bucket of its size, floored to
    the hundredth, so the page sums the delta of the orders >= any threshold it picks (0.01 to
    1000 BTC) without the day's trades. Block trades are not counted. It covers the trades a
    page already got (the welcome's `trade` message); the page adds the ones that follow.
    `since` is 00:00 UTC, or when the server started counting when that was later today.
    """

    day: date
    since: UtcTime
    net: list[DeltaBucket]


class TradeMessage(_Envelope):
    type: Literal["trade"] = "trade"
    data: TradeData


class BookMessage(_Envelope):
    type: Literal["book"] = "book"
    data: BookData


class DayDeltaMessage(_Envelope):
    type: Literal["day_delta"] = "day_delta"
    data: DayDeltaData


ShadowLiveKind = Literal["iceberg", "absorption", "breakout area", "level test"]
"""The shadow's per-second marks (#197); defined in `shadow/live.py`."""
ShadowDirection = Literal["up", "down"]


class ShadowLiveMark(_Model):
    """One mark the shadow detector sees, every second (#197): shadow mode, never an order.

    `mark` says what it is; `kind` its side as a defended level's (support: the bids, a long
    would bounce; resistance: the asks). `time` is the start of the second it last describes (a
    level test: its rejection candle's end, as `ShadowSignalData.time`), `since` its first; `id`
    stays the same while the mark goes on, so a page updates it in place. `price` USD; `low` and
    `high` its zone (the tolerance of a level or an absorption, the breakout area; an iceberg's
    price itself). The numbers, null when they do not apply:
    - iceberg: `refills`, the count; `sizes` the resting USD before each hit, at it, after the
      refill ("◇ iceberg? asks x3");
    - absorption: `volume`, the aggressive USD into the price in the window; `absorbed`, the USD
      the DOM absorbed; `ratio`, `volume` over the average of as many seconds before;
    - level test: `tests`, the rejected tests so far ("S? 46,344 · 1 test"); `level_names`;
    - breakout area: `direction`; `volume` and `ratio`, the forming 30 s candle's volume so far
      and its ratio to the average ("⇡ breakout area 46,450-46,470").
    `text` is the detector's short reason with its numbers, as `ShadowSign.text`.
    """

    id: str
    mark: ShadowLiveKind
    time: UtcTime
    since: UtcTime
    kind: Literal["support", "resistance"]
    price: float
    low: float
    high: float
    direction: ShadowDirection | None
    refills: int | None
    tests: int | None
    sizes: list[float]
    volume: float | None
    absorbed: float | None
    ratio: float | None
    level_names: list[str]
    text: str


class ShadowLiveData(_Model):
    """The shadow's marks now (#197), sent about once a second on `/ws/flow`: a whole snapshot.

    `checked_at` is the heartbeat, when the monitor last evaluated ("last checked 2 s ago");
    `second` the start of the newest flow second it read (null: none yet) and `flow_age` how old
    that reading is in seconds. `enabled` false: the detector or its per-second marks are off in
    the settings (`marks` then empty). `marks` are the events of the last `live_mark_seconds`
    (15 s), the levels being tested and the breakout area, by time: a page draws this list and
    drops what is no longer in it. Nothing here is journaled; signals, entries and exits stay
    on `GET /api/shadow`.
    """

    checked_at: UtcTime
    second: UtcTime | None
    flow_age: float | None
    enabled: bool
    marks: list[ShadowLiveMark]


class ShadowLiveMessage(_Envelope):
    type: Literal["shadow"] = "shadow"
    data: ShadowLiveData


FlowMessage = Annotated[
    TradeMessage | BookMessage | DayDeltaMessage | ShadowLiveMessage, Field(discriminator="type")
]
"""What `WS /ws/flow` sends."""

FLOW_EXPORTED: tuple[type[BaseModel], ...] = (
    TapeTrade,
    TradeData,
    BookData,
    DayDeltaData,
    TradeMessage,
    BookMessage,
    DayDeltaMessage,
    ShadowLiveMark,
    ShadowLiveData,
    ShadowLiveMessage,
)
"""The flow stream's models, declared after `EXPORTED`."""


# The models the TypeScript file declares, in this order.
EXPORTED: tuple[type[BaseModel], ...] = (
    CandleData,
    IndicatorData,
    FreshnessData,
    DiskData,
    CandleGapData,
    BotLinkData,
    RankedWallData,
    StableWallsData,
    WallsData,
    SigmaData,
    TradeStopData,
    TradeEventData,
    TradeExitStepData,
    OpenTradeData,
    CandleMessage,
    IndicatorMessage,
    FreshnessMessage,
    WallsMessage,
    SigmaMessage,
    TradeEventMessage,
    OpenTradeMessage,
    ManualStateMessage,
    BotOrdersMessage,
    CandleHistory,
    WallsHistory,
    XmarketsStatus,
    Health,
)


# --- WS /ws/account (#30): the top bar ---------------------------------


class AccountData(_Model):
    """The money, as the constitution computes it (`trading/constitution.py`), every 5 s.

    Money in USD. `b` is the day's budget B (#152, C1): the full trade's notional whose initial
    margin is `margin_band_pct` of the collateral at the exchange's initial-margin rate
    `im_rate`, both from the day's book. The P&L in % of B is `*_pct` (-0.5 is -0.5 % of B).
    `day_limit`, `day_target`, `week_limit` and `week_goal` are the constitution's in % of B
    (0.5, 1, 1.5, 3); `*_usd` are the same in USD as the day's book wrote them (the limits
    negative: `day_limit_usd` -371.83); `to_day_target`, `to_day_limit`, `to_week_goal` and
    `to_week_limit` are what the P&L still needs to reach the target or may still lose before
    the drawdown (USD, 0 once reached). A value the server cannot compute yet is None, and
    `missing` says why, one line each. `connected` false: no account was read (`status` says
    why: no key, not testnet, or Deribit refused); the rest of the page works without it.
    `day_limit_reached` is the constitution's own C3 test (`close_all_due`). `flags`: what the
    owner should check, one line each, e.g. a deposit seen in the balance and kept out of the P&L.
    `book_late` (#123): the books service missed 00:00 UTC, so the day's book (B, the day-start
    balance) was taken at `book_taken_at`, and the day P&L counts from then. `book_taken_at` is
    null with no book, or for a book recorded before #123.
    `open_pnl_usd` (#136): the open position's floating P&L (Deribit's `floating_profit_loss`,
    in BTC for the inverse perpetual, valued at the index), 0.0 with no position, null when the
    position was not read. `realized_pnl_usd` = `day_pnl` - `open_pnl_usd`; null when either is.
    `open_pnl_pct` and `realized_pnl_pct` are their shares of B, in %.

    **The books count in BTC (#168).** `b_btc` is B fixed in BTC at the book (B / the index at
    00:00). `day_pnl_btc` and `week_pnl_btc` are the equity in BTC (realized and open) less the
    day's and Monday's start in BTC and the deposits; `open_pnl_btc` and `realized_pnl_btc` split
    the day's. `day_limit_btc`, `day_target_btc`, `week_limit_btc` and `week_goal_btc` are the
    book's limits in BTC, and `to_*_btc` the distances to them: these are what the constitution
    compares, and every `*_pct` is of B_btc. The USD figures (`day_pnl`, `week_pnl`, `*_usd`,
    `to_day_target`...) are only a reference: the BTC figure x `index_usd`, the index now.

    **Half size on quiet days (#214, PRD v3.25 C2).** `size_factor` is the day's slice size from
    its book: 1 (a slice is B / 5) or 0.5 on a quiet day (B / 10), with `size_reason` "weekend",
    "holiday" or "year-end" (null at full size). The limits stay on the full B. Both null with no
    B; a book from before #214 is full size.

    **Test mode (#227, PRD C12).** `trading_mode` is the owner's switch ("counted" or "test"; null
    when the monitor did not read it). Every P&L above is **counted only**: the account's change
    (`account_day_pnl_btc`) less the test trades' net P&L, fees included (`test_day_pnl_btc`,
    `test_week_pnl_btc`); the open P&L is the counted trade's (0 while a test trade is open).
    USD references at the index now (`account_day_pnl`, `test_day_pnl`, `test_week_pnl`).
    """

    connected: bool
    status: str | None
    environment: str | None
    balance: float | None
    balance_coin: float | None
    currency: str
    b: float | None
    margin_band_pct: float | None
    im_rate: float | None
    day_pnl: float | None
    week_pnl: float | None
    day_pnl_pct: float | None
    week_pnl_pct: float | None
    open_pnl_usd: float | None
    realized_pnl_usd: float | None
    open_pnl_pct: float | None
    realized_pnl_pct: float | None
    day_limit: float
    day_target: float
    week_limit: float
    week_goal: float
    day_limit_usd: float | None
    day_target_usd: float | None
    week_limit_usd: float | None
    week_goal_usd: float | None
    to_day_target: float | None
    to_day_limit: float | None
    to_week_goal: float | None
    to_week_limit: float | None
    day_limit_reached: bool | None
    missing: list[str]
    flags: list[str]
    book_late: bool
    book_taken_at: UtcTime | None
    as_of: UtcTime | None
    b_btc: float | None = None
    index_usd: float | None = None
    day_pnl_btc: float | None = None
    week_pnl_btc: float | None = None
    open_pnl_btc: float | None = None
    realized_pnl_btc: float | None = None
    day_limit_btc: float | None = None
    day_target_btc: float | None = None
    week_limit_btc: float | None = None
    week_goal_btc: float | None = None
    to_day_target_btc: float | None = None
    to_day_limit_btc: float | None = None
    to_week_goal_btc: float | None = None
    to_week_limit_btc: float | None = None
    size_factor: float | None = None
    size_reason: SizeReason | None = None
    trading_mode: TradingMode | None = None
    account_day_pnl_btc: float | None = None
    account_day_pnl: float | None = None
    test_day_pnl_btc: float | None = None
    test_day_pnl: float | None = None
    test_week_pnl_btc: float | None = None
    test_week_pnl: float | None = None


class RegimeData(_Model):
    """The gamma regime of the latest 0DTE wall row (the walls recorder's, each minute).

    `regime` None: unknown (no walls yet; `reason` says why). `spot` is the wall row's spot, the
    one its regime was read from (the `walls` message has no spot, so this card has its own);
    `distance` = spot - flip (USD) and `distance_pct` its percent of the flip, so "spot 480 below
    the flip (-0.48 %)" needs no arithmetic in the browser.
    """

    regime: Regime | None
    flip: float | None
    spot: float | None
    distance: float | None
    distance_pct: float | None
    computed_at: UtcTime | None
    expiry: UtcTime | None
    reason: str | None


class AccountMessage(_Envelope):
    type: Literal["account"] = "account"
    data: AccountData


class RegimeMessage(_Envelope):
    type: Literal["regime"] = "regime"
    data: RegimeData


AccountStreamMessage = Annotated[AccountMessage | RegimeMessage, Field(discriminator="type")]
"""What `WS /ws/account` sends."""

ACCOUNT_EXPORTED: tuple[type[BaseModel], ...] = (
    AccountData,
    RegimeData,
    AccountMessage,
    RegimeMessage,
)
"""The account stream's models, declared after `FLOW_EXPORTED`."""


# --- GET /api/journal (#154): the Detail page ---------------------------------------------------

JournalRowKind = Literal[
    "signal",
    "entry",
    "exit",
    "stop",
    "build",
    "refused",
    "continuation",
    "close",
    "closed",
    "takeover",
]
"""signal: a look-to decision; entry: E1-E5; exit: X1-X5, "Close" or "Stop" (stops filled);
stop: a stop placed or moved; build: the build ended; refused: a slice refused or capped by the
drawdown left; continuation: a trend continuation confirmed, its pullback or its end; close: a
close-all or a playbook close ordered; closed: the trade is flat; takeover: the owner took the
trade over (PRD E9), or changed it after, with the reason given."""
TradeStatus = Literal["open", "closed"]
VpAnchorKind = Literal["swing high", "swing low", "day open"]
"""Where the anchored volume profile starts (#247): the swing where the move started, or the UTC
day's open when no swing qualifies."""
VpPosition = Literal["inside", "above", "below"]
"""A price against the volume profile's high-volume node (#247), edges inside."""
FeeSource = Literal["exchange", "estimated", "mixed"]
"""Where a trade's fees came from (#215): every fill's from the exchange (`fee` on its `fill`
line), every fill's estimated (rate x amount / price: taker, maker on a fill marked "M"), or some
of each."""


class JournalEvidence(_Model):
    """What the bot saw at that moment, as it journaled it (null: not journaled then).

    The last 5-minute close (`candle_time`, its end) with EMA 9, SMA 20, VWAP and RSI 14, the
    last confirmed 5/5 swings (a swing's time: its pivot candle's start); the wall range the
    rule used (`range_side` put or call), the entries' zone (the range and its edge) and the
    stop's farthest `edge`; the regime and the flip; the flow gate (go or no-go, why, the decayed
    aggressor volumes in USD on our side and theirs, and the net); the stop and why (`stop_basis`:
    at a 5-minute swing, whose pivot candle started at `stop_swing_time`, at the edge, or another
    rule's, e.g. a continuation's); B and the slice before the drawdown cap (USD), and the
    drawdown left: in BTC since #168 (`drawdown_left_btc`), in USD in older lines
    (`drawdown_left`). Since #247 the anchored volume profile at the last 5-minute close
    (`vp_...`): the anchor (time, price, kind, wall ranges crossed), the POC, the value area, the
    high-volume node and the close's position against the node (recorded only).
    """

    candle_time: UtcTime | None = None
    close: float | None = None
    ema9: float | None = None
    sma20: float | None = None
    vwap: float | None = None
    rsi14: float | None = None
    swing_high: float | None = None
    swing_high_time: UtcTime | None = None
    swing_low: float | None = None
    swing_low_time: UtcTime | None = None
    range_side: Literal["put", "call"] | None = None
    range_low: float | None = None
    range_high: float | None = None
    zone_low: float | None = None
    zone_high: float | None = None
    edge: float | None = None
    regime: str | None = None
    flip: float | None = None
    gate: bool | None = None
    gate_reason: str | None = None
    our_volume: float | None = None
    their_volume: float | None = None
    net_volume: float | None = None
    stop: float | None = None
    stop_reason: str | None = None
    stop_basis: Literal["swing", "edge", "other"] | None = None
    stop_swing_time: UtcTime | None = None
    b: float | None = None
    slice_usd: float | None = None
    drawdown_left: float | None = None
    drawdown_left_btc: float | None = None
    vp_anchor_time: UtcTime | None = None
    vp_anchor_price: float | None = None
    vp_anchor_kind: VpAnchorKind | None = None
    vp_ranges_crossed: int | None = None
    vp_poc: float | None = None
    vp_va_low: float | None = None
    vp_va_high: float | None = None
    vp_node_low: float | None = None
    vp_node_high: float | None = None
    vp_position: VpPosition | None = None


class JournalEventData(_Model):
    """One row of the Detail page: one journal event (#154).

    `label` is what the row reads ("Look to buy", "E1", "X2", "Stop moved", "Build ended",
    "Capped by the drawdown left"...). Amounts in USD, as Deribit counts the inverse perpetual,
    and in BTC at the event's price (USD ÷ price), both from the server. `stop` is the stop the
    event names (a slice's, a moved stop's new price). `evidence` is null for an event that
    carries none.
    """

    time: UtcTime
    kind: JournalRowKind
    label: str
    side: TradeSide | None
    price: float | None
    amount_usd: float | None
    amount_btc: float | None
    stop: float | None
    rule: str | None
    reason: str | None
    evidence: JournalEvidence | None


class JournalTradeData(_Model):
    """One trade of the day, its rows and its figures, computed on the server (ADR 0008).

    `average_entry` is the USD-weighted harmonic mean of the entry fills (Deribit's, inverse);
    `gross_pnl_btc` sums each closing fill's amount x (1/entry - 1/exit) for a long (mirrored
    for a short), `gross_pnl_usd` each fill's BTC P&L at its exit price, before fees. `fees_btc`
    is every fill's fee, entries and exits (the exchange's, or estimated: `fees_source`, #215),
    `fees_usd` each at its fill's price. `pnl_btc` and `pnl_usd` are **net**: gross less fees;
    `pnl_b_pct` is the net P&L in % of the trade's B. `duration_s` from the first entry fill to
    the last fill (null while open). Null figures: not known (no fill, no B journaled). `mode`
    "test": a test trade (#227, C12), in no metric.
    """

    trade_id: str
    side: TradeSide
    status: TradeStatus
    rule: str | None
    decided_at: UtcTime
    range_low: float
    range_high: float
    stop: float | None
    stop_reason: str | None
    slices: int
    filled_usd: float
    filled_btc: float | None
    exited_usd: float
    average_entry: float | None
    pnl_usd: float | None
    pnl_btc: float | None
    pnl_b_pct: float | None
    b: float | None
    first_fill: UtcTime | None
    last_fill: UtcTime | None
    duration_s: float | None
    events: list[JournalEventData]
    gross_pnl_usd: float | None = None
    gross_pnl_btc: float | None = None
    fees_usd: float | None = None
    fees_btc: float | None = None
    fees_source: FeeSource | None = None
    mode: TradingMode = "counted"
    taken_over_at: UtcTime | None = None
    """PRD E9: when the owner took the trade over (null: the bot managed it to its end). It
    stays a bot trade, in the bot's book and its metrics; studies may split on it."""
    taken_over_price: float | None = None
    taken_over_reason: str | None = None


class JournalDay(_Model):
    """`GET /api/journal?date=YYYY-MM-DD`: the bot's journal of one UTC day, read only (#154).

    `journal_found` is false when the journal's directory does not exist (a wrong root, or the
    bot never ran); `day_found` is false when that day has no file. `trades` are the trades with
    a line that day, by decision time; `events` the rows outside any trade (a signal that opened
    none). `last_line` is the time of the day's last line; `as_of` when the server read it.
    `trades` are the counted trades only; `test_trades` the test trades (#227, C12), apart: they
    count in no metric.
    """

    asset: str
    day: str
    journal_found: bool
    day_found: bool
    trades: list[JournalTradeData]
    events: list[JournalEventData]
    last_line: UtcTime | None
    as_of: UtcTime
    test_trades: list[JournalTradeData] = Field(default_factory=list)


JOURNAL_EXPORTED: tuple[type[BaseModel], ...] = (
    JournalEvidence,
    JournalEventData,
    JournalTradeData,
    JournalDay,
)
"""The Detail page's models, declared after `ACCOUNT_EXPORTED`."""


# --- the Performance page (#155) -----------------------------------------------------------------

PerformancePeriod = Literal["1h", "4h", "8h", "12h", "1d", "2d", "3d", "1w", "1M", "all"]
PerformanceUnit = Literal["btc", "usd"]
PointSource = Literal["book", "snapshot"]
"""Where a point's equity comes from: a day's book (00:00 UTC, before the snapshots begin) or
the minute's equity snapshot."""


class PerformancePoint(_Model):
    """One point of the accumulated P&L line: the last equity reading of its bucket, at its own
    time. `pnl` is in the request's unit, from the period's first point (0 there); `balance` is
    the coin balance (the equity less the open P&L; a book's balance has it in)."""

    time: UtcTime
    pnl: float
    balance: float
    source: PointSource


class PerformanceTrade(_Model):
    """A closed trade of the period, for a marker: `closed_at` is its last fill, `at` the chart
    point its marker sits on (the first point at or after the close). The P&L is net of fees
    (#215), from the journal (`JournalTradeData`), with the gross, the fees and their source."""

    trade_id: str
    side: TradeSide
    closed_at: UtcTime
    at: UtcTime
    day: str
    pnl_usd: float | None
    pnl_btc: float | None
    pnl_b_pct: float | None
    gross_pnl_usd: float | None = None
    gross_pnl_btc: float | None = None
    fees_usd: float | None = None
    fees_btc: float | None = None
    fees_source: FeeSource | None = None
    taken_over_at: UtcTime | None = None
    """PRD E9: when the owner took it over (null: the bot finished it); still the bot's trade."""


class LimitProgress(_Model):
    """The day's or the week's P&L against the books' target and drawdown (C3-C5), as the top
    bar computes them (`account.account_data`). `of_target_pct`: the share of the target reached
    by a gain; `of_drawdown_pct`: the share of the drawdown used by a loss; null otherwise or
    when unknown. `target_pct` and `drawdown_pct` are the constitution's sizes in % of B (1 and
    0.5 for the day: +1 % and -0.5 %); the drawdowns are negative. In BTC since #168 (`*_btc`,
    what the shares and `pnl_b_pct` are computed from); the USD figures are a reference at the
    index now."""

    pnl_usd: float | None
    pnl_b_pct: float | None
    target_pct: float
    drawdown_pct: float
    target_usd: float | None
    drawdown_usd: float | None
    to_target_usd: float | None
    to_drawdown_usd: float | None
    of_target_pct: float | None
    of_drawdown_pct: float | None
    limit_reached: bool | None
    pnl_btc: float | None = None
    target_btc: float | None = None
    drawdown_btc: float | None = None
    to_target_btc: float | None = None
    to_drawdown_btc: float | None = None


class FeesToday(_Model):
    """Today (since 00:00 UTC) in the trades and in the account (#215). `trades` closed today;
    their `gross_*`, `fees_*` and `net_*` sums; `account_*` the account's change since 00:00 as
    the books measure it (equity, deposits out: the top bar's day P&L, its USD at the index);
    `other_*` = account - net, "funding & other": funding, the open trade's P&L and fees so far,
    a trade closed today but opened before the books' day, rounding. Null when not known.
    `fees_source` as for a trade, over today's trades."""

    trades: int
    gross_usd: float | None
    gross_btc: float | None
    fees_usd: float | None
    fees_btc: float | None
    net_usd: float | None
    net_btc: float | None
    account_usd: float | None
    account_btc: float | None
    other_usd: float | None
    other_btc: float | None
    fees_source: FeeSource | None


class PerformanceTiles(_Model):
    """The summary tiles. The period P&L in the coin, USD and % of today's B (the coin's, of
    `b_btc`, #168); the closed trades of the period and the share of winners (by net P&L); the
    largest drawdown (peak to trough of the line, a negative number or 0) in the coin and USD.

    The period's fees (`fees_*`: the closed trades', #215), and today's reconciliation
    (`FeesToday`): the trades closed since 00:00 UTC, net, against the account's change."""

    pnl_btc: float | None
    pnl_usd: float | None
    pnl_b_pct: float | None
    b: float | None
    trades: int
    wins: int
    losses: int
    win_rate_pct: float | None
    max_drawdown_btc: float | None
    max_drawdown_usd: float | None
    today: LimitProgress
    week: LimitProgress
    b_btc: float | None = None
    fees_usd: float | None = None
    fees_btc: float | None = None
    fees_today: FeesToday | None = None


class PerformanceTest(_Model):
    """The Test panel (#227, PRD C12): the test trades, apart from every counted figure.

    `mode` is the owner's switch now (null: not read). `trades` are the test trades closed in the
    period (net of fees), with `wins`, `losses`, the period's net `pnl_*` and `fees_*`. `today_*`
    and `week_*` are the test trades' P&L since the day's and Monday's book (the open test
    trade's included): what the test limits compare. `daily_limit_btc` and `weekly_limit_btc`
    are those limits (negative: -0.5 % and -1.5 % of B, `*_limit_pct`); `of_daily_pct` and
    `of_weekly_pct` the share used by a loss (null otherwise); `*_reached` true: no test entry
    until 00:00 UTC (Monday 00:00 UTC). Null: not known (no book, no balance)."""

    mode: TradingMode | None
    trades: list[PerformanceTrade]
    wins: int
    losses: int
    pnl_btc: float | None
    pnl_usd: float | None
    fees_btc: float | None
    fees_usd: float | None
    today_btc: float | None
    today_usd: float | None
    week_btc: float | None
    week_usd: float | None
    daily_limit_pct: float
    weekly_limit_pct: float
    daily_limit_btc: float | None
    weekly_limit_btc: float | None
    of_daily_pct: float | None
    of_weekly_pct: float | None
    daily_reached: bool | None
    weekly_reached: bool | None


class PerformanceData(_Model):
    """`GET /api/performance?period=…&unit=btc|usd` (#155): the accumulated P&L, the balance and
    the closed trades of a period, bucketed on the server (ADR 0008).

    `start` is where the line starts (the period's first point; for `all` the first book). The
    points are the equity snapshots, one a minute, and before the first snapshot the daily books
    (`source`). `bucket_s` is the bucket the points were thinned to. `last_snapshot` and `age_s`
    say how old the newest snapshot is; `stale` is true past `stale_after_s`. `books_found` and
    `snapshots_found` tell an empty history from an empty period; `missing` says what is not
    known and why.

    **Counted only (#227, C12):** the line, the trades and every tile leave the test trades out
    (the line: their net P&L and the open test trade's floating P&L taken off each point); the
    test trades are in `test`, the Test panel.
    """

    asset: str
    period: PerformancePeriod
    unit: PerformanceUnit
    as_of: UtcTime
    start: UtcTime | None
    bucket_s: int
    points: list[PerformancePoint]
    trades: list[PerformanceTrade]
    tiles: PerformanceTiles
    books_found: bool
    snapshots_found: bool
    first_book: str | None
    first_snapshot: UtcTime | None
    last_snapshot: UtcTime | None
    age_s: float | None
    stale: bool
    stale_after_s: float
    missing: list[str]
    test: PerformanceTest | None = None


PERFORMANCE_EXPORTED: tuple[type[BaseModel], ...] = (
    PerformancePoint,
    PerformanceTrade,
    LimitProgress,
    FeesToday,
    PerformanceTiles,
    PerformanceTest,
    PerformanceData,
)
"""The Performance page's models (#155), declared after `JOURNAL_EXPORTED`."""
# --- the Settings page (#166): the wall ranges' widths per side and day type --------------------

RangeSide = Literal["call", "put"]
DayType = Literal["quiet", "normal", "high"]
WidthSource = Literal["file", "env"]
WidthField = Literal["quiet", "normal", "high", "order"]


class RangeWidthsData(_Model):
    """One side's half-widths in percent, by day type (quiet, normal, high)."""

    quiet: float
    normal: float
    high: float


class SideRangeWidths(_Model):
    """The call ranges' widths and the put ranges' (also the body of the PUT and the preview).

    The body of `PUT /api/settings/ranges` and `POST /api/settings/ranges/preview`: these widths
    only, any other key is refused."""

    call: RangeWidthsData
    put: RangeWidthsData


class RangeProblem(_Model):
    """Why one width is refused: `field` is the day type, or "order" (quiet <= normal <= high)."""

    side: RangeSide
    field: WidthField
    message: str


class PreviewRange(_Model):
    """One ranked wall's range with the widths asked, beside the range its wall row recorded.

    `changed` is true when the two differ by 0.1 USD or more (null recorded range: true)."""

    side: RangeSide
    rank: int
    wall: float
    low: float
    high: float
    recorded_low: float | None
    recorded_high: float | None
    changed: bool


class RangesPreview(_Model):
    """The ranges the widths would give today for the latest wall row, computed on the server.

    `day` and `day_type` are today's (UTC); `call_pct` and `put_pct` the half-widths each side
    would use today (null when that side's widths are refused). `walls_at` is the wall row's time
    (null: no wall row today yet, and `ranges` is empty). `problems` is empty for valid widths.
    """

    day: str
    day_type: DayType
    call_pct: float | None
    put_pct: float | None
    walls_at: UtcTime | None
    ranges: list[PreviewRange]
    problems: list[RangeProblem]


class RangeChange(_Model):
    """One change of the widths: when, by whom, old -> new and each one's source."""

    at: UtcTime
    by: str
    old: SideRangeWidths
    old_source: WidthSource
    new: SideRangeWidths
    new_source: WidthSource


class RangeSettingsView(_Model):
    """`GET /api/settings/ranges`, and the answer to a `PUT`: the active widths and their source.

    `source` "file" is `settings/wall_ranges.json` (`changed_at`, `by`); "env" is
    `ADL_WALL_HALF_WIDTH_PCT_*`, else the defaults (`defaults` holds those). `problem` says why a
    file that exists was ignored. `writable` is false when the monitor cannot write the settings
    folder (it is not mounted writable): the page then shows the values and cannot save.
    `max_pct` is the largest width accepted.
    """

    asset: str
    active: SideRangeWidths
    source: WidthSource
    changed_at: UtcTime | None
    by: str | None
    problem: str | None
    defaults: SideRangeWidths
    max_pct: float
    writable: bool
    preview: RangesPreview
    history: list[RangeChange]


class RangeRefusal(_Model):
    """The `detail` of a 422 from `PUT /api/settings/ranges`: why, and nothing was written."""

    message: str
    problems: list[RangeProblem]


ModeSource = Literal["file", "default"]
"""Where the trading mode came from: the settings file, or the default (no file, or a bad one)."""


class TradingModeView(_Model):
    """`GET` and `POST /api/settings/trading-mode` (#227, PRD C12): the owner's switch.

    `mode` "counted" or "test"; `source` "default" when there is no file or it is bad (`problem`
    says why): then the mode is "counted". `changed_at` and `by`: the last change, from the file.
    `writable` false: the settings folder is read only here, the switch cannot be changed. The bot
    rereads the file every minute: a change applies to the next trade, never to the open one.
    """

    mode: TradingMode
    source: ModeSource
    changed_at: UtcTime | None
    by: str | None
    problem: str | None
    writable: bool


class TradingModeChange(_Model):
    """The body of `POST /api/settings/trading-mode`: the mode to switch to."""

    mode: TradingMode


SETTINGS_EXPORTED: tuple[type[BaseModel], ...] = (
    TradingModeView,
    TradingModeChange,
    RangeWidthsData,
    SideRangeWidths,
    RangeProblem,
    PreviewRange,
    RangesPreview,
    RangeChange,
    RangeSettingsView,
    RangeRefusal,
)
"""The Settings page's models (#166), declared after `PERFORMANCE_EXPORTED`."""


# --- the Research page: the AI analyst's reports (#180) ------------------------------------------

AnalystPeriod = Literal["day", "week"]
TradeSource = Literal["live", "shadow"]
"""live: the bot's own trades (they count in the books); shadow: a setup in shadow mode (#178),
hypothetical, never an order and never in the books."""
NarrativeCheck = Literal["passed", "failed", "no_llm"]
"""passed: every number in the narrative is in the statistics; failed: one is not, so the
report is the statistics only; no_llm: no model answered (or none was asked)."""


class AnalystGroup(_Model):
    """One row of a statistics table: the closed trades of one key (a setup, a session...).

    `win_rate_pct` is wins / count; `expectancy_r` and `expectancy_btc` the mean result per
    trade, in R (the result over the risk to the initial stop) and in BTC; the averages of the
    wins and of the losses likewise. `expectancy_b_pct`: the mean result in % of the day's B
    (BTC, the books), for the trades whose day has a book. `mae_r` and `mfe_r`: the mean
    adverse and favourable excursion in R, over the `excursions` trades that journaled them.
    `stops_btc`: what the stop fills cost (or made, after break-even), over `stops` fills;
    `runners_btc`: what the runner earned (its step and its trailing stop), over `runners` trades.
    Every result is net of fees (#215); `fees_btc` is what the live trades' fills paid (shadow
    trades say their result net already: 0 here). Null: no trade had it.
    """

    key: str
    count: int
    wins: int
    losses: int
    win_rate_pct: float | None
    expectancy_r: float | None
    expectancy_btc: float | None
    expectancy_b_pct: float | None
    total_r: float | None
    total_btc: float
    avg_win_r: float | None
    avg_loss_r: float | None
    avg_win_btc: float | None
    avg_loss_btc: float | None
    mae_r: float | None
    mfe_r: float | None
    excursions: int
    stops_btc: float
    stops: int
    runners_btc: float
    runners: int
    fees_btc: float = 0.0


class AnalystTables(_Model):
    """The statistics of one source (live or shadow): all its trades, then by setup, by session
    (UTC: Asia 00-08, Europe 08-13, US 13-24), by gamma regime and by weekday or weekend."""

    source: TradeSource
    all: AnalystGroup
    by_setup: list[AnalystGroup]
    by_session: list[AnalystGroup]
    by_regime: list[AnalystGroup]
    by_day_type: list[AnalystGroup]


class AnalystChange(_Model):
    """One figure against the previous period of the same length: null when either is unknown."""

    source: TradeSource
    metric: str
    current: float | None
    previous: float | None
    change: float | None


class AnalystTrade(_Model):
    """One closed trade the statistics counted, with the journal lines the narrative may cite.

    `r` is null when the trade's initial stop is not journaled; `exit` how it ended: stop,
    runner, target (an exit step), close (a close-all or a playbook close) or `shadow`'s own
    word. `lines` are the selected journal lines, `HH:MM:SS UTC event: what it says`.
    `pnl_btc` and `r` are net of fees (#215), `fees_btc` what its fills paid."""

    trade_id: str
    source: TradeSource
    setup: str
    side: TradeSide
    session: str
    regime: str
    day_type: str
    decided_at: UtcTime
    closed_at: UtcTime | None
    pnl_btc: float
    r: float | None
    pnl_b_pct: float | None
    exit: str
    lines: list[str]
    fees_btc: float = 0.0
    taken_over_at: UtcTime | None = None
    """PRD E9: when the owner took this bot trade over (null: the bot finished it). The
    statistics count it as a bot trade; the column lets a study split the two."""


class AnalystFinding(_Model):
    """One result a study reports in its JSON summary (`docs/research/<name>.json`)."""

    name: str
    value: float | None
    unit: str | None
    n: int | None
    low: float | None
    high: float | None
    note: str | None


class AnalystStudy(_Model):
    """A study's (or a harness run's) JSON summary, as it wrote it; `doc` its report."""

    study: str
    title: str
    status: str
    updated: str | None
    doc: str | None
    summary: str | None
    findings: list[AnalystFinding]


class AnalystBooks(_Model):
    """The books (BTC, #168) over the period: the days with a book, their mean B in BTC, and
    the live trades' result in BTC (net of fees, #215: `live_fees_btc` paid) and in % of that B.
    Shadow trades never count here."""

    days: int
    b_btc: float | None
    live_pnl_btc: float
    live_pnl_b_pct: float | None
    live_fees_btc: float = 0.0


class AnalystStatistics(_Model):
    """The statistics of a period, computed in Python from the journal, the books and the
    studies, before any model writes a word (#180). Every number the narrative may use is here."""

    asset: str
    period: AnalystPeriod
    first_day: str
    last_day: str
    previous_first_day: str
    previous_last_day: str
    live: AnalystTables
    shadow: AnalystTables
    changes: list[AnalystChange]
    books: AnalystBooks
    trades: list[AnalystTrade]
    studies: list[AnalystStudy]
    missing: list[str]


class AnalystProposal(_Model):
    """A proposed change: which parameter, the change, the evidence. Only a proposal: it needs
    the owner's approval, and runs as a shadow challenger first (PRD E6)."""

    parameter: str
    change: str
    evidence: str


class AnalystNarrative(_Model):
    """What the model wrote, and the number check on it (#180).

    With `check` "passed" the three lists are the narrative. "failed": a number in it is not in
    the statistics (`unmatched`), so the lists are empty and the report is the statistics only;
    `rejected` keeps the text for the audit. "no_llm": no model answered (`reason`)."""

    check: NarrativeCheck
    model: str | None
    reason: str | None
    worked: list[str]
    failed: list[str]
    proposals: list[AnalystProposal]
    unmatched: list[str]
    rejected: str | None


# --- "I'd take this" (#203): the owner's cases and what the analyst finds about them ------------

CaseSide = Literal["long", "short"]
CaseField = Literal["tf", "candle", "side", "entry", "stop", "target", "note"]
CASE_NOTE_MAX = 500
"""The longest note a case keeps, in characters."""


class CaseInput(_Model):
    """The body of `POST /api/cases` and `PUT /api/cases/{id}`: one candle the owner tagged on a
    chart ("I'd take this") and the plan, all prices optional. Any other key is refused.

    `candle` is the candle's start (UTC) on the `tf` chart; the case's moment is its close.
    Long: stop < entry < target; short: the other way round. The note is free text, at most
    500 characters. Nothing here is ever sent outside this machine, and the bot never reads it."""

    tf: Timeframe
    candle: UtcTime
    side: CaseSide
    entry: float | None
    stop: float | None
    target: float | None
    note: str


class CaseData(_Model):
    """One case of the cases journal (`cases.json`), as saved: the input, its id and times."""

    id: str
    tf: Timeframe
    candle: UtcTime
    side: CaseSide
    entry: float | None
    stop: float | None
    target: float | None
    note: str
    created_at: UtcTime
    updated_at: UtcTime


class CaseList(_Model):
    """`GET /api/cases` (and the answer to a write): every case, the newest candle first.

    `writable` is false when the monitor cannot write the cases folder (not mounted writable):
    the page then lists them and cannot save. `problem` says why the journal could not be read."""

    asset: str
    cases: list[CaseData]
    writable: bool
    problem: str | None


class CaseProblem(_Model):
    """Why one field of a case is refused."""

    field: CaseField
    message: str


class CaseRefusal(_Model):
    """The `detail` of a 422 from `POST` or `PUT /api/cases`: why, and nothing was written."""

    message: str
    problems: list[CaseProblem]


class CaseFeatures(_Model):
    """A case's features at its moment (the close of its candle), from the bars closed by then
    only (no look-ahead). Null: not known (no sigma that day, no aggressor side, no walls...).

    `from_open_pct` / `from_open_sigma`: the price against the UTC day's open, in % and in the
    day's sigma (implied: the recorded sigma, else DVOL / sqrt(365)). `beyond_1sigma`: the day
    had already traded beyond +1 sigma ("above"), -1 sigma ("below"), both, or "no".
    `sweep_*`: a wick through a level in the last 5 minutes that the close took back (a long's
    level below, a short's above): the level, its kind ("open -1.5 %", "the day's low"), how far
    past it the wick went (bp) and how many 30 s bars ago the extreme was. `buy_share_pct` and
    `delta_btc`: the aggression over the last 5 minutes; `candle_delta_btc` the tagged candle's.
    `volume_ratio`: the last 5 minutes' volume per bar over the 2 hours' before. `trend`: up
    (EMA 9 > SMA 20 on 5 min and the close above the session VWAP), down (both the other way),
    else mixed. `bot`: what the bot's journal says it did then."""

    moment: UtcTime
    source: str
    price: float
    day_open: float
    from_open_pct: float
    sigma_pct: float | None
    from_open_sigma: float | None
    beyond_1sigma: str | None
    sweep_level: float | None
    sweep_kind: str | None
    sweep_depth_bp: float | None
    reclaim_bars: int | None
    buy_share_pct: float | None
    delta_btc: float | None
    candle_delta_btc: float | None
    volume_ratio: float | None
    ema9: float | None
    sma20: float | None
    vwap: float | None
    trend: str
    session: str
    regime: str | None
    wall_above: float | None
    wall_below: float | None
    dom: str | None
    bot: str


class CasePlan(_Model):
    """The case's plan as replayed: a market entry at the next 30 s open, the stop `stop_bp`
    away (the case's, at least the 25 bp minimum: `stop_bp_case` is what the owner set), the
    whole position out at `target_r` R (the case's target, else 2 R), taker fees on every fill."""

    side: CaseSide
    entry: float
    stop_bp_case: float
    stop_bp: float
    target_r: float
    notes: list[str]


class CaseMoment(_Model):
    """One similar moment in history and the case's plan replayed on it (R net of fees; null:
    no bar left to enter on). `sample`: the older or the newer half of the moments by time."""

    time: UtcTime
    source: str
    distance: float
    from_open_pct: float
    from_open_sigma: float | None
    sweep_depth_bp: float | None
    session: str
    trend: str
    r: float | None
    r_gross: float | None
    exit: str | None
    sample: Literal["older", "newer"]


class CaseResult(_Model):
    """The replayed plan over a set of moments: the counts, the win rate, the expectancy in R
    net of fees, the same before fees, the fees' mean cost in R and the total."""

    key: str
    count: int
    wins: int
    losses: int
    win_rate_pct: float | None
    expectancy_r: float | None
    gross_r: float | None
    fees_r: float | None
    total_r: float | None


class CaseStudy(_Model):
    """One case studied: its features, its pattern, the similar moments found and its plan
    replayed on each, with the results by sample and by source. `candidates` is how many past
    moments passed the pattern's rule before the nearest were taken."""

    case: CaseData
    features: CaseFeatures | None
    pattern: str | None
    plan: CasePlan | None
    candidates: int
    moments: list[CaseMoment]
    results: list[CaseResult]
    missing: list[str]


class ShadowHypothesis(_Model):
    """A pattern at least `min_cases` cases share, proposed as a shadow setup: only a proposal,
    the owner approves it, and it runs in shadow mode first (no order)."""

    pattern: str
    cases: list[str]
    result: CaseResult
    proposal: str


class AnalystCases(_Model):
    """The owner's cases studied (#203): how moments are matched (`method`), the history read
    (`pools`), each case's study, and the shadow hypotheses. Computed in code; no model writes
    about it, so no number here can be invented."""

    method: str
    pools: list[str]
    min_cases: int
    studies: list[CaseStudy]
    hypotheses: list[ShadowHypothesis]
    missing: list[str]


# --- BTC and traditional markets (#217): rolling correlations and a regime flag ---------------

MarketRegime = Literal["coupled", "decoupled", "inverse"]
"""BTC's 30-day correlation with the Nasdaq-100: >= +0.5 coupled, <= -0.5 inverse, else
decoupled."""
MarketFlagKind = Literal["cross", "jump"]
"""cross: the 30-day correlation with the Nasdaq-100 crossed +0.5 or -0.5; jump: it moved by more
than 0.3 in 10 US trading days (2 weeks)."""
MarketReturns = Literal["log", "change"]
"""How a series' daily move is measured: log return, or the change in points (a yield)."""


class MarketPoint(_Model):
    """One US close: BTC's rolling 30- and 90-day correlations with a series (null while the
    window is short)."""

    day: str
    corr_30: float | None
    corr_90: float | None


class MarketSeries(_Model):
    """One traditional market against BTC: its source, its last close and the correlations of
    daily moves on US trading days, current (`day`) and over the window (`points`)."""

    id: str
    label: str
    source: str
    returns: MarketReturns
    last_close_day: str | None
    last_value: float | None
    day: str | None
    """The last US close with a correlation: the series' own last close BTC is known at."""
    corr_30: float | None
    corr_90: float | None
    points: list[MarketPoint]


class MarketFlag(_Model):
    """A regime flag on BTC's 30-day correlation with the Nasdaq-100."""

    day: str
    kind: MarketFlagKind
    corr_30: float
    change: float | None
    """For a jump: the move over the 10 US trading days before `day`."""
    text: str


class MarketBigMove(_Model):
    """A US trading day the Nasdaq-100 moved more than 2 % and BTC's move the same day (US close
    to US close)."""

    day: str
    nasdaq_pct: float
    btc_pct: float | None


class MarketBigMoves(_Model):
    """The same-day reaction to large equity moves over the window."""

    threshold_pct: float
    days: int
    same_direction: int
    """Days BTC moved the same way as the Nasdaq-100."""
    btc_median_down_pct: float | None
    """BTC's median move on the days the Nasdaq-100 fell more than the threshold."""
    btc_median_up_pct: float | None
    moves: list[MarketBigMove]


class MarketSummary(_Model):
    """BTC and traditional markets (#217), written by `adl-research markets` into the research
    store (`cross_asset/summary.json`): computed in code, read only by the monitor and the
    analyst, never by the bot."""

    generated_at: UtcTime
    method: str
    first_day: str | None
    as_of: str | None
    """The last US close with BTC's correlation to the Nasdaq-100."""
    btc_source: str
    series: list[MarketSeries]
    beta_30: float | None
    beta_90: float | None
    """BTC's beta to the Nasdaq-100 (daily log returns, 30 and 90 US trading days)."""
    regime: MarketRegime | None
    regime_since: str | None
    flags: list[MarketFlag]
    big_moves: MarketBigMoves
    missing: list[str]


class MarketData(_Model):
    """`GET /api/research/markets`: the summary and how old it is. Stale when its last US close
    is more than 3 US trading days old; `found` false when the job has not written one."""

    found: bool
    summary: MarketSummary | None
    trading_days_old: int | None
    stale: bool
    problem: str | None


class AnalystMarkets(_Model):
    """The week's "BTC and markets" (#217): the regime now, the flags raised in the week, and
    the large equity moves of the week. Null in a day's report."""

    as_of: str | None
    stale: bool
    regime: MarketRegime | None
    regime_since: str | None
    corr_30: float | None
    corr_90: float | None
    beta_90: float | None
    series: list[MarketSeries]
    """The current values, without the points."""
    flags: list[MarketFlag]
    big_moves: list[MarketBigMove]
    missing: list[str]
    cycle: str | None = None
    """The halving-cycle label (#232): "Cycle phase: bear since ... · halving 2024-04-20 + 32
    months, cycle year 3 of 4 · ETF era"; null in a report written before it."""


class AnalystTakeover(_Model):
    """One takeover (PRD E9, decision item 6): the owner's path beside the bot's own, from the
    takeover on (`analyst/takeovers.py`). P&L in BTC net of the exits' fees, of the position
    held at the takeover (the entries' fees were paid before it, on both paths); `mae_pts` the
    furthest the price went against it from the takeover price while held; `risk_btc` the most
    it had at risk to its stops. A figure not known is null, and `missing` says why."""

    trade_id: str
    setup: str
    side: TradeSide
    reason: str
    note: str | None
    taken_over_at: UtcTime
    takeover_price: float | None
    owner_closed_at: UtcTime | None
    owner_pnl_btc: float | None
    owner_pnl_b_pct: float | None
    owner_mae_pts: float | None
    owner_risk_btc: float | None
    owner_duration_s: float | None
    bot_closed_at: UtcTime | None
    bot_pnl_btc: float | None
    bot_pnl_b_pct: float | None
    bot_mae_pts: float | None
    bot_risk_btc: float | None
    bot_duration_s: float | None
    difference_btc: float | None
    """The owner's P&L less the bot path's: positive, the owner did better."""
    better: Literal["owner", "bot", "same"] | None
    missing: list[str]


class AnalystTakeoverGroup(_Model):
    """The takeovers of one reason, or of one setup, both paths ended (`compared`)."""

    key: str
    count: int
    compared: int
    owner_better: int
    bot_better: int
    owner_pnl_btc: float
    bot_pnl_btc: float
    difference_btc: float
    difference_b_pct: float | None


class AnalystTakeovers(_Model):
    """The period's takeovers, owner vs bot path, grouped by reason and by setup; `proposals`
    the shadow hypotheses (at least `min_cases` takeovers of one reason and setup where the
    owner's path did better): only proposals, the owner approves them."""

    method: str
    cases: list[AnalystTakeover]
    by_reason: list[AnalystTakeoverGroup]
    by_setup: list[AnalystTakeoverGroup]
    min_cases: int
    proposals: list[str]
    missing: list[str]


class AnalystReport(_Model):
    """`GET /api/analyst/reports/{id}`: one report, `reports/analyst/<id>.json` (#180).

    `id` is the last day (`2026-12-19`) for a day's report, `2026-12-19-week` for the week
    ending that day."""

    id: str
    period: AnalystPeriod
    day: str
    generated_at: UtcTime
    statistics: AnalystStatistics
    narrative: AnalystNarrative
    cases: AnalystCases | None = None
    """The owner's cases studied (#203); null in a report written before, or with no cases."""
    markets: AnalystMarkets | None = None
    """BTC and traditional markets (#217), in the week's report; null in a day's."""
    takeovers: AnalystTakeovers | None = None
    """The owner's takeovers of bot trades (PRD E9): null with none in the period."""


class AnalystReportSummary(_Model):
    """One row of the Research page's list of reports."""

    id: str
    period: AnalystPeriod
    day: str
    generated_at: UtcTime
    check: NarrativeCheck
    live_trades: int
    shadow_trades: int
    live_expectancy_r: float | None
    shadow_expectancy_r: float | None
    proposals: int
    cases: int = 0
    """How many of the owner's cases the report studies (#203)."""


class AnalystReportList(_Model):
    """`GET /api/analyst/reports`: the reports, newest first. `found` is false when the
    reports folder does not exist (the analyst never ran, or the wrong `--reports-root`);
    `unreadable` names the files that could not be read."""

    reports: list[AnalystReportSummary]
    found: bool
    unreadable: list[str]


ANALYST_EXPORTED: tuple[type[BaseModel], ...] = (
    AnalystGroup,
    AnalystTables,
    AnalystChange,
    AnalystTrade,
    AnalystFinding,
    AnalystStudy,
    AnalystBooks,
    AnalystStatistics,
    AnalystProposal,
    AnalystNarrative,
    CaseInput,
    CaseData,
    CaseList,
    CaseProblem,
    CaseRefusal,
    CaseFeatures,
    CasePlan,
    CaseMoment,
    CaseResult,
    CaseStudy,
    ShadowHypothesis,
    AnalystCases,
    MarketPoint,
    MarketSeries,
    MarketFlag,
    MarketBigMove,
    MarketBigMoves,
    MarketSummary,
    MarketData,
    AnalystMarkets,
    AnalystTakeover,
    AnalystTakeoverGroup,
    AnalystTakeovers,
    AnalystReport,
    AnalystReportSummary,
    AnalystReportList,
)
"""The Research page's models (#180), declared after `SETTINGS_EXPORTED`."""
# --- GET /api/shadow (#178): defended levels in shadow mode ---------------------------------------

ShadowSignalStatus = Literal["new", "entered", "skipped", "expired", "invalidated"]
"""new: waiting for its entry; entered: its shadow trade started; skipped: not traded (another
shadow trade open or waiting, or against the gamma rule without a high score); expired: no 30 s
close beyond its entry stop in time; invalidated: a close beyond its stop first."""
LevelKind = Literal["support", "resistance"]
ShadowSignName = Literal["absorption", "dom refill", "delta turning"]
ShadowExitLabel = Literal[
    "stop",
    "break-even",
    "trail",
    "partial",
    "no breakout",
    "target",
    "time stop",
    "max time",
    "exit 1",
    "exit 2",
    "exit 3",
    "exit 4",
    "trailed target",
    "reversal exit",
    "live exit",
    "first exit",
    "exit",
    "X5 signal",
    "runner exit",
    "live close",
]
"""A defended level's exits, then the sweep reclaim's ladder steps 1-4 (#204, E4 §6), then the
flow exits' (#248): the trailed last target, the reversal (every slice and the runner), and the
slices that followed the live exits; then the edge first exit's (PRD v3.43): its first resting
exit, the later ones, X5's 30 s exception, the runner, and the live trade's close-all (with
"stop" at full risk and "break-even" after the first exit)."""
ShadowSetup = Literal[
    "defended level",
    "sweep reclaim",
    "pullback slice",
    "flow exit",
    "edge first exit",
    "sigma defence",
    "phase A",
]
"""Which shadow hypothesis made the signal: a defended level (#178), a sweep reclaim (#204), a
pullback slice added to the live trade (#222: trades only, no signal listed), the flow exits
on the live trade (#248: the flow-trailed last target and the exit on reversal; trades only),
the range edge as the first target of a continuation pullback (PRD v3.43: the live trade's exits
with the first one at the entry range's far edge; trades only), or the direction shadows (PRD
v3.48): "sigma defence" (the wall's defence when its range is within one width of a ±1 or ±2
sigma level) and "phase A" (the live decision only in Wyckoff phase A), each its own trade on
today's rules, simulated (trades, and their decisions in `ShadowDay.decisions`)."""
ShadowVerdict = Literal["enter", "build goes on", "stand aside", "shadow trade open"]
"""What a direction shadow did at a decision (PRD v3.48): opened its trade, kept its build
going (the same side again), stood aside, or decided a side while its own trade still held
slices (one trade at a time, as the live bot)."""
ShadowExtremeType = Literal["day extreme", "open %", "sigma", "wall edge", "previous day"]
"""The extremes a sweep may take (#204, `shadow/sweep.py`)."""


class ShadowSign(_Model):
    """One flow sign of a defended level: its name, its numbers in words, its score points."""

    name: ShadowSignName
    text: str
    points: float


class ShadowSweep(_Model):
    """A sweep reclaim's evidence (#204): what it swept and how it came back.

    `types` the kinds of extreme swept; `sweep_*` the sweep candle (its start, high, low);
    `after` how many candles after it the reclaim closed (0: the same candle); `beyond_bp` how far
    beyond the level the sweep's extreme went; `close_fraction` where the reclaim candle closed in
    its range, from our side (1: at the high for a long); `ours` and `theirs` the aggression in its
    seconds (`flow` "seconds"), else in the candle (`flow` "candle"), USD; `day_pct` and
    `day_sigma` the sweep's extreme from the open (null: no sigma known); `beyond_one_sigma`
    whether that was beyond ±1 sigma.
    """

    types: list[ShadowExtremeType]
    sweep_start: UtcTime
    sweep_high: float
    sweep_low: float
    after: int
    beyond_bp: float
    close_fraction: float
    ours: float
    theirs: float
    flow: Literal["seconds", "candle"]
    day_pct: float | None
    day_sigma: float | None
    beyond_one_sigma: bool | None


class ShadowSignalData(_Model):
    """A shadow signal found on a 30 s close: shadow mode, never an order.

    `setup` says which: a defended level (E4 §8, #178) or a sweep reclaim (#204), whose `sweep`
    carries its evidence (null for a defended level). For a sweep, `level` is the swept level,
    `kind` support for a sweep below it (a long), `tests` 1 and `test_times` the sweep candle's
    start, `extreme` the sweep's extreme and `rejection_*` the reclaim candle.

    `time` is the rejection candle's end; `test_times` the start of each rejected test;
    `extreme` the defended extreme (the tests' lowest low, a resistance's highest high);
    `trigger` the entry stop beyond the rejection candle, `stop` the shadow trade's stop and
    `target` the runner's next level (null when the signal was not traded). `score` 0-100;
    `reason` names the level, the tests and the flow signs with their numbers.
    """

    id: str
    time: UtcTime
    status: ShadowSignalStatus
    why: str | None
    setup: ShadowSetup
    sweep: ShadowSweep | None
    side: TradeSide
    kind: LevelKind
    level: float
    level_names: list[str]
    tests: int
    test_times: list[UtcTime]
    extreme: float
    score: float
    reason: str
    signs: list[ShadowSign]
    rejection_start: UtcTime
    rejection_high: float
    rejection_low: float
    trigger: float | None
    stop: float | None
    target: float | None
    inside_wall_range: bool
    against_gamma: bool
    regime: str | None


class ShadowExitData(_Model):
    """One hypothetical exit: `fraction` of the trade's size at `price`, worth `r` R."""

    time: UtcTime
    label: ShadowExitLabel
    price: float
    fraction: float
    r: float
    note: str | None


class ShadowTradeData(_Model):
    """A hypothetical trade of a shadow setup (`setup`), never in the books (shadow mode).

    `risk` is R in USD (entry to the initial stop); `stop` the stop now (break-even, trailed).
    `amount_usd` is the size it would have had (0: no B that day), `size_note` why. The result,
    once closed, in R and in BTC after Deribit's taker fees (inverse: amount x (1/entry -
    1/exit)); null while open, and in BTC with no size.
    """

    id: str
    setup: ShadowSetup
    side: TradeSide
    status: TradeStatus
    signal_time: UtcTime
    entry_time: UtcTime
    entry: float
    stop: float
    initial_stop: float
    risk: float
    amount_usd: float
    size_note: str
    score: float
    target: float | None
    runner: bool
    exits: list[ShadowExitData]
    result_r: float | None
    result_btc: float | None
    fees_btc: float | None
    live_trade: int | None = None
    """The live trade a shadow of its exits follows (the flow exits, the edge first exit)."""
    first_exit: float | None = None
    """The edge first exit (PRD v3.43): the shadow's first exit as it rests (the edge, or the
    ladder's when the edge does not apply); null once taken or with none."""
    first_exit_levels: list[str] | None = None
    live_first_exit: float | None = None
    """The live trade's first exit at the same plan, for the comparison."""
    first_exit_at: UtcTime | None = None
    """When the shadow's first exit filled (null: not yet, or never)."""
    first_exit_fill: float | None = None
    break_even_at: UtcTime | None = None
    """When the shadow's stops reached the break-even that pays the fees."""
    regime: str | None = None
    """The direction shadows (PRD v3.48): the gamma regime at the decision, and the decision's
    sigma level, its band (the review's split) and its Wyckoff phase."""
    sigma_level: str | None = None
    sigma_band: str | None = None
    wyckoff_phase: str | None = None
    decision_reason: str | None = None


class ShadowDecisionData(_Model):
    """One direction shadow's decision beside the live one at a 5-minute close (PRD v3.48).

    Written at a close at a wall range or a live look-to. `side` null: it stood aside; `opens` the
    shadow trade it opened (its `ShadowTradeData.id`). `live_*` the live decision at the same close
    (`live_trade` the trade it opened, `live_blocked` why it did not). The sigma distance from the
    decision's wall range to the day's nearest ±1 / ±2 sigma level (`sigma_level` +1 sigma...,
    `sigma_widths` in range widths, 0 inside, `sigma_bp` from the range's middle) and the Wyckoff
    phase; null when not known (`sigma_missing` says why), never a zero."""

    time: UtcTime
    setup: ShadowSetup
    side: TradeSide | None
    verdict: ShadowVerdict
    reason: str
    opens: str | None
    live_action: str
    live_rule: str | None
    live_reason: str
    live_trade: int | None
    live_blocked: str | None
    regime: str | None
    sigma_level: str | None
    sigma_widths: float | None
    sigma_bp: float | None
    sigma_band: str | None
    sigma_missing: str | None
    wyckoff_phase: str | None
    wyckoff_event: str | None


class ShadowDay(_Model):
    """`GET /api/shadow?date=YYYY-MM-DD`: the day's defended-level signals and shadow trades.

    Read only from the bot's journal (its `shadow` lines). `journal_found` is false when the
    journal's directory does not exist. `signals` by time; `trades` those entered that day or
    with an exit that day, by entry time. `touch_pct` and `delta_turn_seconds` are the detector's
    active settings (#182): a level's tolerance is `level x touch_pct / 100`, and a delta turn is
    read in the rejection candle's last `delta_turn_seconds`. `absorption_volume_ratio` (#201) is
    how many times the average the aggression into a price must be for an absorption.
    """

    asset: str
    day: str
    journal_found: bool
    signals: list[ShadowSignalData]
    trades: list[ShadowTradeData]
    as_of: UtcTime
    touch_pct: float
    delta_turn_seconds: int
    absorption_volume_ratio: float
    decisions: list[ShadowDecisionData] = []
    """The direction shadows' decisions of the day (PRD v3.48), by time, both setups."""


SHADOW_EXPORTED: tuple[type[BaseModel], ...] = (
    ShadowSign,
    ShadowSweep,
    ShadowSignalData,
    ShadowExitData,
    ShadowTradeData,
    ShadowDecisionData,
    ShadowDay,
)
"""The shadow signals and trades (#178, the monitor's #179), declared after `ANALYST_EXPORTED`."""


# --- GET /api/volume-profile (#247): the anchored VPVR on the 5-minute chart ----------------


class VolumeBinData(_Model):
    """One price bin of the volume profile: its bounds, the aggressors' buy and sell volume
    (USD, each 30 s candle's spread evenly across its high-low) and buy minus sell."""

    low: float
    high: float
    buy: float
    sell: float
    delta: float


class VolumeProfileData(_Model):
    """`GET /api/volume-profile`: the anchored volume profile now (#247), from the closed 30 s
    candles since the anchor (no look-ahead), recomputed on each request from the same stores
    and the same pure module the bot journals it with (`data/volume_profile.py`).

    `found` false: no closed 5-minute candle yet (every other field null or empty). The anchor is
    the 5/5 swing where the move started (`anchor_kind`, the wall ranges crossed since), or the
    UTC day's open. `poc` is the bin with the most volume (its middle), `va_low`-`va_high` the 70 %
    value area, `node_low`-`node_high` the high-volume node nearest the entry range, `position`
    the last close against it. Recorded and drawn only: no rule reads it.

    #390: `GET /api/volume-profile/day` sends the same shape for the UTC day (anchor "day
    open", 00:00 UTC), with no node (`node_low`, `node_high` and `position` null): the DOM's left
    column draws its buy minus sell per price. #396: its POC and value area follow the anchored
    profile's rule; the DOM and the 5 min and 30 s charts draw either profile or both, and both
    routes take `at` (the trade playback's time).
    """

    asset: str
    as_of: UtcTime
    found: bool
    anchor_time: UtcTime | None
    anchor_price: float | None
    anchor_kind: VpAnchorKind | None
    ranges_crossed: int | None
    close: float | None
    bin: float | None
    poc: float | None
    va_low: float | None
    va_high: float | None
    node_low: float | None
    node_high: float | None
    position: VpPosition | None
    bins: list[VolumeBinData]


VOLUME_PROFILE_EXPORTED: tuple[type[BaseModel], ...] = (VolumeBinData, VolumeProfileData)
"""The volume profile's models (#247), declared after `SHADOW_EXPORTED`."""

MANUAL_EXPORTED: tuple[type[BaseModel], ...] = (
    ManualOrderData,
    ManualTradeData,
    ManualBookData,
    BotAutoData,
    TakenOverData,
    ManualStateData,
    BotOrderData,
    BotOrdersData,
    ManualResult,
    ManualOrderRequest,
    ManualMoveRequest,
    ManualCancelRequest,
    BotAutoRequest,
    BotTakeOverRequest,
    TakeoverReasonRequest,
    ManualSession,
)
"""Manual trading from the monitor (#269), declared after `VOLUME_PROFILE_EXPORTED`. Its message
`ManualStateMessage` is in `EXPORTED` with the other `/ws/market` messages."""


TradeTargetAction = Literal["place", "move", "cancel", "skip", "fill"]
"""What happened to an exit step's resting limit (#321): the bot's `exit order` `action`, or a
`fill` of that order."""


class TradeTargetChange(_Model):
    """One change of a trade's exit target (#321), as the bot journaled it: an `exit order` line
    (`place`, `move`, `cancel`, `skip`: the guard sent nothing) or a closing `fill` of that order.
    `label` names the order (one per step); `price` the limit it rests at (a fill's: where it
    filled), `amount` the USD it rests for (a fill's: what it filled). The page rebuilds each
    target's step line from these (`lib/tradeReview.ts`)."""

    time: UtcTime
    label: str
    step: int | None
    action: TradeTargetAction
    price: float | None
    amount: float | None
    levels: list[str]
    reason: str | None


FlowStateName = Literal["for", "neutral", "turning", "against"]
"""The flow state for one direction (#325, `trading/flow_state.py`), in shadow: no rule reads it."""


class FlowStateChange(_Model):
    """One journaled change of a trade's flow state (#325): a `flow state` line.

    `time` is when the bot wrote it, `at` the end of the newest flow second it read; `previous`
    null for the trade's first reading. The risk/return left: `target` (the next resting exit),
    `stop`, `reward_pts`, `risk_pts` and `rr` (reward ÷ risk), each null when not known."""

    time: UtcTime
    at: UtcTime | None
    direction: TradeSide
    state: FlowStateName
    previous: FlowStateName | None
    score: float | None
    evidence: list[str]
    target: float | None
    stop: float | None
    reward_pts: float | None
    risk_pts: float | None
    rr: float | None


class TradeReview(_Model):
    """One past trade for the Overview's review mode (#321): `GET /api/trade-review`, read only.

    `events` are its chart marks as the live stream sends them (`TradeEventData`: the signal,
    each entry and exit at its fill, every change of its resting stops), `targets` every change
    of its exit limits. `decided_at` is the decision's close, `first_fill` and `last_fill` the
    first and last fill of an order of the trade, `closed_at` its `trade closed` line (null while
    it is open, or not in the days read). `days_read` names the UTC day files read: the day asked
    and, until the trade's first line, at most `REVIEW_DAYS_BACK` before it, plus the day after
    while it is not closed. `found` false: no line of that trade in those files."""

    asset: str
    trade_id: str
    found: bool
    side: TradeSide | None
    mode: TradingMode
    rule: str | None
    reason: str | None
    decided_at: UtcTime | None
    first_fill: UtcTime | None
    last_fill: UtcTime | None
    closed_at: UtcTime | None
    events: list[TradeEventData]
    targets: list[TradeTargetChange]
    days_read: list[str]
    as_of: UtcTime
    flow_states: list[FlowStateChange] = []
    """Its journaled flow state changes (#325), oldest first: the playback's event log."""
    taken_over_at: UtcTime | None = None
    """PRD E9: when the owner took the trade over (null: the bot managed it to its end)."""
    taken_over_price: float | None = None
    taken_over_reason: str | None = None


REVIEW_EXPORTED: tuple[type[BaseModel], ...] = (TradeTargetChange, FlowStateChange, TradeReview)
"""The trade review's models (#321), declared after `MANUAL_EXPORTED`."""


FlowLabelKind = Literal[
    "flow_for",
    "turning_against",
    "absorption_against",
    "spike_hold",
    "turning_in_favour",
    "other",
    "turn_up",
    "turn_down",
    "noise",
    "would_enter_long",
    "would_enter_short",
    "would_exit",
    "shakeout_trap",
]
"""The owner's reading of the flow at a moment. A trade's review (#326): flow for the trade;
flow turning against (should exit); absorption against; a spike only (hold); flow turning in
favour (should add); other. The Cockpit's stamp bar (#371, the market's kinds, keys 1-7): a
real turn up or down (one that holds 5 minutes); noise; I'd enter long, I'd enter short, I'd
exit (no order is ever sent); a shake-out or trap."""
REVIEW_LABEL_KINDS: frozenset[str] = frozenset(
    {
        "flow_for",
        "turning_against",
        "absorption_against",
        "spike_hold",
        "turning_in_favour",
        "other",
    }
)
"""The trade-relative kinds of a trade's review (#326)."""
MARKET_LABEL_KINDS: frozenset[str] = frozenset(
    {
        "turn_up",
        "turn_down",
        "noise",
        "would_enter_long",
        "would_enter_short",
        "would_exit",
        "shakeout_trap",
    }
)
"""The stamp bar's seven kinds (#371): the market's, with or without an open bot trade."""
FlowLabelSource = Literal["review", "live", "ask"]
"""Where a label was made: a trade's review (#326; every line written before #371), the stamp
bar on the Cockpit (#371), or the bar's random "What is this?" ask (against selection bias)."""
FlowLabelJudged = Literal["live", "hindsight"]
"""Whether the owner judged the moment live (without knowing what came next) or in hindsight
(a review, or a print retargeted more than 30 s back)."""
FlowLabelSession = Literal["asia", "europe", "us", "late_us"]
"""The sessions of #371 (BRT): Asia 21-05, Europe 05-10, US 10-18, late US 18-21; in UTC
00-08, 08-13, 13-21, 21-24. Derived from `t`, never stored."""
FLOW_LABEL_NOTE_MAX = 200
"""The longest note a flow label keeps, in characters."""
FLOW_LABEL_ID = r"^\d{8}-[0-9a-f]{12}$"
"""`20261227-0123456789ab`: the UTC day of the label's `t`, so an edit or a delete reads one day's
file only, and a random suffix."""
FlowLabelId = Annotated[str, Field(pattern=FLOW_LABEL_ID)]
TradeNumber = Annotated[str, Field(pattern=r"^\d{1,20}$")]
"""A bot trade's number (`trade_number`): digits only."""
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]


class FlowLabelAnchor(_Model):
    """The Times & Trades print a stamp was retargeted to (#371): its time, price, size, side."""

    time: UtcTime
    price: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    amount_btc: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    side: TradeSide


class FlowLabelSnapshot(_Model):
    """What the Flow card and the DOM showed at the stamp (#371): a missing value is null, never 0.

    Under the owner's filters, for audit; the recorder's per-second rows stay the features'
    source."""

    price: FiniteFloat | None = None
    """The last traded price."""
    flow_age_s: FiniteFloat | None = None
    """The flow feed's age (C10 wants at most 1.5 s)."""
    aggression_buy_btc: FiniteFloat | None = None
    aggression_sell_btc: FiniteFloat | None = None
    """The Flow card's aggression meter, each side, BTC: decayed (the page's half-life), every
    print of the meter's lower filter or more (big players and the flow tape together)."""
    gate_min_ratio: FiniteFloat | None = None
    gate_side: TradeSide | None = None
    """The entries' gate (read only): the side that met it, null when none did or no gate."""
    big_min_btc: FiniteFloat | None = None
    big_buy_btc: FiniteFloat | None = None
    big_sell_btc: FiniteFloat | None = None
    big_net_btc: FiniteFloat | None = None
    """The big players' tape over the last 5 min: orders of `big_min_btc` or more, bought,
    sold and net, BTC (not decayed; block trades left out)."""
    flow_tape_min_btc: FiniteFloat | None = None
    flow_tape_max_btc: FiniteFloat | None = None
    flow_tape_buy_btc: FiniteFloat | None = None
    flow_tape_sell_btc: FiniteFloat | None = None
    flow_tape_net_btc: FiniteFloat | None = None
    """The flow tape over the last 5 min, apart from the big players: orders in the owner's band
    (min <= size < max BTC), bought, sold and net, BTC (#371: the breakout hypothesis tests the
    two tapes agreeing)."""
    dom_bid_btc: FiniteFloat | None = None
    dom_ask_btc: FiniteFloat | None = None
    dom_imbalance: FiniteFloat | None = None
    """The DOM's top 10 levels each side, BTC, and (bid - ask) / (bid + ask)."""
    dom_added_per_s: FiniteFloat | None = None
    dom_pulled_per_s: FiniteFloat | None = None
    """The DOM's activity: liquidity added and pulled within the top 10 levels each side, as
    levels flagged per second over the last 5 s of the flow stream (the DOM's added / pulled
    flags). Null without a book, never 0 for unknown."""
    spread: FiniteFloat | None = None


class FlowLabelInput(_Model):
    """The body of `POST /api/flow-labels`: one labelled moment. Any other key is refused.

    A trade's review (#326, `source` "review"): the trade, its direction, the playback time `t`
    and a review kind. The Cockpit's stamp bar (#371, `source` "live" or "ask"): `t` is the flow
    stream's server time, one of the seven market kinds, the open bot trade and its direction
    when there is one (both or neither), what the screen showed (`snapshot`), the print it was
    retargeted to (`anchor`), and `stale` when the flow was 1-10 s old.

    With `id`, that label's `label` and `note` change (everything else stays)."""

    id: FlowLabelId | None = None
    trade: TradeNumber | None = None
    direction: TradeSide | None = None
    t: UtcTime
    label: FlowLabelKind
    note: Annotated[str, Field(max_length=FLOW_LABEL_NOTE_MAX)] = ""
    source: FlowLabelSource = "review"
    judged: FlowLabelJudged = "hindsight"
    anchor: FlowLabelAnchor | None = None
    snapshot: FlowLabelSnapshot | None = None
    stale: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> "FlowLabelInput":
        if (self.trade is None) != (self.direction is None):
            raise ValueError("trade and direction go together: both or neither")
        if self.source == "review":
            if self.trade is None:
                raise ValueError("a review's label names its trade")
            if self.label not in REVIEW_LABEL_KINDS:
                raise ValueError(f"{self.label} is not a review's label")
        elif self.label not in MARKET_LABEL_KINDS:
            raise ValueError(f"{self.label} is not a stamp bar's label")
        if self.source == "ask" and self.judged != "live":
            raise ValueError("an ask's answer is judged live")
        return self


class FlowLabel(_Model):
    """One flow label as saved: a JSON line of the day file of its `t` (UTC).

    Lines written before #371 have no `source`, `judged`, `anchor`, `snapshot`, `stale` or
    `case`: they read as a review's, judged in hindsight. `case` is the ★ case an "I'd enter"
    stamp made (#371)."""

    id: FlowLabelId
    trade: TradeNumber | None
    direction: TradeSide | None
    t: UtcTime
    label: FlowLabelKind
    note: str
    created_at: UtcTime
    updated_at: UtcTime
    source: FlowLabelSource = "review"
    judged: FlowLabelJudged = "hindsight"
    anchor: FlowLabelAnchor | None = None
    snapshot: FlowLabelSnapshot | None = None
    stale: bool = False
    case: str | None = None


class FlowLabelList(_Model):
    """`GET /api/flow-labels?trade=&from=&to=` (#326): the trade's labels, oldest `t` first.

    `days_read` names the UTC day files read (the days of the window asked, at most
    `FLOW_LABEL_DAYS`); `writable` false when the labels' folder is read only here."""

    asset: str
    trade: str
    labels: list[FlowLabel]
    days_read: list[str]
    writable: bool


class FlowLabelSessionCount(_Model):
    session: FlowLabelSession
    count: int


class FlowLabelKindCount(_Model):
    label: FlowLabelKind
    count: int


class FlowLabelCoverage(_Model):
    """`GET /api/flow-labels/coverage` (#371): the last 30 days' labels by session and kind.

    Every label of the last `days` UTC day files (`first_day` to `last_day`), by the session of
    its `t`; `live` counts the stamp bar's and the asks' labels. Cached by the monitor and
    updated on each write."""

    asset: str
    days: int
    first_day: str
    last_day: str
    total: int
    live: int
    sessions: list[FlowLabelSessionCount]
    kinds: list[FlowLabelKindCount]
    writable: bool


FLOW_LABEL_EXPORTED: tuple[type[BaseModel], ...] = (
    FlowLabelAnchor,
    FlowLabelSnapshot,
    FlowLabelInput,
    FlowLabel,
    FlowLabelList,
    FlowLabelSessionCount,
    FlowLabelKindCount,
    FlowLabelCoverage,
)
"""The flow labels' models (#326, #371), declared after `REVIEW_EXPORTED`."""


# --- GET /api/xmarkets (#328): cross-asset bars from Binance's TradFi perpetuals --------------

XmarketInterval = Literal["1m", "30s"]


class XmarketBarData(_Model):
    """One cross-asset bar (#328): the index price's OHLC and its update count, the last mark
    and funding rate, the traded price's OHLC, volume (base asset), quote volume and trades.
    A price is null when nothing was published or traded in the bar: missing, never copied.
    `in_session`: the underlying market was open (the NYSE cash session for the ETFs, FX hours,
    CME hours for gold and oil); `us_cash` and `fx_hours` on every bar. `source`: live, rest
    (the backfill) or live+rest."""

    start: UtcTime
    index_open: float | None
    index_high: float | None
    index_low: float | None
    index_close: float | None
    index_updates: int
    mark_close: float | None
    funding_rate: float | None
    last_open: float | None
    last_high: float | None
    last_low: float | None
    last_close: float | None
    volume: float | None
    quote_volume: float | None
    trades: int | None
    in_session: bool
    us_cash: bool
    fx_hours: bool
    source: str


class XmarketDxyBar(_Model):
    """One synthetic DXY bar (#328): its log level at the legs' index open and close. Use the
    differences (log returns), never the level; see `caveat`."""

    start: UtcTime
    open: float
    close: float
    in_session: bool


class XmarketsData(_Model):
    """`GET /api/xmarkets` (#328): one symbol's bars starting in [from, to), oldest first, read
    only. `symbol` DXY: the synthetic dollar index in `dxy` (from the three FX legs' index
    bars), with its `caveat`; `bars` is then empty. `found` false: no bar in the window."""

    symbol: str
    market: str
    interval: XmarketInterval
    found: bool
    bars: list[XmarketBarData]
    dxy: list[XmarketDxyBar]
    caveat: str | None
    as_of: UtcTime


XMARKETS_EXPORTED: tuple[type[BaseModel], ...] = (XmarketBarData, XmarketDxyBar, XmarketsData)
"""The cross-asset bars' models (#328), declared after `FLOW_LABEL_EXPORTED`. `XmarketsStatus` is in
`EXPORTED`, with `Health`."""


class FlowStateReading(_Model):
    """The flow state for one direction now (#325, `trading/flow_state.py`), in shadow.

    `score` in [-1, 1] (> 0: the flow is for that direction), `evidence` the reasons, `at` the
    end of the newest flow second read. `effective_usd`: the effective aggression over 5, 15 and
    30 s (net aggression times the price response, > 0 for that direction), USD; `net_usd` and
    `price_change` the 15 s window's; `dom_bias` null when the book was not known."""

    direction: TradeSide
    state: FlowStateName
    score: float
    evidence: list[str]
    at: UtcTime
    effective_usd: list[float]
    net_usd: float
    price_change: float
    absorption: bool
    dom_bias: float | None
    against_growing: bool
    spike: bool


class FlowStateNow(_Model):
    """`GET /api/flow-state` (#325): both directions' flow state from the recorder's last seconds.

    `newest_end` is the end of the newest flow second read (null: none recorded); `stale` is
    true when it is more than 1.5 s old (C10), or missing. A direction is null when its window
    has too few known seconds to be read (a gap stays a gap). The page shows the open trade's
    side, or both when flat."""

    asset: str
    as_of: UtcTime
    newest_end: UtcTime | None
    stale: bool
    buy: FlowStateReading | None
    sell: FlowStateReading | None


FLOW_STATE_EXPORTED: tuple[type[BaseModel], ...] = (FlowStateReading, FlowStateNow)
"""The live flow state's models (#325), declared after `XMARKETS_EXPORTED`."""


REPLAY_MAX_SPAN_S = 300
"""The longest span one `GET /api/replay/book-tape` serves (#330): 5 minutes."""


class ReplayBook(_Model):
    """The DOM as it stood at `time` (#330): the best 10 levels per side, best first.

    Sizes in the coin, as the flow recorder kept them at the end of each second (`FlowRow`)."""

    time: UtcTime
    bids: list[Level]
    asks: list[Level]


class RecordedSpan(_Model):
    """[start, end): the flow recorder ran and kept the raw messages (#330)."""

    start: UtcTime
    end: UtcTime


class BookTapeReplay(_Model):
    """`GET /api/replay/book-tape?from=&to=` (#330): a past span's recorded DOM and trades.

    At most `REPLAY_MAX_SPAN_S` a call, for the trade playback.

    - `books`: one per second whose book was known, stamped with the second's end, in
      [start, end); a second with no book (not recorded, or a sequence gap) is missing, never a
      copy of the one before.
    - `trades`: the trades of [start, end) from the raw messages, oldest first, as the live tape
      sends them.
    - `recorded`: where raw messages were kept, by whole seconds (a gap of more than 2 s splits
      a span): outside them there is no recorded book or tape for the time."""

    asset: str
    start: UtcTime
    end: UtcTime
    tick_size: float
    recorded: list[RecordedSpan]
    books: list[ReplayBook]
    trades: list[TapeTrade]


REPLAY_EXPORTED: tuple[type[BaseModel], ...] = (ReplayBook, RecordedSpan, BookTapeReplay)
"""The DOM and tape replay's models (#330), declared after `FLOW_STATE_EXPORTED`."""


# --- GET /api/level-memory (#348): each flow event kept at its price ----------------------------

LevelMemoryKind = Literal["absorbed", "delta turned", "defended", "iceberg", "pulled"]
"""The DOM's level memory marks (#348): ⊠ absorbed, ↺ delta turned, S defended, ◇ iceberg?,
⇣ pulled."""
LevelMemorySource = Literal["live", "journal", "book"]
"""Where an event comes from: the shadow's live marks (#197), the journal's shadow signals
(#178), the book's pulled flag (`flow.py`)."""
LevelOutcome = Literal["held", "broke", "testing"]


class LevelRevisit(_Model):
    """A return of the price to a level (#348).

    `at` is the 30 s candle's start when it came back; it `held` (left again on the event's
    side), it `broke` (traded through), or it is still `testing` it."""

    at: UtcTime
    outcome: LevelOutcome


class LevelMemoryEvent(_Model):
    """One event kept at its price (#348).

    `time` is when it began, `last` the latest moment it describes (a live mark that went on,
    pulls that added up); `side` support (the bids') or resistance (the asks'). `text` its
    figures in words, as the detector or the book gave them. `revisits` the newest ones (at most
    10), `revisit_count` all of them; `checked_until` the end of the last 30 s candle read for
    them (null: none read since the event, so no revisit is known yet)."""

    id: str
    kind: LevelMemoryKind
    source: LevelMemorySource
    time: UtcTime
    last: UtcTime
    price: float
    side: LevelKind
    text: str
    revisits: list[LevelRevisit]
    revisit_count: int
    checked_until: UtcTime | None


class LevelMemoryLevel(_Model):
    """A `level_usd` wide level (its lower edge) with its events, newest first (at most 4)."""

    price: float
    events: list[LevelMemoryEvent]


class LevelMemoryData(_Model):
    """`GET /api/level-memory` (#348): the flow events of the last 5 UTC days, by level.

    Computed from the events the monitor already has (`monitor/level_memory.py`), never invented:
    the live marks and pulls are kept on disk for 5 days (owner, 2026-12-28) and known from
    `live_since` (this monitor's start, or the earliest one kept from before a restart; null:
    none kept; while the monitor was down nothing was seen), the journal's from 00:00 UTC four
    days back (`since`). Revisits are read from the 30 s candles up to
    `candles_until` (null: no candle recorded), with the display's bands in basis points of the
    level: `near_bp` touches it, `away_bp` has left it, `break_bp` through it broke it. Levels
    highest price first."""

    asset: str
    as_of: UtcTime
    since: UtcTime
    live_since: UtcTime | None
    candles_until: UtcTime | None
    level_usd: float
    near_bp: float
    away_bp: float
    break_bp: float
    levels: list[LevelMemoryLevel]


LEVEL_MEMORY_EXPORTED: tuple[type[BaseModel], ...] = (
    LevelRevisit,
    LevelMemoryEvent,
    LevelMemoryLevel,
    LevelMemoryData,
)
"""The DOM's level memory (#348), declared after `REPLAY_EXPORTED`."""


class EntryGateData(_Model):
    """`GET /api/entry-gate` (#347): the entries' flow gate as the bot reads it, for the Flow
    card's "Gate 1.2x met". Read only from `trading/entries.py`'s `DEFAULT_SETTINGS` (tier 2);
    the monitor never changes it. Go needs our side's decayed aggression to be at least
    `min_ratio` x the other side's and to beat it by more than `min_net_usd`, decayed with
    `half_life_s`. `version`: the settings' version."""

    version: str
    min_ratio: float
    min_net_usd: float
    half_life_s: float


ENTRY_GATE_EXPORTED: tuple[type[BaseModel], ...] = (EntryGateData,)
"""The entries' flow gate (#347), declared after `LEVEL_MEMORY_EXPORTED`."""


# --- GET /api/macro (#350): the macro panes under the 5 min chart -----------------------------

MacroPane = Literal["dvol", "vix", "dxy", "yields", "etf"]
MacroSource = Literal["tradingview", "synthetic", "proxy", "deribit"]
MacroKind = Literal["price", "volume"]


class MacroBar(_Model):
    """One 5-minute bar of a macro series (#350), by its open. `high`/`low` null: not known (the
    synthetic DXY: a composite's extremes cannot be rebuilt from its legs'). `volume` null: an
    index (no volume), never 0. `open_market`: the series' market was open at the bar's start.
    A bar that did not arrive is not in the list: missing, never a copy of the previous one."""

    start: UtcTime
    open: float
    high: float | None
    low: float | None
    close: float
    volume: float | None
    open_market: bool


class MacroSpan(_Model):
    """A span [start, end) when a macro series' market is closed (#350): shaded on its pane."""

    start: UtcTime
    end: UtcTime


class MacroSeries(_Model):
    """One macro series (#350): its 5-minute bars in [from, to), oldest first, and where they
    come from. `source` null: no source has a bar yet (`waiting` says which one is awaited).
    `unit`: the Y axis' unit. `last_start`: the newest bar's open (rho's 24 h included), `age_s`
    since that bar closed; `stale`: older than `stale_after_s` while its market is open.
    `market_open`: now. `change_30m`: the last close less the close 30 minutes before it (null
    when that bar is missing). `rho_24h`: the Pearson correlation of its 5-minute returns with
    BTC's over the 24 h to `to`, on bars where both exist and its market was open and the bar
    moved; null with fewer than `MIN_RHO_N` pairs, for a volume, or while the market is closed.
    `note`: a caveat to show (a proxy, the synthetic DXY's level, a failed read). `closed`: the
    spans of the window when its market is closed (none for DVOL)."""

    key: str
    pane: MacroPane
    label: str
    source: MacroSource | None
    kind: MacroKind
    unit: str
    bars: list[MacroBar]
    last_start: UtcTime | None
    age_s: float | None
    stale: bool
    stale_after_s: float
    market_open: bool
    change_30m: float | None
    rho_24h: float | None
    rho_n: int
    waiting: str | None
    note: str | None
    closed: list[MacroSpan]


class MacroData(_Model):
    """`GET /api/macro?from=&to=` (#350): the macro panes' series, read only. Context, not a
    signal (until the cross-asset study)."""

    start: UtcTime
    end: UtcTime
    as_of: UtcTime
    series: list[MacroSeries]


MACRO_EXPORTED: tuple[type[BaseModel], ...] = (MacroBar, MacroSpan, MacroSeries, MacroData)
"""The macro panes' models (#350), declared after `ENTRY_GATE_EXPORTED`."""
