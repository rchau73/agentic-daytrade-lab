// The trade playback's DOM and tapes (#330): a `FlowStore` fed the recorded book and trades as of
// the playback time, so the live panels (BookColumn, TapeTable, AggressionMeter) draw it as they
// draw the live stream.
//
// - `show(t)` is called each time the player emits: every animation frame while it plays, never
//   while it is paused, so nothing moves while paused.
// - Going forward a little, only the trades since the last `t` are added, in one message, and the
//   book only when its second changes: at 10–20× that is one store change per frame, which the
//   store draws once per animation frame (its schedule), never once per trade.
// - A seek (back, or more than a chunk ahead) starts a new store: the trades of the last minute
//   before `t`, then the book at `t`. The chunk at `t` is asked for first.
// - Where the recorder did not run, the panels show nothing and say "No recorded book for this
//   time"; a second whose book is missing shows an empty book, never the one before.
import type { ReplayBook, TapeTrade } from "../schema";
import { FlowStore, type Schedule } from "./flow";
import {
  BACKLOG_S,
  bookAt,
  ChunkCache,
  chunkOf,
  CHUNK_S,
  recordedAt,
  tradesIn,
  type FetchChunk,
} from "./replay";

export type ReplayStatus = "loading" | "ready" | "unrecorded" | "error";

/** What the panels draw: replaced (a new object) only when the store or the status changes. */
export interface ReplayView {
  store: FlowStore;
  status: ReplayStatus;
}

const iso = (t: number) => new Date(t * 1000).toISOString();

export class ReplayFlow {
  view: ReplayView;
  /** The recorder ran at the shown time but the book of that second is not known (a gap). */
  bookMissing = false;
  private readonly cache: ChunkCache;
  private t: number | null = null;
  /** The time the store shows; null after a reset. */
  private shownT: number | null = null;
  private shownBook: ReplayBook | null | undefined = undefined;
  private readonly listeners = new Set<() => void>();

  constructor(
    fetchChunk: FetchChunk,
    private readonly window: { from: number; to: number },
    private readonly asset: string,
    private readonly schedule?: Schedule,
    now?: () => number,
  ) {
    this.cache = new ChunkCache(fetchChunk, () => this.render(), now);
    this.view = { store: this.newStore(), status: "loading" };
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** The panels at the playback time `t` (UTC seconds). */
  show(t: number): void {
    this.t = t;
    this.cache.want(t, this.window);
    this.render();
  }

  /** Leaving the review: the requests are cancelled. `show` starts again from nothing. */
  stop(): void {
    this.cache.stop();
    this.shownT = null;
  }

  private render(): void {
    const t = this.t;
    if (t === null) return;
    const k = chunkOf(t);
    const chunk = this.cache.get(k);
    if (chunk === null) {
      this.reset(this.cache.failed(k) ? "error" : "loading");
      return;
    }
    if (!recordedAt(chunk, t)) {
      this.reset("unrecorded");
      return;
    }
    const last = this.shownT;
    if (last !== null && t >= last && t - last <= CHUNK_S && this.loaded(last, t)) {
      this.addTrades(last, t);
    } else {
      const from = Math.max(t - BACKLOG_S, this.window.from);
      const before = chunkOf(from);
      if (before < k && this.cache.get(before) === null && !this.cache.failed(before)) {
        this.reset("loading"); // the tapes' last minute is on its way
        return;
      }
      this.setView(this.newStore(), "ready");
      this.shownBook = undefined;
      this.addTrades(from, t);
    }
    const book = bookAt(chunk, t);
    if (book !== this.shownBook) {
      this.shownBook = book;
      this.bookMissing = book === null;
      this.view.store.apply({
        v: 1,
        type: "book",
        asset: this.asset,
        ts: iso(t),
        data: { snapshot: true, tick_size: chunk.tickSize, bids: book?.bids ?? [], asks: book?.asks ?? [], added: [], pulled: [] },
      });
    }
    this.shownT = t;
    this.setView(this.view.store, "ready");
  }

  /** Whether every chunk from `from`'s to `to`'s is loaded. */
  private loaded(from: number, to: number): boolean {
    for (let j = chunkOf(from); j <= chunkOf(to); j++) if (this.cache.get(j) === null) return false;
    return true;
  }

  /** The trades in (after, upTo] from the loaded chunks, in one message. */
  private addTrades(after: number, upTo: number): void {
    const trades: TapeTrade[] = [];
    for (let j = chunkOf(after); j <= chunkOf(upTo); j++) {
      const chunk = this.cache.get(j);
      if (chunk) trades.push(...tradesIn(chunk, after, upTo));
    }
    if (trades.length === 0) return;
    this.view.store.apply({ v: 1, type: "trade", asset: this.asset, ts: iso(upTo), data: { trades } });
  }

  /** Nothing to show at `t`: an empty store. */
  private reset(status: ReplayStatus): void {
    const empty = this.shownT === null && !this.view.store.connected;
    this.shownT = null;
    this.shownBook = undefined;
    this.bookMissing = false;
    this.setView(empty ? this.view.store : this.newStore(), status);
  }

  private newStore(): FlowStore {
    return new FlowStore(this.schedule);
  }

  private setView(store: FlowStore, status: ReplayStatus): void {
    if (store === this.view.store && status === this.view.status) return;
    this.view = { store, status };
    for (const listener of this.listeners) listener();
  }
}
