// Generated from src/agentic_daytrade_lab/monitor/schema.py: do not edit.
// Regenerate: python -m agentic_daytrade_lab.monitor.schema_ts (CI fails when this file drifts).

export const SCHEMA_VERSION = 1;

export type Timeframe = "30s" | "5m" | "15m" | "1h";
export type StreamState = "live" | "reconnecting" | "closed";
export type SwingKind = "high" | "low";
export type TradeSide = "buy" | "sell";
export type Regime = "positive" | "negative" | "neutral";
export type SizeReason = "weekend" | "holiday" | "year-end";
export type TradingMode = "counted" | "test";
export type ModeSource = "file" | "default";
export type FlowFeed = "raw" | "100ms";
export type DiskState = "ok" | "low" | "critical";
export type TradeEventKind = "signal" | "entry" | "exit" | "stop";
export type OpenTradeStatus = "watching" | "building" | "open";
export type JournalRowKind = "signal" | "entry" | "exit" | "stop" | "build" | "refused" | "continuation" | "close" | "closed" | "takeover";
export type TradeStatus = "open" | "closed";
export type FeeSource = "exchange" | "estimated" | "mixed";
export type PerformancePeriod = "1h" | "4h" | "8h" | "12h" | "1d" | "2d" | "3d" | "1w" | "1M" | "all";
export type PerformanceUnit = "btc" | "usd";
export type PointSource = "book" | "snapshot";
export type RangeSide = "call" | "put";
export type DayType = "quiet" | "normal" | "high";
export type WidthSource = "file" | "env";
export type WidthField = "quiet" | "normal" | "high" | "order";
export type AnalystPeriod = "day" | "week";
export type TradeSource = "live" | "shadow";
export type NarrativeCheck = "passed" | "failed" | "no_llm";
export type CaseSide = "long" | "short";
export type CaseField = "tf" | "candle" | "side" | "entry" | "stop" | "target" | "note";
export type MarketRegime = "coupled" | "decoupled" | "inverse";
export type MarketFlagKind = "cross" | "jump";
export type MarketReturns = "log" | "change";
export type ShadowSignalStatus = "new" | "entered" | "skipped" | "expired" | "invalidated";
export type LevelKind = "support" | "resistance";
export type ShadowSignName = "absorption" | "dom refill" | "delta turning";
export type ShadowExitLabel = "stop" | "break-even" | "trail" | "partial" | "no breakout" | "target" | "time stop" | "max time" | "exit 1" | "exit 2" | "exit 3" | "exit 4" | "trailed target" | "reversal exit" | "live exit" | "first exit" | "exit" | "X5 signal" | "runner exit" | "live close";
export type ShadowLiveKind = "iceberg" | "absorption" | "breakout area" | "level test";
export type ShadowDirection = "up" | "down";
export type ShadowVerdict = "enter" | "build goes on" | "stand aside" | "shadow trade open";
export type VpAnchorKind = "swing high" | "swing low" | "day open";
export type VpPosition = "inside" | "above" | "below";
export type ManualRole = "entry" | "stop" | "target";
export type ManualOrderType = "stop_limit" | "limit" | "market" | "stop_market";
export type ManualOrderStatus = "planned" | "sending" | "resting";
export type ManualResultStatus = "done" | "refused" | "expired" | "error" | "pending";
export type BotSwitch = "trading" | "pause" | "flatten";
export type TakeoverReason = "stop too far" | "target too far" | "flow turned against" | "news" | "other";
export type TakeoverChange = "move" | "cancel" | "flatten";
export type TradeTargetAction = "place" | "move" | "cancel" | "skip" | "fill";
export type FlowLabelKind = "flow_for" | "turning_against" | "absorption_against" | "spike_hold" | "turning_in_favour" | "other" | "turn_up" | "turn_down" | "noise" | "would_enter_long" | "would_enter_short" | "would_exit" | "shakeout_trap";
export type FlowLabelSource = "review" | "live" | "ask";
export type FlowLabelJudged = "live" | "hindsight";
export type FlowLabelSession = "asia" | "europe" | "us" | "late_us";
export type XmarketInterval = "1m" | "30s";
export type FlowStateName = "for" | "neutral" | "turning" | "against";
export type LevelMemoryKind = "absorbed" | "delta turned" | "defended" | "iceberg" | "pulled";
export type LevelMemorySource = "live" | "journal" | "book";
export type LevelOutcome = "held" | "broke" | "testing";
export type MacroPane = "dvol" | "vix" | "dxy" | "yields" | "etf";
export type MacroSource = "tradingview" | "synthetic" | "proxy" | "deribit";
export type MacroKind = "price" | "volume";

/** One candle; `closed` is false while it is still forming. */
export interface CandleData {
  tf: Timeframe;
  start: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  buy_volume: number;
  sell_volume: number;
  volume_btc: number;
  closed: boolean;
}

/** The indicators of the candle that starts at `start`, from `data/indicators.py`. */
export interface IndicatorData {
  tf: Timeframe;
  start: string;
  ema9: number | null;
  sma20: number | null;
  sma200: number | null;
  sma200_needs: number;
  vwap: number;
  vwap_p1: number;
  vwap_m1: number;
  vwap_p2: number;
  vwap_m2: number;
  rsi14: number | null;
  delta: number;
  swing: SwingKind | null;
}

/** The age in seconds of each feed C10 reads (None: never seen), and the stream's state. */
export interface FreshnessData {
  candles_30s: number | null;
  walls: number | null;
  flow: number | null;
  stream: StreamState;
  since: string;
  flow_feed: FlowFeed | null;
  disk: DiskData | null;
  candle_gap: CandleGapData | null;
  bot_link: BotLinkData | null;
}

/** The free space of the data volume (#240), read by the monitor on its own mount. */
export interface DiskData {
  free_gb: number;
  total_gb: number;
  state: DiskState;
}

/** The newest hole in the recorder's 30 s candles of the last 24 h (#294). */
export interface CandleGapData {
  start: string;
  end: string;
  seconds: number;
}

/** The bot's link to the exchange (#393): its order client's last connected stamp */
export interface BotLinkData {
  connected_at: string;
  age_s: number;
  connected: boolean;
}

/** One of the top 3 walls of a side (#84): its strike `wall` and its range [low, high]. */
export interface RankedWallData {
  rank: number;
  wall: number;
  low: number;
  high: number;
  oi: number | null;
  gex: number | null;
}

/** One stable rule's walls of the row (#249), in shadow: never traded. */
export interface StableWallsData {
  put: RankedWallData[];
  call: RankedWallData[];
}

/** The 0DTE walls computed at `computed_at` (the walls recorder's minute row). */
export interface WallsData {
  computed_at: string;
  expiry: string | null;
  regime: Regime | null;
  flip: number | null;
  put: RankedWallData[];
  call: RankedWallData[];
  stable_strong: StableWallsData | null;
  stable_safe: StableWallsData | null;
}

