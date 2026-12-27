import { describe, expect, it } from "vitest";
import type { BookTapeReplay, ReplayBook, TapeTrade } from "../schema";
import {
  AHEAD,
  bookAt,
  ChunkCache,
  chunkOf,
  CHUNK_S,
  MAX_CHUNKS,
  parseChunk,
  recordedAt,
  RETRY_MS,
  tradesIn,
  wantedChunks,
  type FetchChunk,
} from "./replay";
import { ReplayFlow } from "./replayFlow";

// 27/12 09:22:00 UTC (06:22 BRT), on the minute grid
const T0 = Date.parse("2026-12-27T09:22:00Z") / 1000;
const iso = (t: number) => new Date(t * 1000).toISOString();

function book(t: number, bid = 87_000): ReplayBook {
  return { time: iso(t), bids: [[bid, 1.5], [bid - 0.5, 2]], asks: [[bid + 0.5, 3]] };
}

let seq = 0;
function trade(t: number, side: "buy" | "sell" = "buy"): TapeTrade {
  seq += 1;
  return { id: `t${seq}`, seq, time: iso(t), price: 87_000.5, amount: 87_000.5, amount_btc: 1, side, large: false, block: false };
}

/** A recorded minute [start, start + 60): a book every second but `skip`, a trade every 2 s. */
function minute(start: number, skip: number[] = []): BookTapeReplay {
  const books = Array.from({ length: CHUNK_S }, (_, i) => start + i)
    .filter((t) => !skip.includes(t))
    .map((t) => book(t, 87_000 + (t - T0)));
  const trades = Array.from({ length: CHUNK_S / 2 }, (_, i) => trade(start + 2 * i + 0.25));
  return { asset: "BTC", start: iso(start), end: iso(start + CHUNK_S), tick_size: 0.5, recorded: [{ start: iso(start), end: iso(start + CHUNK_S) }], books, trades };
}

function unrecorded(start: number): BookTapeReplay {
  return { asset: "BTC", start: iso(start), end: iso(start + CHUNK_S), tick_size: 0.5, recorded: [], books: [], trades: [] };
}

