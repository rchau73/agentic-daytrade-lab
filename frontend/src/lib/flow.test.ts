import { describe, expect, it } from "vitest";
import type { BookData, FlowMessage, TapeTrade } from "../schema";
import { FLAG_KEEP_MS, FLAG_MS, FlowStore, parseFlowMessage } from "./flow";
import { LANE_FLAG_MS } from "./shadowMarks";

const T = Date.parse("2026-12-18T14:00:00.000Z");
const iso = (ms: number) => new Date(ms).toISOString();

function trade(id: string, btc: number, at = T, over: Partial<TapeTrade> = {}): TapeTrade {
  const price = over.price ?? 100_000;
  return {
    id,
    seq: 0,
    time: iso(at),
    price,
    amount: btc * price,
    amount_btc: btc,
    side: "buy",
    large: false,
    block: false,
    ...over,
  };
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
  it("keeps the prints, newest first, once each", () => {
    const store = new FlowStore();
    store.apply(tradeMessage([trade("a", 2, T), trade("b", 0.4, T + 1), trade("c", 7.5, T + 2)]));
    store.apply(tradeMessage([trade("c", 7.5, T + 2), trade("d", 1, T + 3)])); // a reconnect repeats c
    expect(store.prints.map((t) => t.id)).toEqual(["d", "c", "b", "a"]);
    expect(store.lastFill?.id).toBe("d");
  });

  it("joins a sweep's late fill, sent in the next message, to its print", () => {
    const store = new FlowStore();
    store.apply(tradeMessage([trade("a", 0.1, T, { seq: 1 }), trade("b", 0.2, T, { seq: 2, price: 100_001 })]));
    store.apply(tradeMessage([trade("c", 0.3, T, { seq: 3, price: 100_002 }), trade("d", 1, T + 5, { seq: 4 })]));
    expect(store.prints.map((p) => [p.id, p.fills.length, p.first, p.last])).toEqual([
      ["d", 1, 100_000, 100_000],
      ["a", 3, 100_000, 100_002],
    ]);
    expect(store.prints[1]?.btc).toBeCloseTo(0.6, 9);
  });

  it("counts the day's delta from the server's, then the prints that follow", () => {
    const store = new FlowStore();
    store.apply(tradeMessage([trade("a", 2, T)])); // the welcome's trades: in the server's count
    store.apply({ v: 1, type: "day_delta", asset: "BTC", ts: iso(T), data: { day: "2026-12-18", since: "2026-12-18T00:00:00.000Z", net: [[200, 2], [10, -0.1]] } });
    expect(store.day.cumulative(1)).toBe(2);
    store.apply(tradeMessage([trade("b", 0.5, T + 10, { side: "sell" }), trade("c", 0.6, T + 10, { side: "sell", seq: 1 })]));
    // one sell order of 1.1 BTC
    expect(store.day.cumulative(1)).toBeCloseTo(0.9, 9);
    expect(store.day.cumulative(0.05)).toBeCloseTo(0.8, 9);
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

  it("keeps a flag 5 seconds for the Shadow lane (#182), 1 second in the price cell", () => {
    expect(FLAG_KEEP_MS).toBe(LANE_FLAG_MS);
    const store = new FlowStore();
    store.apply(bookMessage({ snapshot: true, bids: [[99_999.5, 3]], asks: [[100_000, 50], [100_000.5, 1]] }));
    store.apply(bookMessage({ asks: [[100_000, 0]], pulled: [[100_000, 50]] }, T + 100));
    store.apply(bookMessage({}, T + 100 + 4_999));
    expect(store.activeFlags()).toEqual([]);
    expect(store.activeFlags(FLAG_KEEP_MS)).toHaveLength(1);
    store.apply(bookMessage({}, T + 100 + 5_000));
    expect(store.activeFlags(FLAG_KEEP_MS)).toEqual([]);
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

  it("redraws once a frame at 50 trades a second, with every trade counted", () => {
    const frames: (() => void)[] = [];
    const store = new FlowStore((run) => frames.push(run));
    let calls = 0;
    store.subscribe(() => (calls += 1));
    // one second of the raw feed: 20 messages of 2 or 3 trades each
    for (let i = 0; i < 50; i += 1) store.apply(tradeMessage([trade(`r${i}`, 0.1, T + i * 20)], T + i * 20));
    expect(frames).toHaveLength(1);
    frames.shift()?.();
    expect(calls).toBe(1);
    expect(store.prints).toHaveLength(50);
    expect(store.ladder.traded.get(100_000)?.buy).toBeCloseTo(5, 9);
  });

  it("keeps every fill, however small: they add up to an order's size (#113)", () => {
    const store = new FlowStore();
    store.apply(tradeMessage([trade("a", 0.005), trade("b", 0.01, T + 1), trade("c", 0.3, T + 2)]));
    expect(store.prints.map((t) => t.id)).toEqual(["c", "b", "a"]);
  });

  it("reads the day delta message, and refuses a bad one", () => {
    const day = { v: 1, type: "day_delta", asset: "BTC", ts: iso(T), data: { day: "2026-12-18", since: iso(T), net: [[100, 1.5]] } };
    expect(parseFlowMessage(JSON.stringify(day)).ok).toBe(true);
    const bad = { ...day, data: { ...day.data, net: [[1]] } };
    expect(parseFlowMessage(JSON.stringify(bad))).toMatchObject({ ok: false, reason: "malformed" });
  });
});