/** The day's implied range (#85): `levels` maps "-2"..."2" to a price, "0" being the open. */
export interface SigmaData {
  day: string;
  open: number;
  iv: number;
  sd: number;
  levels: Record<string, number>;
  open_pct: Record<string, number>;
  late: boolean;
  iv_at: string | null;
}

/** One resting protective stop price of the trade and the USD it covers. */
export interface TradeStopData {
  price: number;
  amount: number;
}

/** What the chart draws for the bot's trade (#109), as the bot journaled it. */
export interface TradeEventData {
  kind: TradeEventKind;
  time: string;
  price: number | null;
  side: TradeSide;
  label: string;
  trade_id: string | null;
  amount: number | null;
  stops: TradeStopData[];
  reason: string | null;
  mode: TradingMode;
}

/** One exit step of the open trade (#191), from the bot's `exit order` and `fill` lines. */
export interface TradeExitStepData {
  step: number;
  taken: number;
  taken_price: number | null;
  resting: number;
  resting_price: number | null;
}

/** The open-trade card (#109): the bot's open trade, from its journal's latest line. */
export interface OpenTradeData {
  trade_id: string;
  status: OpenTradeStatus;
  side: TradeSide;
  decided_at: string;
  range_low: number;
  range_high: number;
  average_entry: number | null;
  slices: number;
  max_slices: number;
  filled: number;
  open: number;
  stops: TradeStopData[];
  exits: number[];
  exit_steps: TradeExitStepData[];
  as_of: string;
  mode: TradingMode;
}

export interface CandleMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "candle";
  data: CandleData;
}

export interface IndicatorMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "indicator";
  data: IndicatorData;
}

export interface FreshnessMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "freshness";
  data: FreshnessData;
}

export interface WallsMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "walls";
  data: WallsData;
}

/** The day's sigma; `data` is null for a day with no IV (no sigma lines that day). */
export interface SigmaMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "sigma";
  data: SigmaData | null;
}

export interface TradeEventMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "trade_event";
  data: TradeEventData;
}

/** The open trade; `data` is null when the bot holds none. */
export interface OpenTradeMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "open_trade";
  data: OpenTradeData | null;
}

/** The manual desk (#269); `data` null when the bot never wrote one. */
export interface ManualStateMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "manual_state";
  data: ManualStateData | null;
}

/** The bot's own resting orders, sent when they change (read from the manual state file the */
export interface BotOrdersMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "bot_orders";
  data: BotOrdersData | null;
}

/** `GET /api/candles`: the window's candles and their indicators, oldest first. */
export interface CandleHistory {
  asset: string;
  tf: Timeframe;
  candles: CandleData[];
  indicators: IndicatorData[];
}

/** `GET /api/walls`: the wall rows computed in the window, oldest first. */
export interface WallsHistory {
  asset: string;
  walls: WallsData[];
}

/** The cross-asset recorder's freshness (#328), in `GET /api/health`: the newest 1-minute */
export interface XmarketsStatus {
  last_bar_end: string | null;
  age_s: number | null;
  stale: string[];
  stale_after_s: number;
}

/** `GET /api/health`: the server answers, and the state of its Deribit stream. */
export interface Health {
  asset: string;
  stream: StreamState;
  xmarkets: XmarketsStatus | null;
}

/** One trade on Times & Trades. `amount` is in USD, as Deribit counts the perpetual. */
export interface TapeTrade {
  id: string;
  seq: number;
  time: string;
  price: number;
  amount: number;
  amount_btc: number;
  side: TradeSide;
  large: boolean;
  block: boolean;
}

/** The trades since the last `trade` message (every 100 ms), oldest first. */
export interface TradeData {
  trades: TapeTrade[];
}

/** The order book within 3,000 USD of the mid, sizes in the coin, best level first. */
export interface BookData {
  snapshot: boolean;
  tick_size: number;
  bids: [number, number][];
  asks: [number, number][];
  added: [number, number][];
  pulled: [number, number][];
}

/** The UTC day's net aggression by order size, for the cumulative delta since 00:00 (#113). */
export interface DayDeltaData {
  day: string;
  since: string;
  net: [number, number][];
}

export interface TradeMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "trade";
  data: TradeData;
}

export interface BookMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "book";
  data: BookData;
}

export interface DayDeltaMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "day_delta";
  data: DayDeltaData;
}

/** One mark the shadow detector sees, every second (#197): shadow mode, never an order. */
export interface ShadowLiveMark {
  id: string;
  mark: ShadowLiveKind;
  time: string;
  since: string;
  kind: LevelKind;
  price: number;
  low: number;
  high: number;
  direction: ShadowDirection | null;
  refills: number | null;
  tests: number | null;
  sizes: number[];
  volume: number | null;
  absorbed: number | null;
  ratio: number | null;
  level_names: string[];
  text: string;
}

/** The shadow's marks now (#197), sent about once a second on `/ws/flow`: a whole snapshot. */
export interface ShadowLiveData {
  checked_at: string;
  second: string | null;
  flow_age: number | null;
  enabled: boolean;
  marks: ShadowLiveMark[];
}

export interface ShadowLiveMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "shadow";
  data: ShadowLiveData;
}

/** The money, as the constitution computes it (`trading/constitution.py`), every 5 s. */
export interface AccountData {
  connected: boolean;
  status: string | null;
  environment: string | null;
  balance: number | null;
  balance_coin: number | null;
  currency: string;
  b: number | null;
  margin_band_pct: number | null;
  im_rate: number | null;
  day_pnl: number | null;
  week_pnl: number | null;
  day_pnl_pct: number | null;
  week_pnl_pct: number | null;
  open_pnl_usd: number | null;
  realized_pnl_usd: number | null;
  open_pnl_pct: number | null;
  realized_pnl_pct: number | null;
  day_limit: number;
  day_target: number;
  week_limit: number;
  week_goal: number;
  day_limit_usd: number | null;
  day_target_usd: number | null;
  week_limit_usd: number | null;
  week_goal_usd: number | null;
  to_day_target: number | null;
  to_day_limit: number | null;
  to_week_goal: number | null;
  to_week_limit: number | null;
  day_limit_reached: boolean | null;
  missing: string[];
  flags: string[];
  book_late: boolean;
  book_taken_at: string | null;
  as_of: string | null;
  b_btc: number | null;
  index_usd: number | null;
  day_pnl_btc: number | null;
  week_pnl_btc: number | null;
  open_pnl_btc: number | null;
  realized_pnl_btc: number | null;
  day_limit_btc: number | null;
  day_target_btc: number | null;
  week_limit_btc: number | null;
  week_goal_btc: number | null;
  to_day_target_btc: number | null;
  to_day_limit_btc: number | null;
  to_week_goal_btc: number | null;
  to_week_limit_btc: number | null;
  size_factor: number | null;
  size_reason: SizeReason | null;
  trading_mode: TradingMode | null;
  account_day_pnl_btc: number | null;
  account_day_pnl: number | null;
  test_day_pnl_btc: number | null;
  test_day_pnl: number | null;
  test_week_pnl_btc: number | null;
  test_week_pnl: number | null;
}

