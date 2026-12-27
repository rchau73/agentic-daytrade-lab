// One store for `WS /ws/market` and `GET /api/candles` (ADR 0008: one store per stream, read
// with useSyncExternalStore). Bars are kept per timeframe and upserted by their start time, so a
// forming candle sent 4 times a second replaces itself, and a candle's indicator sent again
// with its swing replaces the old one. The walls rows (#28) are kept by their `computed_at`,
// oldest first, so a new row adds a band and the old ones stay in the history at their time.
import type {
  BotOrdersData,
  CandleData,
  CandleHistory,
  FreshnessData,
  IndicatorData,
  ManualStateData,
  MarketMessage,
  OpenTradeData,
  SigmaData,
  Timeframe,
  TradeEventData,
  WallsData,
  WallsHistory,
} from "../schema";
import { toTime } from "./messages";
import { trackBotMoves, type BotMoves } from "./botOrders";

export const TIMEFRAMES: readonly Timeframe[] = ["5m", "30s", "15m", "1h"];

export interface Bar {
  time: number;
  candle?: CandleData;
  indicator?: IndicatorData;
}

export interface Series {
  /** Oldest first. */
  bars: Bar[];
  loaded: boolean;
  /** Bumped on every change; `reset` when a bar other than the last two changed. */
  revision: number;
  reset: boolean;
}

export interface Freshness {
  data: FreshnessData;
  /** When the server sent it (its clock). */
  ts: string;
  /** When it arrived (this page's monotonic clock, ms), to age it between messages. */
  receivedAt: number;
}

export interface Levels {
  /** The walls rows, oldest first; empty until the history or the first message arrives. */
  walls: WallsData[];
  /** Whether a walls message or the walls history arrived (until then: neither state shows). */
  wallsKnown: boolean;
  /** Today's σ; null for a day with no IV; undefined until the `sigma` message arrives. */
  sigma: SigmaData | null | undefined;
  revision: number;
}

export interface Trades {
  /** The bot's trade events (#109), oldest first: the chart's markers and stop lines. */
  events: TradeEventData[];
  /** The open trade; null: none; undefined until the server said. */
  open: OpenTradeData | null | undefined;
  revision: number;
}

/** At most this many trade events are kept (the charts show a few days). */
export const MAX_TRADE_EVENTS = 5000;

/** At most this many walls rows are kept (two days of minutes): the history the charts show. */
export const MAX_WALL_ROWS = 2 * 24 * 60;

export interface Link {
  state: "connecting" | "open" | "lost";
  attempt: number;
  /** When the next attempt starts (monotonic ms), while lost. */
  retryAt: number | null;
  /** When the link was lost (monotonic ms). */
  lostAt: number | null;
  /** Why it was refused, when the server spoke a schema this page does not know. */
  refused: string | null;
}

type Listener = () => void;

export class MarketStore {
  private series = {} as Record<Timeframe, Series>;
  private index = {} as Record<Timeframe, Map<number, Bar>>;
  private listeners = new Set<Listener>();
  asset = "BTC";
  freshness: Freshness | null = null;
  link: Link = { state: "connecting", attempt: 0, retryAt: null, lostAt: null, refused: null };
  /** Bumped when the freshness or the link changes. */
  statusRevision = 0;
  levels: Levels = { walls: [], wallsKnown: false, sigma: undefined, revision: 0 };
  trades: Trades = { events: [], open: undefined, revision: 0 };
  /** The manual desk (#269): the bot's state for manual trading; the chart UI is #270. */
  manual: ManualStateData | null = null;
  /** The bot's own resting orders (`bot_orders`): its trade's lines on the 5 min and 30 s charts. */
  botOrders: BotOrdersData | null = null;
  /** The orders the bot just moved, for their "moved from" tag (`lib/botOrders.ts`). */
  botMoves: BotMoves = new Map();

  constructor() {
    for (const tf of TIMEFRAMES) {
      this.series[tf] = { bars: [], loaded: false, revision: 0, reset: true };
      this.index[tf] = new Map();
    }
  }

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  get(tf: Timeframe): Series {
    return this.series[tf];
  }

  /** A history answer: it replaces the series, keeping any newer bar the stream already sent. */
  loadHistory(history: CandleHistory): void {
    const tf = history.tf;
    const old = this.index[tf];
    const fresh = new Map<number, Bar>();
    for (const candle of history.candles) {
      const time = toTime(candle.start);
      fresh.set(time, { time, candle });
    }
    for (const indicator of history.indicators) {
      const time = toTime(indicator.start);
      fresh.set(time, { ...(fresh.get(time) ?? { time }), indicator });
    }
    const lastLoaded = Math.max(-Infinity, ...fresh.keys());
    for (const [time, bar] of old) if (time > lastLoaded) fresh.set(time, bar);
    this.index[tf] = fresh;
    const bars = [...fresh.values()].sort((a, b) => a.time - b.time);
    this.commit(tf, { bars, loaded: true, reset: true });
  }