/** A fake API: each call waits until the test resolves it. */
class FakeApi {
  calls: { from: number; to: number; signal: AbortSignal; resolve: (r: BookTapeReplay) => void; reject: (e: Error) => void }[] = [];
  fetch: FetchChunk = (from, to, signal) =>
    new Promise((resolve, reject) => {
      this.calls.push({ from, to, signal, resolve, reject });
    });
  /** Answer every pending call for these chunks with `reply(start)`. */
  async answer(reply: (start: number) => BookTapeReplay = minute): Promise<void> {
    const pending = this.calls;
    this.calls = [];
    for (const call of pending) call.resolve(reply(call.from));
    await flush();
  }
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("what shows at t", () => {
  const chunk = parseChunk(minute(T0, [T0 + 5]));

  it("the DOM is the book of the second that ended at or before t", () => {
    expect(bookAt(chunk, T0 + 3)?.time).toBe(iso(T0 + 3));
    expect(bookAt(chunk, T0 + 3.99)?.time).toBe(iso(T0 + 3));
    expect(bookAt(chunk, T0 + 4.5)?.time).toBe(iso(T0 + 4));
  });

  it("a missing second is missing, not the book before it", () => {
    expect(bookAt(chunk, T0 + 5)).toBeNull();
    expect(bookAt(chunk, T0 + 5.9)).toBeNull();
    expect(bookAt(chunk, T0 + 6)?.time).toBe(iso(T0 + 6));
  });

  it("the tape's trades in (after, upTo]", () => {
    const times = tradesIn(chunk, T0 + 2.25, T0 + 8.25).map((t) => Date.parse(t.time) / 1000);
    expect(times).toEqual([T0 + 4.25, T0 + 6.25, T0 + 8.25]);
  });

  it("where the recorder ran", () => {
    expect(recordedAt(chunk, T0 + 30)).toBe(true);
    expect(recordedAt(parseChunk(unrecorded(T0)), T0 + 30)).toBe(false);
  });

  it("asks for t's chunk first, then the one before, then ahead, inside the window", () => {
    const k = chunkOf(T0 + 10);
    expect(wantedChunks(T0 + 10, { from: T0 - 3600, to: T0 + 3600 })).toEqual([k, k - 1, ...Array.from({ length: AHEAD }, (_, i) => k + 1 + i)]);
    expect(wantedChunks(T0 + 10, { from: T0, to: T0 + 90 })).toEqual([k, k + 1]);
  });
});

describe("the chunk cache", () => {
  const window = { from: T0 - 3600, to: T0 + 3600 };

  it("prefetches ahead and stays bounded, dropping the farthest", async () => {
    const api = new FakeApi();
    const cache = new ChunkCache(api.fetch, () => {});
    cache.want(T0, window);
    expect(api.calls.map((c) => c.from)).toEqual([T0, T0 - 60, T0 + 60, T0 + 120, T0 + 180]);
    await api.answer();
    expect(cache.get(chunkOf(T0))?.books).toHaveLength(60);
    for (let m = 1; m <= 20; m++) {
      cache.want(T0 + 60 * m, window);
      await api.answer();
    }
    const k = chunkOf(T0 + 60 * 20);
    expect(cache.keys().length).toBeLessThanOrEqual(MAX_CHUNKS);
    expect(cache.keys()).toContain(k + AHEAD);
    expect(cache.keys()).not.toContain(chunkOf(T0));
  });

  it("asks a failed chunk again only after a while, and ignores a dropped request's answer", async () => {
    const api = new FakeApi();
    let now = 0;
    const cache = new ChunkCache(api.fetch, () => {}, () => now, 1);
    cache.want(T0, { from: T0, to: T0 + 30 });
    api.calls[0]?.reject(new Error("503"));
    api.calls = [];
    await flush();
    expect(cache.failed(chunkOf(T0))).toBe(true);
    cache.want(T0, { from: T0, to: T0 + 30 });
    expect(api.calls).toHaveLength(0);
    now = RETRY_MS;
    cache.want(T0, { from: T0, to: T0 + 30 });
    expect(api.calls).toHaveLength(1);
    // a seek far away: the old request is cancelled and its late answer is not kept
    const old = api.calls[0];
    api.calls = [];
    cache.want(T0 + 3600, { from: T0 + 3600, to: T0 + 3630 });
    expect(old?.signal.aborted).toBe(true);
    old?.resolve(minute(T0));
    await flush();
    expect(cache.get(chunkOf(T0))).toBeNull();
  });
});

describe("the replayed panels", () => {
  const window = { from: T0 - 600, to: T0 + 600 };

  async function ready(t: number) {
    const api = new FakeApi();
    const replay = new ReplayFlow(api.fetch, window, "BTC");
    replay.show(t);
    await api.answer();
    return { api, replay };
  }

  it("draws the book and the trades as of a paused time, and nothing moves until t does", async () => {
    const { replay } = await ready(T0 + 33.5);
    const store = replay.view.store;
    expect(replay.view.status).toBe("ready");
    expect(store.bestBid()).toBe(87_000 + 33);
    // the trades of the last minute up to t, newest first
    expect(store.prints[0]?.time).toBe(iso(T0 + 32.25));
    expect(store.prints.every((p) => Date.parse(p.time) / 1000 <= T0 + 33.5)).toBe(true);
    expect(store.prints.length).toBe(13 + 17); // the last minute: 09:21:07–09:21:59 (13), 09:22:00–09:22:33 (17)
    const revision = store.revision;
    replay.show(T0 + 33.5); // the player emits again without moving (a speed change)
    expect(store.revision).toBe(revision);
  });

  it("forward: only the new trades, in one change, and the book when its second changes", async () => {
    const { replay } = await ready(T0 + 10.3);
    const store = replay.view.store;
    const before = store.prints.length;
    const revision = store.revision;
    replay.show(T0 + 10.8); // the same second, no trade in between
    expect(store.revision).toBe(revision);
    replay.show(T0 + 14.3); // 2 trades and a new book: two messages, one frame
    expect(store.prints.length).toBe(before + 2);
    expect(store.revision).toBe(revision + 2);
    expect(store.bestBid()).toBe(87_000 + 14);
    expect(replay.view.store).toBe(store);
  });

  it("a seek back starts again from the trades before the new t", async () => {
    const { replay } = await ready(T0 + 50);
    const first = replay.view.store;
    replay.show(T0 + 20);
    expect(replay.view.store).not.toBe(first);
    expect(replay.view.store.prints.every((p) => Date.parse(p.time) / 1000 <= T0 + 20)).toBe(true);
    expect(replay.view.store.bestBid()).toBe(87_000 + 20);
  });

  it("a missing second shows an empty book, never the one before", async () => {
    const api = new FakeApi();
    const replay = new ReplayFlow(api.fetch, window, "BTC");
    replay.show(T0 + 4.5);
    await api.answer((start) => minute(start, [T0 + 5]));
    expect(replay.bookMissing).toBe(false);
    replay.show(T0 + 5.5);
    expect(replay.bookMissing).toBe(true);
    expect(replay.view.store.bestBid()).toBeNull();
    replay.show(T0 + 6.1);
    expect(replay.view.store.bestBid()).toBe(87_000 + 6);
  });

  it("says there is no recorded book before the recorder ran", async () => {
    const api = new FakeApi();
    const replay = new ReplayFlow(api.fetch, window, "BTC");
    replay.show(T0 + 10);
    expect(replay.view.status).toBe("loading");
    await api.answer(unrecorded);
    expect(replay.view.status).toBe("unrecorded");
    expect(replay.view.store.prints).toHaveLength(0);
    expect(replay.view.store.hasBook).toBe(false);
  });

  it("a seek to a chunk not loaded yet waits for it, then draws", async () => {
    const { api, replay } = await ready(T0 + 10);
    replay.show(T0 + 400);
    expect(replay.view.status).toBe("loading");
    await api.answer();
    expect(replay.view.status).toBe("ready");
    expect(replay.view.store.bestBid()).toBe(87_000 + 400); // the book of 09:28:40
  });
});