/** The gamma regime of the latest 0DTE wall row (the walls recorder's, each minute). */
export interface RegimeData {
  regime: Regime | null;
  flip: number | null;
  spot: number | null;
  distance: number | null;
  distance_pct: number | null;
  computed_at: string | null;
  expiry: string | null;
  reason: string | null;
}

export interface AccountMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "account";
  data: AccountData;
}

export interface RegimeMessage {
  v: 1;
  asset: string;
  ts: string;
  type: "regime";
  data: RegimeData;
}

/** What the bot saw at that moment, as it journaled it (null: not journaled then). */
export interface JournalEvidence {
  candle_time: string | null;
  close: number | null;
  ema9: number | null;
  sma20: number | null;
  vwap: number | null;
  rsi14: number | null;
  swing_high: number | null;
  swing_high_time: string | null;
  swing_low: number | null;
  swing_low_time: string | null;
  range_side: RangeSide | null;
  range_low: number | null;
  range_high: number | null;
  zone_low: number | null;
  zone_high: number | null;
  edge: number | null;
  regime: string | null;
  flip: number | null;
  gate: boolean | null;
  gate_reason: string | null;
  our_volume: number | null;
  their_volume: number | null;
  net_volume: number | null;
  stop: number | null;
  stop_reason: string | null;
  stop_basis: "swing" | "edge" | "other" | null;
  stop_swing_time: string | null;
  b: number | null;
  slice_usd: number | null;
  drawdown_left: number | null;
  drawdown_left_btc: number | null;
  vp_anchor_time: string | null;
  vp_anchor_price: number | null;
  vp_anchor_kind: VpAnchorKind | null;
  vp_ranges_crossed: number | null;
  vp_poc: number | null;
  vp_va_low: number | null;
  vp_va_high: number | null;
  vp_node_low: number | null;
  vp_node_high: number | null;
  vp_position: VpPosition | null;
}

/** One row of the Detail page: one journal event (#154). */
export interface JournalEventData {
  time: string;
  kind: JournalRowKind;
  label: string;
  side: TradeSide | null;
  price: number | null;
  amount_usd: number | null;
  amount_btc: number | null;
  stop: number | null;
  rule: string | null;
  reason: string | null;
  evidence: JournalEvidence | null;
}

/** One trade of the day, its rows and its figures, computed on the server (ADR 0008). */
export interface JournalTradeData {
  trade_id: string;
  side: TradeSide;
  status: TradeStatus;
  rule: string | null;
  decided_at: string;
  range_low: number;
  range_high: number;
  stop: number | null;
  stop_reason: string | null;
  slices: number;
  filled_usd: number;
  filled_btc: number | null;
  exited_usd: number;
  average_entry: number | null;
  pnl_usd: number | null;
  pnl_btc: number | null;
  pnl_b_pct: number | null;
  b: number | null;
  first_fill: string | null;
  last_fill: string | null;
  duration_s: number | null;
  events: JournalEventData[];
  gross_pnl_usd: number | null;
  gross_pnl_btc: number | null;
  fees_usd: number | null;
  fees_btc: number | null;
  fees_source: FeeSource | null;
  mode: TradingMode;
  taken_over_at: string | null;
  taken_over_price: number | null;
  taken_over_reason: string | null;
}

/** `GET /api/journal?date=YYYY-MM-DD`: the bot's journal of one UTC day, read only (#154). */
export interface JournalDay {
  asset: string;
  day: string;
  journal_found: boolean;
  day_found: boolean;
  trades: JournalTradeData[];
  events: JournalEventData[];
  last_line: string | null;
  as_of: string;
  test_trades: JournalTradeData[];
}

/** One point of the accumulated P&L line: the last equity reading of its bucket, at its own */
export interface PerformancePoint {
  time: string;
  pnl: number;
  balance: number;
  source: PointSource;
}

/** A closed trade of the period, for a marker: `closed_at` is its last fill, `at` the chart */
export interface PerformanceTrade {
  trade_id: string;
  side: TradeSide;
  closed_at: string;
  at: string;
  day: string;
  pnl_usd: number | null;
  pnl_btc: number | null;
  pnl_b_pct: number | null;
  gross_pnl_usd: number | null;
  gross_pnl_btc: number | null;
  fees_usd: number | null;
  fees_btc: number | null;
  fees_source: FeeSource | null;
  taken_over_at: string | null;
}

/** The day's or the week's P&L against the books' target and drawdown (C3-C5), as the top */
export interface LimitProgress {
  pnl_usd: number | null;
  pnl_b_pct: number | null;
  target_pct: number;
  drawdown_pct: number;
  target_usd: number | null;
  drawdown_usd: number | null;
  to_target_usd: number | null;
  to_drawdown_usd: number | null;
  of_target_pct: number | null;
  of_drawdown_pct: number | null;
  limit_reached: boolean | null;
  pnl_btc: number | null;
  target_btc: number | null;
  drawdown_btc: number | null;
  to_target_btc: number | null;
  to_drawdown_btc: number | null;
}

/** Today (since 00:00 UTC) in the trades and in the account (#215). `trades` closed today; */
export interface FeesToday {
  trades: number;
  gross_usd: number | null;
  gross_btc: number | null;
  fees_usd: number | null;
  fees_btc: number | null;
  net_usd: number | null;
  net_btc: number | null;
  account_usd: number | null;
  account_btc: number | null;
  other_usd: number | null;
  other_btc: number | null;
  fees_source: FeeSource | null;
}

/** The summary tiles. The period P&L in the coin, USD and % of today's B (the coin's, of */
export interface PerformanceTiles {
  pnl_btc: number | null;
  pnl_usd: number | null;
  pnl_b_pct: number | null;
  b: number | null;
  trades: number;
  wins: number;
  losses: number;
  win_rate_pct: number | null;
  max_drawdown_btc: number | null;
  max_drawdown_usd: number | null;
  today: LimitProgress;
  week: LimitProgress;
  b_btc: number | null;
  fees_usd: number | null;
  fees_btc: number | null;
  fees_today: FeesToday | null;
}

/** The Test panel (#227, PRD C12): the test trades, apart from every counted figure. */
export interface PerformanceTest {
  mode: TradingMode | null;
  trades: PerformanceTrade[];
  wins: number;
  losses: number;
  pnl_btc: number | null;
  pnl_usd: number | null;
  fees_btc: number | null;
  fees_usd: number | null;
  today_btc: number | null;
  today_usd: number | null;
  week_btc: number | null;
  week_usd: number | null;
  daily_limit_pct: number;
  weekly_limit_pct: number;
  daily_limit_btc: number | null;
  weekly_limit_btc: number | null;
  of_daily_pct: number | null;
  of_weekly_pct: number | null;
  daily_reached: boolean | null;
  weekly_reached: boolean | null;
}

