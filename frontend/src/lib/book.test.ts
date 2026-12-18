import { describe, expect, it } from "vitest";
import { belowTick, bucketOf, groupBook, priceDecimals, type Level } from "./book";

const TICK = 0.5;

describe("grouping the book", () => {
  it("Scenario: grouping the book", () => {
    // Given bids of 3 BTC at 98,619.5 and 2 BTC at 98,611.0
    const bids: Level[] = [
      [98_619.5, 3],
      [98_611.0, 2],
    ];
    // When the owner groups by 10
    const rows = groupBook(bids, 10, "bid", TICK);
    // Then one bid row shows 98,610 with 5 BTC
    expect(rows).toEqual([{ price: 98_610, btc: 5 }]);
  });

  it("rounds asks up and bids down, so a bucket never crosses the mid", () => {
    const bid = 98_619.5;
    const ask = 98_620.0;
    for (const g of [1, 10, 100, 1000]) {
      expect(bucketOf(bid, g, "bid", TICK)).toBeLessThanOrEqual(bid);
      expect(bucketOf(ask, g, "ask", TICK)).toBeGreaterThanOrEqual(ask);
      expect(bucketOf(bid, g, "bid", TICK)).toBeLessThan(bucketOf(ask, g, "ask", TICK));
    }
    expect(groupBook([[98_620.5, 1], [98_629.0, 4], [98_630.5, 2]], 10, "ask", TICK)).toEqual([
      { price: 98_630, btc: 5 },
      { price: 98_640, btc: 2 },
    ]);
  });

  it("orders bids high to low and asks low to high", () => {
    const levels: Level[] = [[100, 1], [102, 1], [101, 1]];
    expect(groupBook(levels, 1, "bid", TICK).map((r) => r.price)).toEqual([102, 101, 100]);
    expect(groupBook(levels, 1, "ask", TICK).map((r) => r.price)).toEqual([100, 101, 102]);
  });

  it("works in cents, so prices never pick up float dust", () => {
    expect(bucketOf(98_619.5, 0.1, "bid", 0.05)).toBe(98_619.5);
    expect(bucketOf(0.3, 0.1, "ask", 0.05)).toBe(0.3);
    expect(bucketOf(98_619.55, 0.1, "ask", 0.05)).toBe(98_619.6);
  });

  it("below the tick size shows each tick as it is", () => {
    expect(belowTick(0.01, TICK)).toBe(true);
    expect(belowTick(0.1, TICK)).toBe(true);
    expect(belowTick(1, TICK)).toBe(false);
    const levels: Level[] = [[98_619.5, 1], [98_619.0, 2]];
    expect(groupBook(levels, 0.01, "bid", TICK)).toEqual([
      { price: 98_619.5, btc: 1 },
      { price: 98_619.0, btc: 2 },
    ]);
  });

  it("prints a bucket's price with the decimals it needs", () => {
    expect(priceDecimals(1, TICK)).toBe(0);
    expect(priceDecimals(0.01, TICK)).toBe(1);
    expect(priceDecimals(0.01, 0.05)).toBe(2);
    expect(priceDecimals(0.1, 0.05)).toBe(1);
  });
});
