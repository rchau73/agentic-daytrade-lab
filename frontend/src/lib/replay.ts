// The trade playback's DOM and tapes (#330): the recorded book and trades "as of t". Pure parts
// (the chunks, what shows at `t`) and the chunk cache; `lib/replayFlow.ts` feeds them to the
// panels.
//
// - `GET /api/replay/book-tape?from=&to=` serves one chunk: a book a second (the best 10 levels
//   per side, stamped with the second's end) and the trades, at most 5 minutes a call. The page
//   asks for 60 s chunks on the UTC minute grid.
// - The cache asks for t's chunk first, then the one before (the tapes' last minute on a seek)
//   and `AHEAD` after, inside the review's window. It keeps `MAX_CHUNKS` at most, dropping the
//   farthest from t; a failed chunk is asked again after `RETRY_MS`.
// - The DOM at `t` is the book of the second that ended at or before `t`, if that second was
//   recorded: a missing second shows as missing, never as the book before it.
import type { BookTapeReplay, ReplayBook, TapeTrade } from "../schema";
import { countAtOrBefore } from "./playback";

/** One request's span (s): 60 s, on the UTC minute grid. */
export const CHUNK_S = 60;
/** Chunks asked ahead of t's: 3 minutes, 9 s of real time at 20×. */
export const AHEAD = 3;
/** Chunks kept at most. */
export const MAX_CHUNKS = 10;
/** A failed chunk is asked again after this long (ms). */
export const RETRY_MS = 3000;
/** On a seek the tapes start again with the trades of this many seconds before t. */
export const BACKLOG_S = 60;

/** One chunk, its times in UTC seconds, sorted, for the binary searches. */
export interface Chunk {
  start: number;
  end: number;
  tickSize: number;
  books: ReplayBook[];
  bookTimes: number[];
  trades: TapeTrade[];
  tradeTimes: number[];
  /** Where the recorder ran: [start, end) spans. */
  recorded: [number, number][];
}

const seconds = (iso: string) => Date.parse(iso) / 1000;

/** The chunk holding `t`. */
export function chunkOf(t: number): number {
  return Math.floor(t / CHUNK_S);
}

export function parseChunk(reply: BookTapeReplay): Chunk {
  const books = [...reply.books].sort((a, b) => seconds(a.time) - seconds(b.time));
  const trades = [...reply.trades].sort((a, b) => seconds(a.time) - seconds(b.time) || a.seq - b.seq);
  return {
    start: seconds(reply.start),
    end: seconds(reply.end),
    tickSize: reply.tick_size,
    books,
    bookTimes: books.map((b) => seconds(b.time)),
    trades,
    tradeTimes: trades.map((t) => seconds(t.time)),
    recorded: reply.recorded.map((s) => [seconds(s.start), seconds(s.end)]),
  };
}

/** The book at `t`: the one stamped in (t − 1 s, t], else null (that second was not recorded). */
export function bookAt(chunk: Chunk, t: number): ReplayBook | null {
  const i = countAtOrBefore(chunk.bookTimes, t) - 1;
  const at = chunk.bookTimes[i];
  return at !== undefined && at > t - 1 ? (chunk.books[i] ?? null) : null;
}

/** The chunk's trades in (after, upTo], oldest first. */
export function tradesIn(chunk: Chunk, after: number, upTo: number): TapeTrade[] {
  return chunk.trades.slice(countAtOrBefore(chunk.tradeTimes, after), countAtOrBefore(chunk.tradeTimes, upTo));
}

/** Whether the recorder ran at `t`. */
export function recordedAt(chunk: Chunk, t: number): boolean {
  return chunk.recorded.some(([start, end]) => start <= t && t < end);
}

/** The chunks to ask for at `t`, most needed first: t's, the one before, then `AHEAD` after; only
 * those that meet the window. */
export function wantedChunks(t: number, window: { from: number; to: number }): number[] {
  const k = chunkOf(t);
  const order = [k, k - 1, ...Array.from({ length: AHEAD }, (_, i) => k + 1 + i)];
  return order.filter((j) => j * CHUNK_S <= window.to && (j + 1) * CHUNK_S > window.from);
}

/** Reads one chunk [from, to) (UTC seconds). */
export type FetchChunk = (from: number, to: number, signal: AbortSignal) => Promise<BookTapeReplay>;

type Entry =
  | { state: "loading"; abort: AbortController }
  | { state: "ready"; chunk: Chunk }
  | { state: "failed"; at: number };

/** The rolling cache of chunks around the playback time. */
export class ChunkCache {
  private readonly entries = new Map<number, Entry>();

  constructor(
    private readonly fetchChunk: FetchChunk,
    /** Called when a chunk arrives or fails. */
    private readonly onLoad: () => void,
    /** The page's clock (ms), for the retry. */
    private readonly now: () => number = () => Date.now(),
    readonly max: number = MAX_CHUNKS,
  ) {}

  get(k: number): Chunk | null {
    const entry = this.entries.get(k);
    return entry?.state === "ready" ? entry.chunk : null;
  }

  failed(k: number): boolean {
    return this.entries.get(k)?.state === "failed";
  }

  /** The chunk numbers held or loading (tests). */
  keys(): number[] {
    return [...this.entries.keys()].sort((a, b) => a - b);
  }

  /** Ask for the chunks around `t` (`wantedChunks`), then drop the farthest past `max`. */
  want(t: number, window: { from: number; to: number }): void {
    const wanted = wantedChunks(t, window);
    for (const k of wanted) this.load(k);
    const keep = new Set(wanted);
    const k = chunkOf(t);
    while (this.entries.size > this.max) {
      let far: number | null = null;
      for (const j of this.entries.keys()) {
        if (!keep.has(j) && (far === null || Math.abs(j - k) > Math.abs(far - k))) far = j;
      }
      if (far === null) break;
      this.drop(far);
    }
  }

  /** Leaving the review: every request is cancelled and the chunks dropped. */
  stop(): void {
    for (const k of [...this.entries.keys()]) this.drop(k);
  }

  private drop(k: number): void {
    const entry = this.entries.get(k);
    if (entry?.state === "loading") entry.abort.abort();
    this.entries.delete(k);
  }

  private load(k: number): void {
    const entry = this.entries.get(k);
    if (entry?.state === "ready" || entry?.state === "loading") return;
    if (entry?.state === "failed" && this.now() - entry.at < RETRY_MS) return;
    const abort = new AbortController();
    this.entries.set(k, { state: "loading", abort });
    const current = () => {
      const now = this.entries.get(k);
      return now?.state === "loading" && now.abort === abort;
    };
    this.fetchChunk(k * CHUNK_S, (k + 1) * CHUNK_S, abort.signal)
      .then((reply) => {
        if (!current()) return;
        this.entries.set(k, { state: "ready", chunk: parseChunk(reply) });
        this.onLoad();
      })
      .catch((error: unknown) => {
        if (!current()) return;
        console.warn(error);
        this.entries.set(k, { state: "failed", at: this.now() });
        this.onLoad();
      });
  }
}