/** `GET /api/performance?period=…&unit=btc|usd` (#155): the accumulated P&L, the balance and */
export interface PerformanceData {
  asset: string;
  period: PerformancePeriod;
  unit: PerformanceUnit;
  as_of: string;
  start: string | null;
  bucket_s: number;
  points: PerformancePoint[];
  trades: PerformanceTrade[];
  tiles: PerformanceTiles;
  books_found: boolean;
  snapshots_found: boolean;
  first_book: string | null;
  first_snapshot: string | null;
  last_snapshot: string | null;
  age_s: number | null;
  stale: boolean;
  stale_after_s: number;
  missing: string[];
  test: PerformanceTest | null;
}

/** `GET` and `POST /api/settings/trading-mode` (#227, PRD C12): the owner's switch. */
export interface TradingModeView {
  mode: TradingMode;
  source: ModeSource;
  changed_at: string | null;
  by: string | null;
  problem: string | null;
  writable: boolean;
}

/** The body of `POST /api/settings/trading-mode`: the mode to switch to. */
export interface TradingModeChange {
  mode: TradingMode;
}

/** One side's half-widths in percent, by day type (quiet, normal, high). */
export interface RangeWidthsData {
  quiet: number;
  normal: number;
  high: number;
}

/** The call ranges' widths and the put ranges' (also the body of the PUT and the preview). */
export interface SideRangeWidths {
  call: RangeWidthsData;
  put: RangeWidthsData;
}

/** Why one width is refused: `field` is the day type, or "order" (quiet <= normal <= high). */
export interface RangeProblem {
  side: RangeSide;
  field: WidthField;
  message: string;
}

/** One ranked wall's range with the widths asked, beside the range its wall row recorded. */
export interface PreviewRange {
  side: RangeSide;
  rank: number;
  wall: number;
  low: number;
  high: number;
  recorded_low: number | null;
  recorded_high: number | null;
  changed: boolean;
}

/** The ranges the widths would give today for the latest wall row, computed on the server. */
export interface RangesPreview {
  day: string;
  day_type: DayType;
  call_pct: number | null;
  put_pct: number | null;
  walls_at: string | null;
  ranges: PreviewRange[];
  problems: RangeProblem[];
}

/** One change of the widths: when, by whom, old -> new and each one's source. */
export interface RangeChange {
  at: string;
  by: string;
  old: SideRangeWidths;
  old_source: WidthSource;
  new: SideRangeWidths;
  new_source: WidthSource;
}

/** `GET /api/settings/ranges`, and the answer to a `PUT`: the active widths and their source. */
export interface RangeSettingsView {
  asset: string;
  active: SideRangeWidths;
  source: WidthSource;
  changed_at: string | null;
  by: string | null;
  problem: string | null;
  defaults: SideRangeWidths;
  max_pct: number;
  writable: boolean;
  preview: RangesPreview;
  history: RangeChange[];
}

/** The `detail` of a 422 from `PUT /api/settings/ranges`: why, and nothing was written. */
export interface RangeRefusal {
  message: string;
  problems: RangeProblem[];
}

/** One row of a statistics table: the closed trades of one key (a setup, a session...). */
export interface AnalystGroup {
  key: string;
  count: number;
  wins: number;
  losses: number;
  win_rate_pct: number | null;
  expectancy_r: number | null;
  expectancy_btc: number | null;
  expectancy_b_pct: number | null;
  total_r: number | null;
  total_btc: number;
  avg_win_r: number | null;
  avg_loss_r: number | null;
  avg_win_btc: number | null;
  avg_loss_btc: number | null;
  mae_r: number | null;
  mfe_r: number | null;
  excursions: number;
  stops_btc: number;
  stops: number;
  runners_btc: number;
  runners: number;
  fees_btc: number;
}

/** The statistics of one source (live or shadow): all its trades, then by setup, by session */
export interface AnalystTables {
  source: TradeSource;
  all: AnalystGroup;
  by_setup: AnalystGroup[];
  by_session: AnalystGroup[];
  by_regime: AnalystGroup[];
  by_day_type: AnalystGroup[];
}

/** One figure against the previous period of the same length: null when either is unknown. */
export interface AnalystChange {
  source: TradeSource;
  metric: string;
  current: number | null;
  previous: number | null;
  change: number | null;
}

/** One closed trade the statistics counted, with the journal lines the narrative may cite. */
export interface AnalystTrade {
  trade_id: string;
  source: TradeSource;
  setup: string;
  side: TradeSide;
  session: string;
  regime: string;
  day_type: string;
  decided_at: string;
  closed_at: string | null;
  pnl_btc: number;
  r: number | null;
  pnl_b_pct: number | null;
  exit: string;
  lines: string[];
  fees_btc: number;
  taken_over_at: string | null;
}

/** One result a study reports in its JSON summary (`docs/research/<name>.json`). */
export interface AnalystFinding {
  name: string;
  value: number | null;
  unit: string | null;
  n: number | null;
  low: number | null;
  high: number | null;
  note: string | null;
}

/** A study's (or a harness run's) JSON summary, as it wrote it; `doc` its report. */
export interface AnalystStudy {
  study: string;
  title: string;
  status: string;
  updated: string | null;
  doc: string | null;
  summary: string | null;
  findings: AnalystFinding[];
}

/** The books (BTC, #168) over the period: the days with a book, their mean B in BTC, and */
export interface AnalystBooks {
  days: number;
  b_btc: number | null;
  live_pnl_btc: number;
  live_pnl_b_pct: number | null;
  live_fees_btc: number;
}

/** The statistics of a period, computed in Python from the journal, the books and the */
export interface AnalystStatistics {
  asset: string;
  period: AnalystPeriod;
  first_day: string;
  last_day: string;
  previous_first_day: string;
  previous_last_day: string;
  live: AnalystTables;
  shadow: AnalystTables;
  changes: AnalystChange[];
  books: AnalystBooks;
  trades: AnalystTrade[];
  studies: AnalystStudy[];
  missing: string[];
}

/** A proposed change: which parameter, the change, the evidence. Only a proposal: it needs */
export interface AnalystProposal {
  parameter: string;
  change: string;
  evidence: string;
}

/** What the model wrote, and the number check on it (#180). */
export interface AnalystNarrative {
  check: NarrativeCheck;
  model: string | null;
  reason: string | null;
  worked: string[];
  failed: string[];
  proposals: AnalystProposal[];
  unmatched: string[];
  rejected: string | null;
}

