import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import {
  bigChoice,
  flowRows,
  pulse,
  pulseColor,
  pulseLabel,
  pulseLevel,
  rowLabel,
  shortTime,
  SIZE_TIERS,
  sizeTier,
  TAPE_BG,
  TAPE_TEXT,
} from "./cockpitTape";
import { aggregate } from "./prints";
import { contrast } from "./tapeFilters";

const NOW = Date.parse("2026-12-18T14:00:00.000Z");

let nextId = 0;
function fill(btc: number, over: Partial<TapeTrade> = {}): TapeTrade {
  nextId += 1;
  const price = over.price ?? 48_700;
  return {
    id: `T${nextId}`,
    seq: nextId,
    time: "2026-12-18T13:59:30.250Z",
    price,
    amount: btc * price,
    amount_btc: btc,
    side: "buy",
    large: btc >= 20,
    block: false,
    ...over,
  };
}

/** The server's "now" in the middle of a second; `at(ms)` that long before it. */
const T = NOW + 950;
const at = (msBeforeNow: number) => new Date(T - msBeforeNow).toISOString();

describe("the big players' tiers (#349)", () => {
  it("Scenario: a 54 BTC sell is blue and bold, on the sell background", () => {
    const [p] = aggregate([fill(54, { side: "sell" })]);
    expect(p?.side).toBe("sell");
    expect(TAPE_BG[p!.side]).toBe("#8c2626");
    expect(sizeTier(54)?.name).toBe("blue");
  });

  it("follows the owner's 10 / 20 / 50 / 100 BTC", () => {
    expect(sizeTier(9.99)).toBeNull();
    expect(sizeTier(10)?.color).toBe("#ffb366");
    expect(sizeTier(20)?.color).toBe("#d3b8ff");
    expect(sizeTier(50)?.name).toBe("blue");
    expect(sizeTier(100)?.color).toBe("#ffe14d");
    expect(sizeTier(250)?.color).toBe("#ffe14d");
  });

  it("keeps every tier colour and the white text at 4.5:1 or more on both backgrounds", () => {
    for (const bg of Object.values(TAPE_BG)) {
      expect(contrast(TAPE_TEXT, bg)).toBeGreaterThanOrEqual(4.5);
      for (const t of SIZE_TIERS) expect(contrast(t.color, bg)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("takes a saved 1, 5 or 10 BTC, and 1 BTC for any other saved value", () => {
    expect(bigChoice(5)).toBe(5);
    expect(bigChoice(10)).toBe(10);
    expect(bigChoice(2)).toBe(1);
    expect(bigChoice(0.5)).toBe(1);
  });
});

describe("the flow tape (#349)", () => {
  it("Scenario: noise is merged: 6 fills of one 0.6 BTC buy in the same millisecond are one 0.60 row", () => {
    const fills = Array.from({ length: 6 }, (_, i) => fill(0.1, { price: 48_700 + i * 0.5 }));
    const rows = flowRows(aggregate(fills), 60);
    expect(rows).toHaveLength(1);
    expect(rows[0]?.btc).toBeCloseTo(0.6);
    expect(rows[0]?.fills).toHaveLength(6);
  });

  it("drops orders under 0.1 BTC, leaves 1 BTC and more to the big players, and block trades out", () => {
    const prints = aggregate([
      fill(0.05, { time: at(1000) }),
      fill(0.1, { time: at(2000) }),
      fill(0.99, { time: at(3000) }),
      fill(1, { time: at(4000) }),
      fill(0.5, { time: at(5000), block: true }),
    ]);
    expect(flowRows(prints, 60).map((p) => p.btc)).toEqual([0.1, 0.99]);
  });

  it("writes the time as mm:ss.s, and the side in words for a screen reader", () => {
    expect(shortTime("2026-12-18T02:31:07.480Z")).toBe("31:07.4");
    const [p] = aggregate([fill(0.3, { side: "sell", time: "2026-12-18T02:31:07.480Z" })]);
    expect(rowLabel(p!)).toBe("Sell 0.30 BTC at 48,700.0, 23:31:07.480 BRT");
  });
});

describe("the pulse (#349)", () => {
  it("Scenario: the pulse: net sellers in each of the last 20 seconds make the last 20 cells red", () => {
    const trades = Array.from({ length: 20 }, (_, i) => fill(0.4, { side: "sell", time: at(i * 1000 + 100) }));
    // and an older buy, 40 s ago
    trades.push(fill(2, { time: at(40_000) }));
    const p = pulse(aggregate(trades), T);
    expect(p.cells).toHaveLength(60);
    const last20 = p.cells.slice(-20);
    expect(last20.every((c) => c.net < 0)).toBe(true);
    expect(last20.every((c) => pulseColor(c.net)?.startsWith("rgba(140, 38, 38,"))).toBe(true);
    expect(p.cells.filter((c) => c.net > 0)).toHaveLength(1);
    expect(p.net).toBeCloseTo(2 - 8);
    expect(pulseLabel(p)).toBe("Last 60 s, one cell a second: 20 s net sellers, 1 s net buyers; net −6.00 BTC");
  });

  it("counts orders from 0.1 BTC, big ones included, and nothing older than 60 s or a block", () => {
    const p = pulse(
      aggregate([
        fill(0.05, { time: at(500) }),
        fill(30, { time: at(500), side: "sell" }),
        fill(5, { time: at(61_000) }),
        fill(3, { time: at(1500), block: true }),
      ]),
      T,
    );
    expect(p.net).toBe(-30);
    expect(p.cells.at(-1)?.sell).toBe(30);
    expect(p.cells.at(-2)?.net).toBe(0);
  });

  it("is more opaque for a stronger second, and empty for no net", () => {
    expect(pulseLevel(0)).toBe(0);
    expect(pulseColor(0)).toBeNull();
    expect(pulseLevel(0.2)).toBe(1);
    expect(pulseLevel(-0.5)).toBe(2);
    expect(pulseLevel(2)).toBe(3);
    expect(pulseLevel(-12)).toBe(4);
    expect(pulseColor(12)).toBe("rgba(11, 90, 77, 1)");
    expect(pulseColor(-0.2)).toBe("rgba(140, 38, 38, 0.35)");
  });
});
