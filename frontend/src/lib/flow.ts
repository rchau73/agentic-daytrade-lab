// One store for `WS /ws/flow` (ADR 0008: one store per stream, read with useSyncExternalStore):
// the prints of the tapes (#113: fills of one millisecond and side aggregated), the day's delta,
// the book the DOM ladders, the added/pulled flags, and the shadow detector's live marks (#201).
import {
  SCHEMA_VERSION,
  type BookData,
  type DayDeltaData,
  type FlowMessage,
  type TapeTrade,
  type TradeData,
} from "../schema";
import { DayDelta } from "./aggression";
import type { BookSide, Level } from "./book";
import type { ParsedAs } from "./connection";
import { Ladder } from "./ladder";
import { NetLiquidity } from "./netLiquidity";
import { byTimeAndSeq, joinFill, printKey, type Print } from "./prints";
import { applyLive, isShadowLive, NO_LIVE, type LiveState } from "./shadowLive";

/** Prints kept, newest first: 5 minutes of the busiest feed seen (about 54 trades a second,
 * fewer prints once aggregated), so the 5-minute lines and the 60 s meter are whole. */
export const KEEP_PRINTS = 20_000;
/** A fill joins a print at most this long after the newest print (the same millisecond). */
const OPEN_MS = 2000;
/** How long an added or pulled flag shows in the price cell (handoff: 1 s), by the server's clock. */
export const FLAG_MS = 1000;
/** How long the store keeps a flag: the DOM's Shadow lane shows it 3 s, then fades it over 2 s
 * (#182, `shadowMarks.ts`'s `LANE_FLAG_MS`). */
export const FLAG_KEEP_MS = 5000;

export type FlagKind = "added" | "pulled";

export interface Flag {
  side: BookSide;
  price: number;
  kind: FlagKind;
  /** The server's time of the message that raised it (ms). */
  at: number;
}

type Listener = () => void;
/** Runs the listeners later: the page passes requestAnimationFrame, so however many messages
 * come (on the raw channels, up to 20 a second each way), it redraws at most once a frame. */
export type Schedule = (run: () => void) => void;
const now: Schedule = (run) => run();

export class FlowStore {
  /** Every print, newest first: small fills too, since they add up to an order's size. */
  prints: Print[] = [];
  /** The newest fill (the last traded price), or null before the first trade. */
  lastFill: TapeTrade | null = null;
  /** The UTC day's net delta by order size (#113). */
  day = new DayDelta();
  /** The DOM's price ladder (#113): fed every fill as it comes, drawn once a frame. */
  ladder = new Ladder(40);
  private ladderGroup = 1;
  bids = new Map<number, number>();
  asks = new Map<number, number>();
  tickSize = 0.5;
  /** False until the first book message. */
  hasBook = false;
  /** False until the first message of any kind. */
  connected = false;
  flags: Flag[] = [];
  /** #390: the BTC added minus pulled by price over the last 5 minutes (the DOM's "+/− 5m"). */
  net = new NetLiquidity();
  /** The server's time of the last message (ms): the tapes' and flags' "now". */
  serverNow = 0;
  /** The shadow detector's live marks (#201): replaced (a new object) by each `shadow` message,
   * so the page can compare it. */
  live: LiveState = NO_LIVE;
  revision = 0;
  private seen = new Set<string>();
  /** The recent prints by millisecond and side: where a late fill of a sweep joins. */
  private open = new Map<string, Print>();
  private listeners = new Set<Listener>();
  private scheduled = false;

  constructor(
    private readonly schedule: Schedule = now,
    /** The page's monotonic clock (ms): when a `shadow` message came (its heartbeat's age). */
    private readonly clock: () => number = () => performance.now(),
  ) {}

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  apply(message: FlowMessage): void {
    this.connected = true;
    this.serverNow = Math.max(this.serverNow, Date.parse(message.ts));
    this.net.expire(this.serverNow);
    if (message.type === "trade") this.addTrades(message.data);
    else if (message.type === "book") this.applyBook(message.data);
    else if (message.type === "day_delta") this.loadDay(message.data);
    else this.live = applyLive(this.live, message.data, Date.parse(message.ts), this.clock());
    this.changed();
  }

  /** Tell the page, at most once per scheduled run (an animation frame on the page). */
  private changed(): void {
    this.revision += 1;
    if (this.scheduled) return;
    this.scheduled = true;
    this.schedule(() => {
      this.scheduled = false;
      for (const listener of this.listeners) listener();
    });
  }