/** The body of `POST /api/cases` and `PUT /api/cases/{id}`: one candle the owner tagged on a */
export interface CaseInput {
  tf: Timeframe;
  candle: string;
  side: CaseSide;
  entry: number | null;
  stop: number | null;
  target: number | null;
  note: string;
}

/** One case of the cases journal (`cases.json`), as saved: the input, its id and times. */
export interface CaseData {
  id: string;
  tf: Timeframe;
  candle: string;
  side: CaseSide;
  entry: number | null;
  stop: number | null;
  target: number | null;
  note: string;
  created_at: string;
  updated_at: string;
}

/** `GET /api/cases` (and the answer to a write): every case, the newest candle first. */
export interface CaseList {
  asset: string;
  cases: CaseData[];
  writable: boolean;
  problem: string | null;
}

/** Why one field of a case is refused. */
export interface CaseProblem {
  field: CaseField;
  message: string;
}

/** The `detail` of a 422 from `POST` or `PUT /api/cases`: why, and nothing was written. */
export interface CaseRefusal {
  message: string;
  problems: CaseProblem[];
}

/** A case's features at its moment (the close of its candle), from the bars closed by then */
export interface CaseFeatures {
  moment: string;
  source: string;
  price: number;
  day_open: number;
  from_open_pct: number;
  sigma_pct: number | null;
  from_open_sigma: number | null;
  beyond_1sigma: string | null;
  sweep_level: number | null;
  sweep_kind: string | null;
  sweep_depth_bp: number | null;
  reclaim_bars: number | null;
  buy_share_pct: number | null;
  delta_btc: number | null;
  candle_delta_btc: number | null;
  volume_ratio: number | null;
  ema9: number | null;
  sma20: number | null;
  vwap: number | null;
  trend: string;
  session: string;
  regime: string | null;
  wall_above: number | null;
  wall_below: number | null;
  dom: string | null;
  bot: string;
}

/** The case's plan as replayed: a market entry at the next 30 s open, the stop `stop_bp` */
export interface CasePlan {
  side: CaseSide;
  entry: number;
  stop_bp_case: number;
  stop_bp: number;
  target_r: number;
  notes: string[];
}

/** One similar moment in history and the case's plan replayed on it (R net of fees; null: */
export interface CaseMoment {
  time: string;
  source: string;
  distance: number;
  from_open_pct: number;
  from_open_sigma: number | null;
  sweep_depth_bp: number | null;
  session: string;
  trend: string;
  r: number | null;
  r_gross: number | null;
  exit: string | null;
  sample: "older" | "newer";
}

/** The replayed plan over a set of moments: the counts, the win rate, the expectancy in R */
export interface CaseResult {
  key: string;
  count: number;
  wins: number;
  losses: number;
  win_rate_pct: number | null;
  expectancy_r: number | null;
  gross_r: number | null;
  fees_r: number | null;
  total_r: number | null;
}

/** One case studied: its features, its pattern, the similar moments found and its plan */
export interface CaseStudy {
  case: CaseData;
  features: CaseFeatures | null;
  pattern: string | null;
  plan: CasePlan | null;
  candidates: number;
  moments: CaseMoment[];
  results: CaseResult[];
  missing: string[];
}

/** A pattern at least `min_cases` cases share, proposed as a shadow setup: only a proposal, */
export interface ShadowHypothesis {
  pattern: string;
  cases: string[];
  result: CaseResult;
  proposal: string;
}

/** The owner's cases studied (#203): how moments are matched (`method`), the history read */
export interface AnalystCases {
  method: string;
  pools: string[];
  min_cases: number;
  studies: CaseStudy[];
  hypotheses: ShadowHypothesis[];
  missing: string[];
}

/** One US close: BTC's rolling 30- and 90-day correlations with a series (null while the */
export interface MarketPoint {
  day: string;
  corr_30: number | null;
  corr_90: number | null;
}

/** One traditional market against BTC: its source, its last close and the correlations of */
export interface MarketSeries {
  id: string;
  label: string;
  source: string;
  returns: MarketReturns;
  last_close_day: string | null;
  last_value: number | null;
  day: string | null;
  corr_30: number | null;
  corr_90: number | null;
  points: MarketPoint[];
}

/** A regime flag on BTC's 30-day correlation with the Nasdaq-100. */
export interface MarketFlag {
  day: string;
  kind: MarketFlagKind;
  corr_30: number;
  change: number | null;
  text: string;
}

/** A US trading day the Nasdaq-100 moved more than 2 % and BTC's move the same day (US close */
export interface MarketBigMove {
  day: string;
  nasdaq_pct: number;
  btc_pct: number | null;
}

/** The same-day reaction to large equity moves over the window. */
export interface MarketBigMoves {
  threshold_pct: number;
  days: number;
  same_direction: number;
  btc_median_down_pct: number | null;
  btc_median_up_pct: number | null;
  moves: MarketBigMove[];
}

/** BTC and traditional markets (#217), written by `adl-research markets` into the research */
export interface MarketSummary {
  generated_at: string;
  method: string;
  first_day: string | null;
  as_of: string | null;
  btc_source: string;
  series: MarketSeries[];
  beta_30: number | null;
  beta_90: number | null;
  regime: MarketRegime | null;
  regime_since: string | null;
  flags: MarketFlag[];
  big_moves: MarketBigMoves;
  missing: string[];
}

/** `GET /api/research/markets`: the summary and how old it is. Stale when its last US close */
export interface MarketData {
  found: boolean;
  summary: MarketSummary | null;
  trading_days_old: number | null;
  stale: boolean;
  problem: string | null;
}

/** The week's "BTC and markets" (#217): the regime now, the flags raised in the week, and */
export interface AnalystMarkets {
  as_of: string | null;
  stale: boolean;
  regime: MarketRegime | null;
  regime_since: string | null;
  corr_30: number | null;
  corr_90: number | null;
  beta_90: number | null;
  series: MarketSeries[];
  flags: MarketFlag[];
  big_moves: MarketBigMove[];
  missing: string[];
  cycle: string | null;
}

/** One takeover (PRD E9, decision item 6): the owner's path beside the bot's own, from the */
export interface AnalystTakeover {
  trade_id: string;
  setup: string;
  side: TradeSide;
  reason: string;
  note: string | null;
  taken_over_at: string;
  takeover_price: number | null;
  owner_closed_at: string | null;
  owner_pnl_btc: number | null;
  owner_pnl_b_pct: number | null;
  owner_mae_pts: number | null;
  owner_risk_btc: number | null;
  owner_duration_s: number | null;
  bot_closed_at: string | null;
  bot_pnl_btc: number | null;
  bot_pnl_b_pct: number | null;
  bot_mae_pts: number | null;
  bot_risk_btc: number | null;
  bot_duration_s: number | null;
  difference_btc: number | null;
  better: "owner" | "bot" | "same" | null;
  missing: string[];
}

