// #390: the DOM's "+/− 5m" columns: the rolling 5-minute added − pulled, where each row's number
// goes (Right 1 below the price, Right 2 above), the ±10 rows, the sign and the store's feed.
import { describe, expect, it } from "vitest";
import type { BookData, FlowMessage } from "../schema";
import { FlowStore } from "./flow";
import { formatNet, MAX_AMOUNTS, NET_ROWS, netByRow, NetLiquidity, placeNet, rowsAbove, WINDOW_MS } from "./netLiquidity";

// 10:00:00 BRT is 13:00:00 UTC
const TEN_BRT = Date.parse("2026-12-18T13:00:00.000Z");
const iso = (ms: number) => new Date(ms).toISOString();

function bookMessage(data: Partial<BookData>, at: number): FlowMessage {
  return {
    v: 1,
    type: "book",
    asset: "BTC",
    ts: iso(at),
    data: { snapshot: false, tick_size: 0.5, bids: [], asks: [], added: [], pulled: [], ...data },
  };
}

/** 41 rows of 5 USD, 48,620 at the top down to 48,420; the current price's row in the middle. */
const ROWS = Array.from({ length: 41 }, (_, i) => 48_620 - 5 * i);

describe("the rolling 5-minute window", () => {
  it("Scenario: the window: an add at 10:00:00 BRT counts until 10:05:00 BRT and is gone after", () => {
    const net = new NetLiquidity();
    net.add("ask", 48_540, 10, TEN_BRT);
    net.expire(TEN_BRT + WINDOW_MS - 1);
    expect(net.bySide("ask").get(48_540)).toBe(10);
    net.expire(TEN_BRT + WINDOW_MS); // exactly 10:05:00.000 BRT: still in
    expect(net.bySide("ask").get(48_540)).toBe(10);
    net.expire(TEN_BRT + WINDOW_MS + 1); // a millisecond later: gone
    expect(net.bySide("ask").has(48_540)).toBe(false);
    expect(net.size).toBe(0);
  });

  it("sums added minus pulled per price, and each amount leaves on its own", () => {
    const net = new NetLiquidity();
    net.add("bid", 48_500, 30, TEN_BRT);
    net.add("bid", 48_500, -4, TEN_BRT + 60_000);
    expect(net.bySide("bid").get(48_500)).toBe(26);
    net.expire(TEN_BRT + WINDOW_MS + 1); // the 30 BTC add is 5 minutes old; the pull is not
    expect(net.bySide("bid").get(48_500)).toBe(-4);
  });

  it("keeps no more than the bound, oldest out first", () => {
    const net = new NetLiquidity();
    for (let i = 0; i < MAX_AMOUNTS + 5; i += 1) net.add("bid", 48_000 + i * 0.5, 1, TEN_BRT);
    expect(net.size).toBe(MAX_AMOUNTS);
    expect(net.bySide("bid").has(48_000)).toBe(false);
  });

  it("ignores a zero or a non-number", () => {
    const net = new NetLiquidity();
    net.add("bid", 48_500, 0, TEN_BRT);
    net.add("bid", 48_500, Number.NaN, TEN_BRT);
    expect(net.size).toBe(0);
  });

  it("is fed by the book messages' added and pulled levels, by the server's clock", () => {
    const store = new FlowStore();
    store.apply(bookMessage({ snapshot: true, bids: [[48_500, 40]], asks: [[48_540, 5]] }, TEN_BRT));
    store.apply(bookMessage({ asks: [[48_540, 15]], added: [[48_540, 10]] }, TEN_BRT));
    store.apply(bookMessage({ bids: [[48_500, 36]], pulled: [[48_500, 4]] }, TEN_BRT + 1000));
    expect(store.net.bySide("ask").get(48_540)).toBe(10);
    expect(store.net.bySide("bid").get(48_500)).toBe(-4);
    store.apply(bookMessage({}, TEN_BRT + WINDOW_MS + 1)); // the next message after 10:05:00
    expect(store.net.bySide("ask").has(48_540)).toBe(false);
    expect(store.net.bySide("bid").get(48_500)).toBe(-4);
  });
});

