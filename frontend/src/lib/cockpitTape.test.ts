import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import {
  bandLabel,
  bigChoice,
  BIG_CHOICES,
  DEFAULT_BAND,
  FLOW_BAND_KEY,
  FLOW_MAX_CHOICES,
  FLOW_MIN_CHOICES,
  flowRows,
  inBand,
  loadFlowBand,
  saveFlowBand,
  validBand,
  withBound,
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

  it("offers 0.5, 1, 2, 5, 10 and 20 BTC (owner, 2026-12-28; 0.5 added 2027-01-01)", () => {
    expect(BIG_CHOICES).toEqual([0.5, 1, 2, 5, 10, 20]);
  });

  it("takes a saved 0.5, 1, 2, 5, 10 or 20 BTC, and 1 BTC for any other saved value", () => {
    expect(bigChoice(2)).toBe(2);
    expect(bigChoice(5)).toBe(5);
    expect(bigChoice(20)).toBe(20);
    expect(bigChoice(3)).toBe(1);
    expect(bigChoice(0.5)).toBe(0.5);
    expect(bigChoice(0.2)).toBe(1);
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

  it("Scenario: in US hours the owner widens the band to 0.5 to under 5 BTC", () => {
    const prints = aggregate([
      fill(0.2, { time: at(1000) }),
      fill(0.5, { time: at(2000) }),
      fill(4.99, { time: at(3000) }),
      fill(5, { time: at(4000) }),
      fill(2, { time: at(5000), block: true }),
    ]);
    const band = { min: 0.5, max: 5 };
    expect(flowRows(prints, 60, band).map((p) => p.btc)).toEqual([0.5, 4.99]);
    expect(bandLabel(band)).toBe("0.5–5 BTC");
    expect(inBand(0.5, band) && inBand(4.99, band) && !inBand(5, band) && !inBand(0.49, band)).toBe(true);
  });

  it("writes the time as hh:mm:ss.s in BRT, and the side in words for a screen reader", () => {
    expect(shortTime("2026-12-18T02:31:07.480Z")).toBe("23:31:07.4");
    const [p] = aggregate([fill(0.3, { side: "sell", time: "2026-12-18T02:31:07.480Z" })]);
    expect(rowLabel(p!)).toBe("Sell 0.30 BTC at 48,700.0, 23:31:07.480 BRT");
  });
});

describe("the pulse (#349)", () => {
  it("Scenario: the pulse: net sellers in each of the last 20 seconds make the last 20 cells red", () => {
    const trades = Array.from({ length: 20 }, (_, i) => fill(0.4, { side: "sell", time: at(i * 1000 + 100) }));
    // and an older buy, 40 s ago (in the band: 0.8 BTC)
    trades.push(fill(0.8, { time: at(40_000) }));
    const p = pulse(aggregate(trades), T);
    expect(p.cells).toHaveLength(60);
    const last20 = p.cells.slice(-20);
    expect(last20.every((c) => c.net < 0)).toBe(true);
    expect(last20.every((c) => pulseColor(c.net)?.startsWith("rgba(140, 38, 38,"))).toBe(true);
    expect(p.cells.filter((c) => c.net > 0)).toHaveLength(1);
    expect(p.net).toBeCloseTo(0.8 - 8);
    expect(pulseLabel(p)).toBe(
      "Last 60 s of orders from 0.1 to under 1 BTC, one cell a second: 20 s net sellers, 1 s net buyers; net −7.20 BTC",
    );
  });

  it("counts only the band's orders (lower <= size < upper), nothing older than 60 s or a block", () => {
    const prints = aggregate([
      fill(0.05, { time: at(500) }),
      fill(0.4, { time: at(500), side: "sell" }),
      fill(30, { time: at(520), side: "sell" }),
      fill(1, { time: at(600) }),
      fill(0.5, { time: at(61_000) }),
      fill(0.3, { time: at(1500), block: true }),
    ]);
    const p = pulse(prints, T);
    expect(p.net).toBeCloseTo(-0.4);
    expect(p.cells.at(-1)?.sell).toBeCloseTo(0.4);
    expect(p.cells.at(-1)?.buy).toBe(0);
    expect(p.cells.at(-2)?.net).toBe(0);
    // a wider band takes the 1 BTC buy and the 30 BTC sell is still out
    const wide = pulse(prints, T, { min: 0.1, max: 10 });
    expect(wide.cells.at(-1)?.buy).toBe(1);
    expect(wide.net).toBeCloseTo(0.6);
    expect(pulseLabel(wide, { min: 0.1, max: 10 })).toMatch(/^Last 60 s of orders from 0\.1 to under 10 BTC,/);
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

describe("the flow band's saved setting (owner, 2026-12-28)", () => {
  function memory(initial: Record<string, string> = {}) {
    const items = new Map(Object.entries(initial));
    return {
      getItem: (k: string) => items.get(k) ?? null,
      setItem: (k: string, v: string) => void items.set(k, v),
      items,
    };
  }

  it("offers 0.05 to 0.5 BTC from, 0.5 to 10 BTC to, and 0.1 to under 1 BTC by default", () => {
    expect(FLOW_MIN_CHOICES).toEqual([0.05, 0.1, 0.2, 0.5]);
    expect(FLOW_MAX_CHOICES).toEqual([0.5, 1, 2, 5, 10]);
    expect(DEFAULT_BAND).toEqual({ min: 0.1, max: 1 });
    expect(loadFlowBand(memory())).toEqual(DEFAULT_BAND);
    expect(loadFlowBand(undefined)).toEqual(DEFAULT_BAND);
  });

  it("saves the band under its own key and reads it back", () => {
    const storage = memory();
    saveFlowBand(storage, { min: 0.2, max: 5 });
    expect(JSON.parse(storage.items.get(FLOW_BAND_KEY) ?? "")).toEqual({ min: 0.2, max: 5 });
    expect(loadFlowBand(storage)).toEqual({ min: 0.2, max: 5 });
  });

  it.each([
    ["not JSON", "{min"],
    ["not an object", "3"],
    ["a lower bound not offered", JSON.stringify({ min: 0.3, max: 1 })],
    ["an upper bound not offered", JSON.stringify({ min: 0.1, max: 3 })],
    ["the lower not under the upper", JSON.stringify({ min: 0.5, max: 0.5 })],
    ["text", JSON.stringify({ min: "0.1", max: "1" })],
  ])("falls back to the default for a saved value that is %s", (_, saved) => {
    expect(loadFlowBand(memory({ [FLOW_BAND_KEY]: saved }))).toEqual(DEFAULT_BAND);
  });

  it("keeps the lower bound under the upper one", () => {
    expect(withBound({ min: 0.5, max: 1 }, "max", 0.5)).toBeNull();
    expect(withBound({ min: 0.1, max: 0.5 }, "min", 0.5)).toBeNull();
    expect(withBound({ min: 0.1, max: 1 }, "max", 10)).toEqual({ min: 0.1, max: 10 });
    expect(validBand({ min: 0.05, max: 0.5 })).toEqual({ min: 0.05, max: 0.5 });
  });

  it("goes on when the storage refuses to save", () => {
    const full = {
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
    };
    expect(() => saveFlowBand(full, DEFAULT_BAND)).not.toThrow();
  });
});