/** The takeovers of one reason, or of one setup, both paths ended (`compared`). */
export interface AnalystTakeoverGroup {
  key: string;
  count: number;
  compared: number;
  owner_better: number;
  bot_better: number;
  owner_pnl_btc: number;
  bot_pnl_btc: number;
  difference_btc: number;
  difference_b_pct: number | null;
}

/** The period's takeovers, owner vs bot path, grouped by reason and by setup; `proposals` */
export interface AnalystTakeovers {
  method: string;
  cases: AnalystTakeover[];
  by_reason: AnalystTakeoverGroup[];
  by_setup: AnalystTakeoverGroup[];
  min_cases: number;
  proposals: string[];
  missing: string[];
}

/** `GET /api/analyst/reports/{id}`: one report, `reports/analyst/<id>.json` (#180). */
export interface AnalystReport {
  id: string;
  period: AnalystPeriod;
  day: string;
  generated_at: string;
  statistics: AnalystStatistics;
  narrative: AnalystNarrative;
  cases: AnalystCases | null;
  markets: AnalystMarkets | null;
  takeovers: AnalystTakeovers | null;
}

/** One row of the Research page's list of reports. */
export interface AnalystReportSummary {
  id: string;
  period: AnalystPeriod;
  day: string;
  generated_at: string;
  check: NarrativeCheck;
  live_trades: number;
  shadow_trades: number;
  live_expectancy_r: number | null;
  shadow_expectancy_r: number | null;
  proposals: number;
  cases: number;
}

/** `GET /api/analyst/reports`: the reports, newest first. `found` is false when the */
export interface AnalystReportList {
  reports: AnalystReportSummary[];
  found: boolean;
  unreadable: string[];
}

/** One flow sign of a defended level: its name, its numbers in words, its score points. */
export interface ShadowSign {
  name: ShadowSignName;
  text: string;
  points: number;
}

/** A sweep reclaim's evidence (#204): what it swept and how it came back. */
export interface ShadowSweep {
  types: ("day extreme" | "open %" | "sigma" | "wall edge" | "previous day")[];
  sweep_start: string;
  sweep_high: number;
  sweep_low: number;
  after: number;
  beyond_bp: number;
  close_fraction: number;
  ours: number;
  theirs: number;
  flow: "seconds" | "candle";
  day_pct: number | null;
  day_sigma: number | null;
  beyond_one_sigma: boolean | null;
}

/** A shadow signal found on a 30 s close: shadow mode, never an order. */
export interface ShadowSignalData {
  id: string;
  time: string;
  status: ShadowSignalStatus;
  why: string | null;
  setup: "defended level" | "sweep reclaim" | "pullback slice" | "flow exit" | "edge first exit" | "sigma defence" | "phase A";
  sweep: ShadowSweep | null;
  side: TradeSide;
  kind: LevelKind;
  level: number;
  level_names: string[];
  tests: number;
  test_times: string[];
  extreme: number;
  score: number;
  reason: string;
  signs: ShadowSign[];
  rejection_start: string;
  rejection_high: number;
  rejection_low: number;
  trigger: number | null;
  stop: number | null;
  target: number | null;
  inside_wall_range: boolean;
  against_gamma: boolean;
  regime: string | null;
}

/** One hypothetical exit: `fraction` of the trade's size at `price`, worth `r` R. */
export interface ShadowExitData {
  time: string;
  label: ShadowExitLabel;
  price: number;
  fraction: number;
  r: number;
  note: string | null;
}

/** A hypothetical trade of a shadow setup (`setup`), never in the books (shadow mode). */
export interface ShadowTradeData {
  id: string;
  setup: "defended level" | "sweep reclaim" | "pullback slice" | "flow exit" | "edge first exit" | "sigma defence" | "phase A";
  side: TradeSide;
  status: TradeStatus;
  signal_time: string;
  entry_time: string;
  entry: number;
  stop: number;
  initial_stop: number;
  risk: number;
  amount_usd: number;
  size_note: string;
  score: number;
  target: number | null;
  runner: boolean;
  exits: ShadowExitData[];
  result_r: number | null;
  result_btc: number | null;
  fees_btc: number | null;
  live_trade: number | null;
  first_exit: number | null;
  first_exit_levels: string[] | null;
  live_first_exit: number | null;
  first_exit_at: string | null;
  first_exit_fill: number | null;
  break_even_at: string | null;
  regime: string | null;
  sigma_level: string | null;
  sigma_band: string | null;
  wyckoff_phase: string | null;
  decision_reason: string | null;
}

/** One direction shadow's decision beside the live one at a 5-minute close (PRD v3.48). */
export interface ShadowDecisionData {
  time: string;
  setup: "defended level" | "sweep reclaim" | "pullback slice" | "flow exit" | "edge first exit" | "sigma defence" | "phase A";
  side: TradeSide | null;
  verdict: ShadowVerdict;
  reason: string;
  opens: string | null;
  live_action: string;
  live_rule: string | null;
  live_reason: string;
  live_trade: number | null;
  live_blocked: string | null;
  regime: string | null;
  sigma_level: string | null;
  sigma_widths: number | null;
  sigma_bp: number | null;
  sigma_band: string | null;
  sigma_missing: string | null;
  wyckoff_phase: string | null;
  wyckoff_event: string | null;
}

/** `GET /api/shadow?date=YYYY-MM-DD`: the day's defended-level signals and shadow trades. */
export interface ShadowDay {
  asset: string;
  day: string;
  journal_found: boolean;
  signals: ShadowSignalData[];
  trades: ShadowTradeData[];
  as_of: string;
  touch_pct: number;
  delta_turn_seconds: number;
  absorption_volume_ratio: number;
  decisions: ShadowDecisionData[];
}

/** One price bin of the volume profile: its bounds, the aggressors' buy and sell volume */
export interface VolumeBinData {
  low: number;
  high: number;
  buy: number;
  sell: number;
  delta: number;
}

/** `GET /api/volume-profile`: the anchored volume profile now (#247), from the closed 30 s */
export interface VolumeProfileData {
  asset: string;
  as_of: string;
  found: boolean;
  anchor_time: string | null;
  anchor_price: number | null;
  anchor_kind: VpAnchorKind | null;
  ranges_crossed: number | null;
  close: number | null;
  bin: number | null;
  poc: number | null;
  va_low: number | null;
  va_high: number | null;
  node_low: number | null;
  node_high: number | null;
  position: VpPosition | null;
  bins: VolumeBinData[];
}

/** One order of the manual trade (#269): a pending entry, or a slice's stop or target. */
export interface ManualOrderData {
  label: string;
  role: ManualRole;
  slice: number;
  side: TradeSide;
  type: ManualOrderType;
  price: number;
  trigger_price: number | null;
  amount: number;
  filled: number;
  status: ManualOrderStatus;
  entry_label: string;
  pinned: boolean;
  levels: string[];
  reason: string | null;
}

