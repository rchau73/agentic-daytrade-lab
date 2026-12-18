import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import { filterTape, summarize, summaryLine } from "./tape";
import {
  aggressionMin,
  ALPHA_MAX,
  ALPHA_MIN,
  contrast,
  DEFAULT_FILTERS,
  formatThreshold,
  loadFilters,
  over,
  parseThreshold,
  PRESETS,
  rowAlpha,
  rowBackground,
  saveFilters,
  STORAGE_KEY,
} from "./tapeFilters";
import { tokens } from "./tokens";

const NOW = Date.parse("2026-12-18T14:00:00.000Z");

function print(id: string, btc: number, side: "buy" | "sell" = "buy"): TapeTrade {
  return {
    id,
    time: "2026-12-18T13:59:30.000Z",
    price: 100_000,
    amount: btc * 100_000,
    amount_btc: btc,
    side,
    large: btc >= 20,
    block: false,
  };
}

function memory(): Storage {
  const data = new Map<string, string>();
  return {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => void data.set(k, v),
    removeItem: (k) => void data.delete(k),
    clear: () => data.clear(),
    key: () => null,
    get length() {
      return data.size;
    },
  };
}

describe("the tapes' size filters (#102)", () => {
  it("Scenario: the owner lowers the big-player filter", () => {
    // Given the big-player tape at 5 BTC
    const storage = memory();
    const filters = loadFilters(storage);
    expect(filters).toEqual(DEFAULT_FILTERS);
    expect(filters.big).toBe(5);
    // When the owner picks 2 BTC
    expect(PRESETS).toContain(2);
    const next = { ...filters, big: 2 };
    saveFilters(storage, next);
    // Then trades of 2 BTC or more show, the title and summary read the threshold
    const trades = [print("a", 7.5), print("b", 2), print("c", 1.99)];
    expect(filterTape(trades, next.big).map((t) => t.id)).toEqual(["a", "b"]);
    expect(`Big players ≥ ${formatThreshold(next.big)} BTC`).toBe("Big players ≥ 2 BTC");
    expect(summaryLine(summarize(trades, next.big, NOW), next.big)).toMatch(/^Last 5 min ≥ 2 BTC: 2 prints/);
    // and the choice survives a reload
    expect(loadFilters(storage)).toEqual({ big: 2, small: 1 });
  });

  it("has the presets 0.1 to 20 and takes a custom value from 0.01 to 1000", () => {
    expect(PRESETS).toEqual([0.1, 0.5, 1, 2, 5, 10, 20]);
    expect(parseThreshold("2.5")).toBe(2.5);
    expect(parseThreshold("0,25")).toBe(0.25);
    expect(parseThreshold("0.01")).toBe(0.01);
    expect(parseThreshold("1000")).toBe(1000);
    for (const bad of ["0.001", "0", "1000.5", "-1", "abc", "", "1e3"]) expect(parseThreshold(bad)).toBeNull();
  });

  it("ignores a saved value it cannot use, keeping the default for that tape", () => {
    const storage = memory();
    storage.setItem(STORAGE_KEY, JSON.stringify({ big: 5000, small: 0.5 }));
    expect(loadFilters(storage)).toEqual({ big: 5, small: 0.5 });
    storage.setItem(STORAGE_KEY, "{not json");
    expect(loadFilters(storage)).toEqual(DEFAULT_FILTERS);
    expect(loadFilters(undefined)).toEqual(DEFAULT_FILTERS);
  });

  it("sums the aggression bar from the lower threshold", () => {
    expect(aggressionMin({ big: 5, small: 1 })).toBe(1);
    expect(aggressionMin({ big: 0.5, small: 2 })).toBe(0.5);
    expect(formatThreshold(1000)).toBe("1,000");
    expect(formatThreshold(0.1)).toBe("0.1");
  });
});

describe("the rows' colours (#102)", () => {
  it("Scenario: the flow's direction at a glance", () => {
    // Given 3 buys then 2 sells above the threshold
    const trades = [print("b1", 2), print("b2", 3), print("b3", 6), print("s1", 2, "sell"), print("s2", 9, "sell")];
    const rows = filterTape(trades, 1).map((t) => rowBackground(t.side, t.amount_btc, 1));
    // Then the buy rows are green and the sell rows red
    for (const bg of rows.slice(0, 3)) expect(bg).toMatch(/^rgba\(38, 166, 154, /);
    for (const bg of rows.slice(3)) expect(bg).toMatch(/^rgba\(239, 83, 80, /);
  });

  it("scales the alpha from 12 % at the threshold to 40 % at 20 x it", () => {
    expect(rowAlpha(2, 2)).toBeCloseTo(ALPHA_MIN);
    expect(rowAlpha(40, 2)).toBeCloseTo(ALPHA_MAX);
    expect(rowAlpha(400, 2)).toBeCloseTo(ALPHA_MAX);
    expect(rowAlpha(21, 2)).toBeCloseTo(0.26); // halfway between 2 and 40
    expect(rowAlpha(0.5, 2)).toBeCloseTo(ALPHA_MIN);
  });

  it("keeps the rows' text at 4.5:1 or more on the strongest tint", () => {
    for (const tint of [tokens.up, tokens.down]) {
      for (const alpha of [ALPHA_MIN, ALPHA_MAX]) {
        expect(contrast(tokens.text, over(tint, alpha, tokens.surface))).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});
