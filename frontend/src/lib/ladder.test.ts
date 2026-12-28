import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import { Ladder, needsRecenter } from "./ladder";

let n = 0;
function fill(price: number, btc = 1, side: "buy" | "sell" = "buy"): TapeTrade {
  n += 1;
  return {
    id: `L${n}`,
    seq: n,
    time: "2026-12-18T14:00:00.000Z",
    price,
    amount: btc * price,
    amount_btc: btc,
    side,
    large: false,
    block: false,
  };
}

/** A ladder of 40 rows of 1 USD, centred on 98,620: 98,640 at the top, 98,601 at the bottom. */
function ladder(): Ladder {
  const l = new Ladder(40);
  l.configure(1, 0.5);
  l.recenter(98_620);
  return l;
}

describe("the DOM ladder (#113)", () => {
  it("Scenario: the ladder recenters near the edge", () => {
    // Given a ladder of 40 rows and the price 6 rows from the top
    const l = ladder();
    expect(l.prices()[0]).toBe(98_640);
    expect(l.indexOf(98_634)).toBe(6);
    l.addFills([fill(98_634)]);
    // Then the ladder recenters on the price
    expect(l.prices()[20]).toBe(98_634);
    expect(l.indexOf(98_634)).toBe(20);
    // And it does not recenter while the price stays in the middle 60 % (rows 8 to 31)
    for (const price of [98_646, 98_623, 98_640, 98_630]) {
      l.addFills([fill(price)]);
      expect(l.prices()[0]).toBe(98_654);
    }
  });

  it("recenters only near the edges: the outer 20 % of rows each side", () => {
    const rows = 40;
    const recentering = Array.from({ length: rows }, (_, i) => i).filter((i) => needsRecenter(i, rows));
    expect(recentering).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 32, 33, 34, 35, 36, 37, 38, 39]);
    expect(needsRecenter(-3, rows)).toBe(true);
    expect(needsRecenter(45, rows)).toBe(true);
  });

  it("does not recenter with auto-center off, until the Center button", () => {
    const l = ladder();
    l.auto = false;
    l.addFills([fill(98_639)]);
    expect(l.prices()[0]).toBe(98_640);
    l.addFills([fill(98_700)]); // off the ladder: it stays
    expect(l.prices()[0]).toBe(98_640);
    // the ⟳ Center button
    l.recenter(98_700);
    expect(l.prices()[20]).toBe(98_700);
  });

  it("counts the volume traded at each level since the last recenter, and the last price", () => {
    const l = ladder();
    l.addFills([fill(98_621, 0.4, "buy"), fill(98_621, 0.1, "buy"), fill(98_619.5, 2, "sell"), fill(98_620, 9, "sell")]);
    expect(l.traded.get(98_621)).toEqual({ buy: 0.5, sell: 0 });
    expect(l.traded.get(98_619)).toEqual({ buy: 0, sell: 2 }); // sells round down, as bids
    expect(l.traded.get(98_620)).toEqual({ buy: 0, sell: 9 });
    expect(l.last).toEqual({ price: 98_620, side: "sell" });
    l.recenter(98_620);
    expect(l.traded.size).toBe(0);
  });

  it("groups the rows by the grouping, and a new grouping recenters", () => {
    const l = ladder();
    l.configure(10, 0.5);
    expect(l.centred()).toBe(false);
    l.recenter(98_623);
    expect(l.prices().slice(18, 22)).toEqual([98_640, 98_630, 98_620, 98_610]);
    l.configure(0.1, 0.5); // below the tick: one row a tick
    l.recenter(98_620);
    expect(l.prices().slice(19, 22)).toEqual([98_620.5, 98_620, 98_619.5]);
  });
});

describe("#399: scrolling the ladder", () => {
  it("moves the window by rows and holds the edge recentering while scrolled", () => {
    const l = ladder();
    l.scroll(30); // 30 rows up: 98,670 at the top
    expect(l.prices()[0]).toBe(98_670);
    expect(l.scrolled).toBe(true);
    expect(l.offsetOf(98_620)).toBe(-30); // the price is 30 rows below the middle
    // a trade at the price (off the ladder now) does not pull it back while scrolled
    l.addFills([fill(98_620)]);
    expect(l.prices()[0]).toBe(98_670);
    l.scroll(-5);
    expect(l.prices()[0]).toBe(98_665);
  });

  it("comes back on the price keeping the traded counts; ⟳ Center starts them again", () => {
    const l = ladder();
    l.addFills([fill(98_621, 2, "buy")]);
    l.scroll(-12);
    l.back(98_621);
    expect(l.scrolled).toBe(false);
    expect(l.prices()[20]).toBe(98_621);
    expect(l.traded.get(98_621)).toEqual({ buy: 2, sell: 0 });
    l.scroll(3);
    l.recenter(98_621);
    expect(l.scrolled).toBe(false);
    expect(l.traded.size).toBe(0);
  });

  it("does nothing before the ladder has a centre, or for no rows", () => {
    const l = new Ladder(40);
    l.scroll(5);
    expect(l.prices()).toEqual([]);
    expect(l.scrolled).toBe(false);
    const m = ladder();
    m.scroll(0);
    expect(m.scrolled).toBe(false);
  });
});