/** The manual position (#269): side, slices open, USD filled and open, the average entry */
export interface ManualTradeData {
  trade_id: string;
  side: TradeSide;
  opened_at: string;
  slices: number;
  filled: number;
  open: number;
  average_entry: number | null;
  unrealized_pnl_btc: number | null;
  unrealized_pnl_usd: number | null;
}

/** The manual book (C13): the manual trades' net P&L today and this week in BTC, their */
export interface ManualBookData {
  day_pnl_btc: number | null;
  week_pnl_btc: number | null;
  daily_drawdown_btc: number | null;
  weekly_drawdown_btc: number | null;
  blocked: boolean;
  reason: string | null;
  goal_btc: number | null;
  goal_progress: number | null;
}

/** The bot's automatic trading (#269): `on` false is the pause switch `deploy.sh stop-bot` */
export interface BotAutoData {
  on: boolean;
  switch: BotSwitch;
  since: string | null;
  by: string | null;
}

/** The open bot trade the owner took over (PRD E9 "Taking over a bot trade", decision */
export interface TakenOverData {
  trade_id: string;
  at: string;
  price: number | null;
  reason: TakeoverReason;
  note: string | null;
  by: string;
}

/** `GET /api/manual/state` and the `manual_state` message (#269): the manual desk as the bot */
export interface ManualStateData {
  asset: string;
  as_of: string;
  run: string | null;
  stale: boolean;
  enabled: boolean;
  disabled_reason: string | null;
  bot_trade_open: boolean;
  last_price: number | null;
  slice_usd: number | null;
  max_slices: number;
  trade: ManualTradeData | null;
  orders: ManualOrderData[];
  book: ManualBookData;
  auto: BotAutoData;
  bot_orders: BotOrdersData | null;
  taken_over: TakenOverData | null;
  take_over_ready: boolean;
  take_over_refusal: string | null;
}

/** One order of the bot's own run as the bot holds it (the bot's trade lines): read only on the */
export interface BotOrderData {
  label: string;
  trade_id: string;
  role: ManualRole;
  kind: string;
  name: string | null;
  slice: number | null;
  step: number | null;
  side: TradeSide;
  type: ManualOrderType;
  price: number;
  trigger_price: number | null;
  amount: number;
  status: ManualOrderStatus;
  levels: string[];
  reason: string | null;
}

/** The bot's own resting orders (the `bot_orders` message): its trade's entries, stops and */
export interface BotOrdersData {
  run: string | null;
  trade_id: string | null;
  side: TradeSide | null;
  orders: BotOrderData[];
  stale: boolean;
}

/** The answer to a manual POST (#269). `status` "done" (`ok`), "refused" (a rule or the */
export interface ManualResult {
  id: string;
  kind: string;
  status: ManualResultStatus;
  ok: boolean;
  reason: string | null;
  label: string | null;
  at: string;
}

/** `POST /api/manual/order`: one slice, `side` buy (long) or sell (short), at `price` (the */
export interface ManualOrderRequest {
  side: TradeSide;
  price: number | null;
  market: boolean;
}

/** `POST /api/manual/move`: the order's label and its new price. */
export interface ManualMoveRequest {
  order: string;
  price: number;
}

/** `POST /api/manual/cancel`: a pending entry's label (its bracket goes with it). */
export interface ManualCancelRequest {
  order: string;
}

/** `POST /api/bot/auto`: the bot's automatic trading on or off. */
export interface BotAutoRequest {
  on: boolean;
}

/** `POST /api/bot/take-over` (PRD E9 "Taking over a bot trade"): the open bot trade becomes */
export interface BotTakeOverRequest {
  reason: TakeoverReason;
  note: string | null;
}

/** `POST /api/bot/take-over/reason`: the optional reason for a change the owner just made to */
export interface TakeoverReasonRequest {
  change: TakeoverChange;
  order: string | null;
  reason: TakeoverReason;
  note: string | null;
}

/** `GET /api/manual/session`: the page's token for the manual POSTs (`X-ADL-Token`). */
export interface ManualSession {
  token: string;
}

/** One change of a trade's exit target (#321), as the bot journaled it: an `exit order` line */
export interface TradeTargetChange {
  time: string;
  label: string;
  step: number | null;
  action: TradeTargetAction;
  price: number | null;
  amount: number | null;
  levels: string[];
  reason: string | null;
}

/** One journaled change of a trade's flow state (#325): a `flow state` line. */
export interface FlowStateChange {
  time: string;
  at: string | null;
  direction: TradeSide;
  state: FlowStateName;
  previous: FlowStateName | null;
  score: number | null;
  evidence: string[];
  target: number | null;
  stop: number | null;
  reward_pts: number | null;
  risk_pts: number | null;
  rr: number | null;
}

/** One past trade for the Overview's review mode (#321): `GET /api/trade-review`, read only. */
export interface TradeReview {
  asset: string;
  trade_id: string;
  found: boolean;
  side: TradeSide | null;
  mode: TradingMode;
  rule: string | null;
  reason: string | null;
  decided_at: string | null;
  first_fill: string | null;
  last_fill: string | null;
  closed_at: string | null;
  events: TradeEventData[];
  targets: TradeTargetChange[];
  days_read: string[];
  as_of: string;
  flow_states: FlowStateChange[];
  taken_over_at: string | null;
  taken_over_price: number | null;
  taken_over_reason: string | null;
}

/** The Times & Trades print a stamp was retargeted to (#371): its time, price, size, side. */
export interface FlowLabelAnchor {
  time: string;
  price: number;
  amount_btc: number;
  side: TradeSide;
}

/** What the Flow card and the DOM showed at the stamp (#371): a missing value is null, never 0. */
export interface FlowLabelSnapshot {
  price: number | null;
  flow_age_s: number | null;
  aggression_buy_btc: number | null;
  aggression_sell_btc: number | null;
  gate_min_ratio: number | null;
  gate_side: TradeSide | null;
  big_min_btc: number | null;
  big_buy_btc: number | null;
  big_sell_btc: number | null;
  big_net_btc: number | null;
  flow_tape_min_btc: number | null;
  flow_tape_max_btc: number | null;
  flow_tape_buy_btc: number | null;
  flow_tape_sell_btc: number | null;
  flow_tape_net_btc: number | null;
  dom_bid_btc: number | null;
  dom_ask_btc: number | null;
  dom_imbalance: number | null;
  dom_added_per_s: number | null;
  dom_pulled_per_s: number | null;
  spread: number | null;
}

