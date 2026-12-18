import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import { DayDelta, meter, sizeBucket } from "./aggression";
import { aggregate, joinFill } from "./prints";

const T = Date.parse("2026-12-18T14:00:00.000Z");
const iso = (ms: number) => new Date(ms).toISOString();

let n = 0;
function fill(btc: number, at: number, over: Partial<TapeTrade> = {}): TapeTrade {
  n += 1;
  return {
    id: `F${n}`,
    seq: n,
    time: iso(at),
    price: 100_000,
    amount: btc * 100_000,
    amount_btc: btc,
    side: "buy",
    large: false,
    block: false,
    ...over,
  };
}

describe("the aggression meter (#113)", () => {
  it("Scenario: the meter decays", () => {
    // Given 10 BTC of buys and then 15 s with no trades, half-life 15 s
    const prints = aggregate([fill(4, T), fill(6, T, { seq: 0 })]);
    // Then the meter shows 5 BTC of buys
    const m = meter(prints, 0.1, 15, T + 15_000);
    expect(m.buy).toBeCloseTo(5, 9);
    expect(m.sell).toBe(0);
    expect(m.net).toBeCloseTo(5, 9);
  });

  it("decays with the half-life the owner picks, and counts only the lower filter's prints", () => {
    const prints = aggregate([fill(8, T), fill(2, T + 1, { side: "sell" }), fill(0.05, T + 2), fill(9, T + 3, { block: true })]);
    expect(meter(prints, 0.1, 5, T + 1).buy).toBeCloseTo(8 * 2 ** (-1 / 5000), 9);
    const at60 = meter(prints, 0.1, 60, T + 60_000);
    expect(at60.buy).toBeCloseTo(4, 3);
    expect(at60.sell).toBeCloseTo(1, 3);
    // the net's speed, BTC per second: net × ln 2 / half-life
    expect(at60.speed).toBeCloseTo((at60.net * Math.LN2) / 60, 9);
    expect(meter(prints, 0.1, 5, T + 10 * 5000 + 10).buy).toBe(0); // past 10 half-lives
  });

  it("sums aggregated orders: 7 fills of 0.2 BTC pass a 1 BTC filter", () => {
    const prints = aggregate(Array.from({ length: 7 }, () => fill(0.2, T, { side: "sell" })));
    expect(meter(prints, 1, 15, T).sell).toBeCloseTo(1.4, 9);
  });
});

describe("the cumulative net delta since 00:00 UTC (#113)", () => {
  it("adds the server's day to the orders that follow, by aggregated size", () => {
    const day = new DayDelta();
    expect(day.cumulative(1)).toBeNull();
    day.load({ day: "2026-12-18", since: "2026-12-18T00:00:00.000Z", net: [[5, 0.05], [150, -1.5], [300, 3]] });
    expect(day.cumulative(1)).toBeCloseTo(1.5, 9);
    expect(day.cumulative(0.05)).toBeCloseTo(1.55, 9);
    // a sweep grows from 0.6 to 1.2 BTC: it moves from the 0.6 bucket to the 1.2 one
    const first = joinFill(undefined, fill(0.6, T));
    day.move(undefined, first);
    expect(day.cumulative(1)).toBeCloseTo(1.5, 9);
    const grown = joinFill(first, fill(0.6, T));
    day.move(first, grown);
    expect(day.cumulative(1)).toBeCloseTo(2.7, 9);
    expect(day.cumulative(0.5)).toBeCloseTo(2.7, 9);
    // blocks are not counted
    day.move(undefined, joinFill(undefined, fill(50, T, { block: true })));
    expect(day.cumulative(1)).toBeCloseTo(2.7, 9);
  });

  it("starts again at 00:00 UTC", () => {
    const day = new DayDelta();
    day.load({ day: "2026-12-18", since: "2026-12-18T09:12:00.000Z", net: [[300, 3]] });
    day.move(undefined, joinFill(undefined, fill(2, Date.parse("2026-12-19T00:00:00.500Z"), { side: "sell" })));
    expect(day.day).toBe("2026-12-19");
    expect(day.since).toBe("2026-12-19T00:00:00.000Z");
    expect(day.cumulative(1)).toBe(-2);
  });

  it("buckets sizes by the hundredth, rounded down, as the server", () => {
    expect([0.995, 1, 1.004, 0.3, 0.1 + 0.2].map(sizeBucket)).toEqual([99, 100, 100, 30, 30]);
  });
});
