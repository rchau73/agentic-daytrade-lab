import { describe, expect, it } from "vitest";
import type { BookData, FlowMessage, TapeTrade } from "../schema";
import { FLAG_MS, FlowStore, parseFlowMessage } from "./flow";

const T = Date.parse("2026-12-18T14:00:00.000Z");
const iso = (ms: number) => new Date(ms).toISOString();

function trade(id: string, btc: number, at = T): TapeTrade {
  return { id, time: iso(at), price: 100_000, amount: btc * 100_000, amount_btc: btc, side: "buy", large: false, block: false };
}

function tradeMessage(trades: TapeTrade[], at = T): FlowMessage {
  return { v: 1, type: "trade", asset: "BTC", ts: iso(at), data: { trades } };
}

function bookMessage(data: Partial<BookData>, at = T): FlowMessage {
  return {
    v: 1,
    type: "book",
    asset: "BTC",
    ts: iso(at),
    data: { snapshot: false, tick_size: 0.5, bids: [], asks: [], added: [], pulled: [], ...data },
  };
}

describe("the flow store", () => {
  it("keeps the trades a tape can show, newest first, once each", () => {
    const store = new FlowStore();
    store.apply(tradeMessage([trade("a", 2, T), trade("b", 0.4, T + 1), trade("c", 7.5, T + 2)]));
    store.apply(tradeMessage([trade("c", 7.5, T + 2), trade("d", 1, T + 3)])); // a reconnect repeats c
    expect(store.trades.map((t) => t.id)).toEqual(["d", "c", "b", "a"]);
  });

  it("applies a snapshot, then the changed levels; 0 removes a level", () => {
    const store = new FlowStore();
    store.apply(bookMessage({ snapshot: true, bids: [[99_999.5, 3], [99_999, 1]], asks: [[100_000, 50]] }));
    store.apply(bookMessage({ bids: [[99_999, 0], [99_998, 4]] }));
    expect(store.levels("bid")).toEqual([[99_999.5, 3], [99_998, 4]]);
    expect(store.mid()).toBe(99_999.75);
  });

  it("flags a pulled level for 1 second by the server's clock", () => {
    const store = new FlowStore();
    store.apply(bookMessage({ snapshot: true, bids: [[99_999.5, 3]], asks: [[100_000, 50], [100_000.5, 1]] }));
    store.apply(bookMessage({ asks: [[100_000, 0]], pulled: [[100_000, 50]] }, T + 100));
    expect(store.activeFlags()).toEqual([{ side: "ask", price: 100_000, kind: "pulled", at: T + 100 }]);
    store.apply(bookMessage({}, T + 100 + FLAG_MS - 1));
    expect(store.activeFlags()).toHaveLength(1);
    store.apply(bookMessage({}, T + 100 + FLAG_MS));
    expect(store.activeFlags()).toEqual([]);
  });

  it("reads only the flow messages of its schema version", () => {
    const ok = parseFlowMessage(JSON.stringify(tradeMessage([trade("a", 2)])));
    expect(ok.ok).toBe(true);
    const old = parseFlowMessage(JSON.stringify({ ...bookMessage({}), v: 2 }));
    expect(old).toMatchObject({ ok: false, reason: "version" });
    const bad = parseFlowMessage(JSON.stringify(bookMessage({ bids: [[1]] as unknown as [number, number][] })));
    expect(bad).toMatchObject({ ok: false, reason: "malformed" });
  });
});

describe("the flow store's redraws (#102)", () => {
  it("tells the page at most once per animation frame, however many messages came", () => {
    const frames: (() => void)[] = [];
    const store = new FlowStore((run) => frames.push(run));
    let calls = 0;
    store.subscribe(() => (calls += 1));
    store.apply(bookMessage({ snapshot: true, bids: [[99_999.5, 3]], asks: [[100_000, 5]] }));
    for (let i = 1; i <= 10; i += 1) store.apply(bookMessage({ bids: [[99_999.5, 3 + i]] }));
    expect(frames).toHaveLength(1);
    expect(calls).toBe(0);
    frames.shift()!();
    expect(calls).toBe(1);
    expect(store.levels("bid")).toEqual([[99_999.5, 13]]); // every change applied
    store.apply(bookMessage({ bids: [[99_999.5, 1]] }));
    expect(frames).toHaveLength(1);
  });

  it("keeps trades down to the smallest threshold, 0.01 BTC", () => {
    const store = new FlowStore();
    store.apply(tradeMessage([trade("a", 0.005), trade("b", 0.01, T + 1), trade("c", 0.3, T + 2)]));
    expect(store.trades.map((t) => t.id)).toEqual(["c", "b"]);
  });
});