/** The body of `POST /api/flow-labels`: one labelled moment. Any other key is refused. */
export interface FlowLabelInput {
  id: string | null;
  trade: string | null;
  direction: TradeSide | null;
  t: string;
  label: FlowLabelKind;
  note: string;
  source: FlowLabelSource;
  judged: FlowLabelJudged;
  anchor: FlowLabelAnchor | null;
  snapshot: FlowLabelSnapshot | null;
  stale: boolean;
}

/** One flow label as saved: a JSON line of the day file of its `t` (UTC). */
export interface FlowLabel {
  id: string;
  trade: string | null;
  direction: TradeSide | null;
  t: string;
  label: FlowLabelKind;
  note: string;
  created_at: string;
  updated_at: string;
  source: FlowLabelSource;
  judged: FlowLabelJudged;
  anchor: FlowLabelAnchor | null;
  snapshot: FlowLabelSnapshot | null;
  stale: boolean;
  case: string | null;
}

/** `GET /api/flow-labels?trade=&from=&to=` (#326): the trade's labels, oldest `t` first. */
export interface FlowLabelList {
  asset: string;
  trade: string;
  labels: FlowLabel[];
  days_read: string[];
  writable: boolean;
}

export interface FlowLabelSessionCount {
  session: FlowLabelSession;
  count: number;
}

export interface FlowLabelKindCount {
  label: FlowLabelKind;
  count: number;
}

/** `GET /api/flow-labels/coverage` (#371): the last 30 days' labels by session and kind. */
export interface FlowLabelCoverage {
  asset: string;
  days: number;
  first_day: string;
  last_day: string;
  total: number;
  live: number;
  sessions: FlowLabelSessionCount[];
  kinds: FlowLabelKindCount[];
  writable: boolean;
}

/** One cross-asset bar (#328): the index price's OHLC and its update count, the last mark */
export interface XmarketBarData {
  start: string;
  index_open: number | null;
  index_high: number | null;
  index_low: number | null;
  index_close: number | null;
  index_updates: number;
  mark_close: number | null;
  funding_rate: number | null;
  last_open: number | null;
  last_high: number | null;
  last_low: number | null;
  last_close: number | null;
  volume: number | null;
  quote_volume: number | null;
  trades: number | null;
  in_session: boolean;
  us_cash: boolean;
  fx_hours: boolean;
  source: string;
}

/** One synthetic DXY bar (#328): its log level at the legs' index open and close. Use the */
export interface XmarketDxyBar {
  start: string;
  open: number;
  close: number;
  in_session: boolean;
}

/** `GET /api/xmarkets` (#328): one symbol's bars starting in [from, to), oldest first, read */
export interface XmarketsData {
  symbol: string;
  market: string;
  interval: XmarketInterval;
  found: boolean;
  bars: XmarketBarData[];
  dxy: XmarketDxyBar[];
  caveat: string | null;
  as_of: string;
}

/** The flow state for one direction now (#325, `trading/flow_state.py`), in shadow. */
export interface FlowStateReading {
  direction: TradeSide;
  state: FlowStateName;
  score: number;
  evidence: string[];
  at: string;
  effective_usd: number[];
  net_usd: number;
  price_change: number;
  absorption: boolean;
  dom_bias: number | null;
  against_growing: boolean;
  spike: boolean;
}

/** `GET /api/flow-state` (#325): both directions' flow state from the recorder's last seconds. */
export interface FlowStateNow {
  asset: string;
  as_of: string;
  newest_end: string | null;
  stale: boolean;
  buy: FlowStateReading | null;
  sell: FlowStateReading | null;
}

/** The DOM as it stood at `time` (#330): the best 10 levels per side, best first. */
export interface ReplayBook {
  time: string;
  bids: [number, number][];
  asks: [number, number][];
}

/** [start, end): the flow recorder ran and kept the raw messages (#330). */
export interface RecordedSpan {
  start: string;
  end: string;
}

/** `GET /api/replay/book-tape?from=&to=` (#330): a past span's recorded DOM and trades. */
export interface BookTapeReplay {
  asset: string;
  start: string;
  end: string;
  tick_size: number;
  recorded: RecordedSpan[];
  books: ReplayBook[];
  trades: TapeTrade[];
}

/** A return of the price to a level (#348). */
export interface LevelRevisit {
  at: string;
  outcome: LevelOutcome;
}

/** One event kept at its price (#348). */
export interface LevelMemoryEvent {
  id: string;
  kind: LevelMemoryKind;
  source: LevelMemorySource;
  time: string;
  last: string;
  price: number;
  side: LevelKind;
  text: string;
  revisits: LevelRevisit[];
  revisit_count: number;
  checked_until: string | null;
}

/** A `level_usd` wide level (its lower edge) with its events, newest first (at most 4). */
export interface LevelMemoryLevel {
  price: number;
  events: LevelMemoryEvent[];
}

/** `GET /api/level-memory` (#348): the flow events of the last 5 UTC days, by level. */
export interface LevelMemoryData {
  asset: string;
  as_of: string;
  since: string;
  live_since: string | null;
  candles_until: string | null;
  level_usd: number;
  near_bp: number;
  away_bp: number;
  break_bp: number;
  levels: LevelMemoryLevel[];
}

/** `GET /api/entry-gate` (#347): the entries' flow gate as the bot reads it, for the Flow */
export interface EntryGateData {
  version: string;
  min_ratio: number;
  min_net_usd: number;
  half_life_s: number;
}

/** One 5-minute bar of a macro series (#350), by its open. `high`/`low` null: not known (the */
export interface MacroBar {
  start: string;
  open: number;
  high: number | null;
  low: number | null;
  close: number;
  volume: number | null;
  open_market: boolean;
}

/** A span [start, end) when a macro series' market is closed (#350): shaded on its pane. */
export interface MacroSpan {
  start: string;
  end: string;
}

/** One macro series (#350): its 5-minute bars in [from, to), oldest first, and where they */
export interface MacroSeries {
  key: string;
  pane: MacroPane;
  label: string;
  source: MacroSource | null;
  kind: MacroKind;
  unit: string;
  bars: MacroBar[];
  last_start: string | null;
  age_s: number | null;
  stale: boolean;
  stale_after_s: number;
  market_open: boolean;
  change_30m: number | null;
  rho_24h: number | null;
  rho_n: number;
  waiting: string | null;
  note: string | null;
  closed: MacroSpan[];
}

/** `GET /api/macro?from=&to=` (#350): the macro panes' series, read only. Context, not a */
export interface MacroData {
  start: string;
  end: string;
  as_of: string;
  series: MacroSeries[];
}

export type MarketMessage = CandleMessage | IndicatorMessage | FreshnessMessage | WallsMessage | SigmaMessage | TradeEventMessage | OpenTradeMessage | ManualStateMessage | BotOrdersMessage;
export type FlowMessage = TradeMessage | BookMessage | DayDeltaMessage | ShadowLiveMessage;
export type AccountStreamMessage = AccountMessage | RegimeMessage;