  /** The ladder the DOM draws: `rows` tall, grouped by `group`, auto-centering or not. */
  setLadder(rows: number, group: number, auto: boolean): void {
    if (this.ladder.rows !== rows) {
      const last = this.ladder.last;
      this.ladder = new Ladder(rows);
      this.ladder.last = last;
    }
    this.ladder.auto = auto;
    this.ladderGroup = group;
    this.ladder.configure(group, this.tickSize);
    this.anchorLadder();
    this.changed();
  }

  /** ⟳ Center: on the last traded price (the mid before any trade), or on `at` (#182: a
   * selected detection off the ladder). */
  centerLadder(at?: number): void {
    const price = at ?? this.lastFill?.price ?? this.mid();
    if (price !== null) this.ladder.recenter(price);
    this.changed();
  }

  /** #399: the owner's scroll, `rows` up (negative: down). */
  scrollLadder(rows: number): void {
    this.ladder.scroll(rows);
    this.changed();
  }

  /** #399: the price the ladder returns to (the last traded, the mid before any trade). */
  ladderPrice(): number | null {
    return this.lastFill?.price ?? this.mid();
  }

  /** #399: back on the price after a scroll, the traded counts kept. */
  backLadder(): void {
    const price = this.ladderPrice();
    if (price !== null) this.ladder.back(price);
    this.changed();
  }

  private anchorLadder(): void {
    if (this.ladder.centred()) return;
    const price = this.lastFill?.price ?? this.mid();
    if (price !== null) this.ladder.recenter(price);
  }

  /** The flags still showing, by the server's clock: `ms` after they came (the price cell's 1 s,
   * or the Shadow lane's 5 s). */
  activeFlags(ms: number = FLAG_MS): Flag[] {
    return this.flags.filter((f) => this.serverNow - f.at < ms);
  }

  levels(side: BookSide): Level[] {
    const book = side === "bid" ? this.bids : this.asks;
    return [...book];
  }

  /** The server's day delta: it counts every trade this page has had so far (#113). */
  private loadDay(data: DayDeltaData): void {
    this.day.load(data);
  }

  private addTrades(data: TradeData): void {
    // ISO times in one format sort as strings; within a millisecond, by Deribit's sequence.
    const fresh = data.trades.filter((t) => !this.seen.has(t.id)).sort(byTimeAndSeq);
    if (fresh.length === 0) return;
    // This message's new prints, oldest first, then put on top in one go (not one splice each).
    const added: Print[] = [];
    const addedAt = new Map<string, number>();
    for (const fill of fresh) {
      this.seen.add(fill.id);
      const key = printKey(fill);
      const before = this.open.get(key);
      const after = joinFill(before, fill);
      this.open.set(key, after);
      const inBatch = addedAt.get(key);
      const inPrints = before === undefined || inBatch !== undefined ? -1 : this.prints.indexOf(before);
      if (inBatch !== undefined && added[inBatch] === before) {
        added[inBatch] = after;
        this.day.move(before, after);
      } else if (inPrints >= 0) {
        this.prints[inPrints] = after;
        this.day.move(before, after);
      } else {
        addedAt.set(key, added.length);
        added.push(after);
        this.day.move(undefined, after);
      }
    }
    const head = this.prints[0];
    if (head === undefined || added.every((p) => p.time >= head.time)) {
      this.prints = [...added.reverse(), ...this.prints];
    } else {
      for (const p of added) this.insert(p);
    }
    const newest = fresh[fresh.length - 1];
    if (newest !== undefined && (this.lastFill === null || newest.time >= this.lastFill.time)) {
      this.lastFill = newest;
    }
    this.trim();
    this.ladder.addFills(fresh);
  }

  /** A new print at its place by time, newest first (almost always the top). */
  private insert(print: Print): void {
    let i = 0;
    while (i < this.prints.length && (this.prints[i]?.time ?? "") > print.time) i += 1;
    this.prints.splice(i, 0, print);
  }

  private trim(): void {
    if (this.prints.length > KEEP_PRINTS) {
      for (const old of this.prints.splice(KEEP_PRINTS)) {
        for (const f of old.fills) this.seen.delete(f.id);
        if (this.open.get(old.key) === old) this.open.delete(old.key);
      }
    }
    const newest = this.prints[0];
    if (newest === undefined) return;
    const cutoff = newest.at - OPEN_MS;
    for (const [key, print] of this.open) if (print.at < cutoff) this.open.delete(key);
  }