describe("where the numbers go", () => {
  const sums = (entries: [number, number][]) => new Map(entries);

  it("Scenario: an iceberg below the price: +26.0 in Right 1 on the 48,500 row, Right 2 empty", () => {
    // Given price 48,520 and, in the last 5 minutes, 30 BTC added and 4 BTC pulled at 48,500
    const net = new NetLiquidity();
    net.add("bid", 48_500, 30, TEN_BRT);
    net.add("bid", 48_500, -4, TEN_BRT + 1000);
    const placed = placeNet(netByRow(net, 5, 0.5), ROWS, 48_520, "sell", 5);
    expect(placed.get(48_500)).toEqual({ btc: 26, column: "r1" });
    expect(formatNet(26)).toBe("+26.0");
  });

  it("puts prices above the price in Right 2 and below it in Right 1", () => {
    const placed = placeNet(sums([[48_530, 5], [48_510, -8.1]]), ROWS, 48_520, "buy", 5);
    expect(placed.get(48_530)?.column).toBe("r2");
    expect(placed.get(48_510)?.column).toBe("r1");
  });

  it("puts the price's own row on the side the last trade hit", () => {
    expect(placeNet(sums([[48_520, 6]]), ROWS, 48_520, "buy", 5).get(48_520)?.column).toBe("r2");
    expect(placeNet(sums([[48_520, 6]]), ROWS, 48_520, "sell", 5).get(48_520)?.column).toBe("r1");
  });

  it("fills only the 10 rows above and the 10 below the price", () => {
    const at = ROWS.indexOf(48_520);
    const all = sums(ROWS.map((p) => [p, 1]));
    const placed = placeNet(all, ROWS, 48_520, "buy", 5);
    expect(placed.size).toBe(2 * NET_ROWS + 1);
    expect(placed.has(ROWS[at - NET_ROWS]!)).toBe(true);
    expect(placed.has(ROWS[at - NET_ROWS - 1]!)).toBe(false);
    expect(placed.has(ROWS[at + NET_ROWS]!)).toBe(true);
    expect(placed.has(ROWS[at + NET_ROWS + 1]!)).toBe(false);
  });

  it("#399: counts the 10 rows from the price, not from the screen, when the ladder is scrolled", () => {
    // the ladder scrolled 15 rows up: the price 48,520 is off its bottom (rows 48,695 to 48,545)
    const scrolled = Array.from({ length: 31 }, (_, i) => 48_695 - 5 * i);
    const all = sums(scrolled.map((p) => [p, 1]));
    const placed = placeNet(all, scrolled, 48_520, "buy", 5);
    // only the rows still within 10 of the price: 48,545 to 48,570 (5 to 10 rows above it)
    expect([...placed.keys()].sort()).toEqual([48_545, 48_550, 48_555, 48_560, 48_565, 48_570]);
    expect([...placed.values()].every((c) => c.column === "r2")).toBe(true);
    expect(rowsAbove(48_570, 48_520, 5)).toBe(10);
    expect(rowsAbove(48_500, 48_520, 5)).toBe(-4);
  });

  it("shows nothing without a current price, or with the price far off the ladder", () => {
    expect(placeNet(sums([[48_500, 3]]), ROWS, null, null, 5).size).toBe(0);
    expect(placeNet(sums([[48_500, 3]]), ROWS, 50_000, "buy", 5).size).toBe(0);
  });

  it("sums each side's prices into their rows: bids round down, asks up", () => {
    const net = new NetLiquidity();
    net.add("bid", 48_503.5, 2, TEN_BRT);
    net.add("ask", 48_501, 3, TEN_BRT);
    const rows = netByRow(net, 5, 0.5);
    expect(rows.get(48_500)).toBe(2);
    expect(rows.get(48_505)).toBe(3);
  });

  it("drops a row whose sum is back to nothing (no +0.0)", () => {
    const net = new NetLiquidity();
    net.add("bid", 48_500, 6, TEN_BRT);
    net.add("bid", 48_500, -6, TEN_BRT);
    expect(netByRow(net, 5, 0.5).size).toBe(0);
  });

  it("signs the number: + added (green), − pulled (red)", () => {
    expect(formatNet(12.4)).toBe("+12.4");
    expect(formatNet(-8.1)).toBe("−8.1");
  });
});