  /** #322: the trade playback's candles for one timeframe, replacing the series outright: a
   * seek back drops the bars after the new time (`loadHistory` would keep them). */
  replaceHistory(history: CandleHistory): void {
    this.index[history.tf] = new Map();
    this.loadHistory(history);
  }

  /** #322: the trade playback's walls rows, replacing the list outright. */
  replaceWalls(walls: WallsData[]): void {
    this.setWalls(walls);
  }

  /** #322: the trade playback's marks, replacing the list outright. */
  replaceTradeEvents(events: TradeEventData[]): void {
    this.trades = { ...this.trades, events, revision: this.trades.revision + 1 };
    this.emit();
  }

  /** `GET /api/walls`: the window's rows, merged with any the stream already sent. */
  loadWalls(history: WallsHistory): void {
    this.setWalls(mergeWalls(this.levels.walls, history.walls));
  }

  apply(message: MarketMessage, receivedAt: number): void {
    if (message.type === "freshness") {
      this.freshness = { data: message.data, ts: message.ts, receivedAt };
      this.statusChanged();
      return;
    }
    if (message.type === "walls") {
      this.setWalls(mergeWalls(this.levels.walls, [message.data]));
      return;
    }
    if (message.type === "sigma") {
      this.levels = { ...this.levels, sigma: message.data, revision: this.levels.revision + 1 };
      this.emit();
      return;
    }
    if (message.type === "trade_event") {
      this.trades = {
        ...this.trades,
        events: mergeTradeEvents(this.trades.events, message.data),
        revision: this.trades.revision + 1,
      };
      this.emit();
      return;
    }
    if (message.type === "bot_orders") {
      this.botMoves = trackBotMoves(this.botOrders, message.data, this.botMoves, receivedAt);
      this.botOrders = message.data;
      this.emit();
      return;
    }
    if (message.type === "manual_state") {
      this.manual = message.data;
      this.emit();
      return;
    }
    if (message.type === "open_trade") {
      this.trades = { ...this.trades, open: message.data, revision: this.trades.revision + 1 };
      this.emit();
      return;
    }
    const tf = message.data.tf;
    const time = toTime(message.data.start);
    const index = this.index[tf];
    const prev = index.get(time);
    const bar: Bar =
      message.type === "candle"
        ? { time, indicator: prev?.indicator, candle: message.data }
        : { time, candle: prev?.candle, indicator: message.data };
    index.set(time, bar);
    const series = this.get(tf);
    const bars = series.bars.slice();
    const last = bars.at(-1);
    let reset = false;
    if (!last || time > last.time) {
      bars.push(bar);
    } else {
      const i = bars.findIndex((b) => b.time === time);
      if (i >= 0) {
        bars[i] = bar;
        reset = i < bars.length - 2;
      } else {
        bars.push(bar);
        bars.sort((a, b) => a.time - b.time);
        reset = true;
      }
    }
    this.commit(tf, { bars, loaded: series.loaded, reset });
  }

  setLink(link: Partial<Link>): void {
    this.link = { ...this.link, ...link };
    this.statusChanged();
  }

  private setWalls(walls: WallsData[]): void {
    this.levels = { ...this.levels, walls, wallsKnown: true, revision: this.levels.revision + 1 };
    this.emit();
  }

  private commit(tf: Timeframe, next: Omit<Series, "revision">): void {
    const revision = this.get(tf).revision + 1;
    this.series[tf] = { ...next, revision };
    this.emit();
  }

  private statusChanged(): void {
    this.statusRevision += 1;
    this.emit();
  }

  private emit(): void {
    for (const listener of this.listeners) listener();
  }
}

/** The rows of both lists by `computed_at` (a row sent again replaces itself), oldest first. */
export function mergeWalls(old: readonly WallsData[], added: readonly WallsData[]): WallsData[] {
  const last = old.at(-1);
  const first = added[0];
  if (added.length === 1 && first && (!last || toTime(first.computed_at) > toTime(last.computed_at))) {
    return [...old, first].slice(-MAX_WALL_ROWS); // the usual case: the next minute's row
  }
  const byTime = new Map<number, WallsData>();
  for (const row of [...old, ...added]) byTime.set(toTime(row.computed_at), row);
  return [...byTime.entries()]
    .sort(([a], [b]) => a - b)
    .map(([, row]) => row)
    .slice(-MAX_WALL_ROWS);
}

function eventKey(e: TradeEventData): string {
  return `${e.kind}|${e.time}|${e.label}|${e.trade_id ?? ""}`;
}

/** The events with `added` in time order; an event sent again (a reconnect's snapshot) is kept once. */
export function mergeTradeEvents(old: readonly TradeEventData[], added: TradeEventData): TradeEventData[] {
  const key = eventKey(added);
  if (old.some((e) => eventKey(e) === key)) return old as TradeEventData[];
  const out = [...old, added];
  const last = old.at(-1);
  if (last && toTime(added.time) < toTime(last.time)) {
    out.sort((a, b) => toTime(a.time) - toTime(b.time));
  }
  return out.slice(-MAX_TRADE_EVENTS);
}