  private applyBook(data: BookData): void {
    this.tickSize = data.tick_size;
    // A flag's side: where its price rested before this message (a pulled level is gone after
    // it) or after it (an added one may be new); else the side of the mid it was on.
    const before = { bids: new Set(this.bids.keys()), asks: new Set(this.asks.keys()), mid: this.mid() };
    if (data.snapshot) {
      this.bids = new Map();
      this.asks = new Map();
    }
    for (const [book, levels] of [
      [this.bids, data.bids],
      [this.asks, data.asks],
    ] as const) {
      for (const [price, btc] of levels) {
        if (btc > 0) book.set(price, btc);
        else book.delete(price);
      }
    }
    this.hasBook = true;
    this.ladder.configure(this.ladderGroup, this.tickSize);
    this.anchorLadder();
    const sideOf = (price: number): BookSide => {
      if (before.bids.has(price) || this.bids.has(price)) return "bid";
      if (before.asks.has(price) || this.asks.has(price)) return "ask";
      const mid = before.mid ?? this.mid();
      return mid !== null && price < mid ? "bid" : "ask";
    };
    const flags = this.activeFlags(FLAG_KEEP_MS);
    for (const [kind, levels] of [
      ["added", data.added],
      ["pulled", data.pulled],
    ] as const) {
      for (const [price, btc] of levels) {
        const side = sideOf(price);
        flags.push({ side, price, kind, at: this.serverNow });
        this.net.add(side, price, kind === "added" ? btc : -btc, this.serverNow);
      }
    }
    this.flags = flags;
  }

  bestBid(): number | null {
    return this.bids.size ? Math.max(...this.bids.keys()) : null;
  }

  bestAsk(): number | null {
    return this.asks.size ? Math.min(...this.asks.keys()) : null;
  }

  mid(): number | null {
    const bid = this.bestBid();
    const ask = this.bestAsk();
    return bid === null || ask === null ? null : (bid + ask) / 2;
  }
}

// --- reading the messages --------------------------------------------------------------------

const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLevels(v: unknown): v is [number, number][] {
  return Array.isArray(v) && v.every((l) => Array.isArray(l) && l.length === 2 && num(l[0]) && num(l[1]));
}

function isTrade(t: unknown): t is TapeTrade {
  return (
    isObject(t) &&
    typeof t.id === "string" &&
    num(t.seq) &&
    typeof t.time === "string" &&
    ["price", "amount", "amount_btc"].every((k) => num(t[k])) &&
    (t.side === "buy" || t.side === "sell") &&
    typeof t.large === "boolean" &&
    typeof t.block === "boolean"
  );
}

function isBook(d: Record<string, unknown>): d is Record<string, unknown> & BookData {
  return (
    typeof d.snapshot === "boolean" &&
    num(d.tick_size) &&
    isLevels(d.bids) &&
    isLevels(d.asks) &&
    isLevels(d.added) &&
    isLevels(d.pulled)
  );
}

function isDay(d: Record<string, unknown>): d is Record<string, unknown> & DayDeltaData {
  return typeof d.day === "string" && typeof d.since === "string" && isLevels(d.net);
}

/** One `WS /ws/flow` message; another schema version is refused, as on `/ws/market`. */
export function parseFlowMessage(text: string): ParsedAs<FlowMessage> {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { ok: false, reason: "malformed", detail: "not JSON" };
  }
  if (!isObject(raw)) return { ok: false, reason: "malformed", detail: "not an object" };
  if (raw.v !== SCHEMA_VERSION) {
    return { ok: false, reason: "version", detail: `schema version ${String(raw.v)}` };
  }
  if (typeof raw.asset !== "string" || typeof raw.ts !== "string" || !isObject(raw.data)) {
    return { ok: false, reason: "malformed", detail: "no asset, ts or data" };
  }
  const data = raw.data;
  const head = { v: 1, asset: raw.asset, ts: raw.ts } as const;
  switch (raw.type) {
    case "trade":
      if (!Array.isArray(data.trades) || !data.trades.every(isTrade)) {
        return { ok: false, reason: "malformed", detail: "bad trade data" };
      }
      return { ok: true, message: { ...head, type: "trade", data: { trades: data.trades } } };
    case "book":
      if (!isBook(data)) return { ok: false, reason: "malformed", detail: "bad book data" };
      return { ok: true, message: { ...head, type: "book", data } };
    case "day_delta":
      if (!isDay(data)) return { ok: false, reason: "malformed", detail: "bad day delta" };
      return { ok: true, message: { ...head, type: "day_delta", data } };
    case "shadow":
      if (!isShadowLive(data)) return { ok: false, reason: "malformed", detail: "bad shadow data" };
      return { ok: true, message: { ...head, type: "shadow", data } };
    default:
      return { ok: false, reason: "unknown-type", detail: String(raw.type) };
  }
}
