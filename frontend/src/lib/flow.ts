// One store for `WS /ws/flow` (ADR 0008: one store per stream, read with useSyncExternalStore):
// the trades of the tapes, the book the DOM groups, and the added/pulled flags.
import {
  SCHEMA_VERSION,
  type BookData,
  type FlowMessage,
  type TapeTrade,
  type TradeData,
} from "../schema";
import type { BookSide, Level } from "./book";
import type { ParsedAs } from "./connection";
import { MIN_BTC } from "./tapeFilters";

/** Trades kept, newest first: 5 minutes of prints down to the smallest threshold (0.01 BTC) on
 * most days. On a very busy day the lowest thresholds' 5-minute lines may cover less. */
export const KEEP_TRADES = 10_000;
/** How long an added or pulled flag shows (handoff: 1 s), by the server's clock. */
export const FLAG_MS = 1000;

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
  /** Newest first; only what a tape can show (>= 0.01 BTC, the lowest threshold). */
  trades: TapeTrade[] = [];
  bids = new Map<number, number>();
  asks = new Map<number, number>();
  tickSize = 0.5;
  /** False until the first book message. */
  hasBook = false;
  /** False until the first message of any kind. */
  connected = false;
  flags: Flag[] = [];
  /** The server's time of the last message (ms): the tapes' and flags' "now". */
  serverNow = 0;
  revision = 0;
  private seen = new Set<string>();
  private listeners = new Set<Listener>();
  private scheduled = false;

  constructor(private readonly schedule: Schedule = now) {}

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  apply(message: FlowMessage): void {
    this.connected = true;
    this.serverNow = Math.max(this.serverNow, Date.parse(message.ts));
    if (message.type === "trade") this.addTrades(message.data);
    else this.applyBook(message.data);
    this.revision += 1;
    if (this.scheduled) return;
    this.scheduled = true;
    this.schedule(() => {
      this.scheduled = false;
      for (const listener of this.listeners) listener();
    });
  }

  /** The flags still showing, by the server's clock. */
  activeFlags(): Flag[] {
    return this.flags.filter((f) => this.serverNow - f.at < FLAG_MS);
  }

  levels(side: BookSide): Level[] {
    const book = side === "bid" ? this.bids : this.asks;
    return [...book];
  }

  private addTrades(data: TradeData): void {
    const fresh = data.trades.filter((t) => t.amount_btc >= MIN_BTC && !this.seen.has(t.id));
    if (fresh.length === 0) return;
    // ISO times in one format sort as strings; the sort is stable, so a batch keeps its order.
    const all = [...fresh.reverse(), ...this.trades];
    all.sort((a, b) => (a.time < b.time ? 1 : a.time > b.time ? -1 : 0));
    this.trades = all.slice(0, KEEP_TRADES);
    this.seen = new Set(this.trades.map((t) => t.id));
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
    const sideOf = (price: number): BookSide => {
      if (before.bids.has(price) || this.bids.has(price)) return "bid";
      if (before.asks.has(price) || this.asks.has(price)) return "ask";
      const mid = before.mid ?? this.mid();
      return mid !== null && price < mid ? "bid" : "ask";
    };
    const flags = this.activeFlags();
    for (const [kind, levels] of [
      ["added", data.added],
      ["pulled", data.pulled],
    ] as const) {
      for (const [price] of levels) flags.push({ side: sideOf(price), price, kind, at: this.serverNow });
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
    default:
      return { ok: false, reason: "unknown-type", detail: String(raw.type) };
  }
}
