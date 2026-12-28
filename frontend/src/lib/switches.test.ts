import { describe, expect, it } from "vitest";
import {
  defaultSwitches,
  loadSwitches,
  loadWallSet,
  saveWallSet,
  WALL_SET_KEY,
  WALL_SETS,
  saveSwitches,
  shownSwitches,
  STORAGE_KEY,
  toggle,
} from "./switches";

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    data,
  };
}

describe("the Show switches", () => {
  it("shows only the overlays this page draws, in the handoff's order", () => {
    expect(shownSwitches().map((s) => s.label)).toEqual([
      "VWAP σ bands",
      "Day σ (implied)",
      "Open % levels",
      "Call/put walls",
      "Wall ranges",
      "Wall labels",
      "Gamma flip",
      "Swings",
      "Look-to signals",
      "Trades",
      "Defended levels · shadow", // #347: a layer of the Layers menu
      "My cases", // #203
      "Volume profile", // #247
    ]);
  });

  it("starts with everything on but the open % levels (#157)", () => {
    const { openPct, ...rest } = loadSwitches(memoryStorage());
    expect(openPct).toBe(false);
    expect(Object.values(rest).every(Boolean)).toBe(true);
  });

  it("keeps a choice saved before the open % levels existed, and remembers them on", () => {
    const old = memoryStorage({ [STORAGE_KEY]: JSON.stringify({ swings: false }) });
    expect(loadSwitches(old)).toEqual({ ...defaultSwitches(), swings: false, openPct: false });
    const storage = memoryStorage();
    saveSwitches(storage, toggle(defaultSwitches(), "openPct"));
    expect(loadSwitches(storage).openPct).toBe(true);
  });

  it("remembers the choice on the device", () => {
    const storage = memoryStorage();
    const off = toggle(toggle(defaultSwitches(), "swings"), "vwapBands");
    saveSwitches(storage, off);
    const loaded = loadSwitches(storage);
    expect(loaded.swings).toBe(false);
    expect(loaded.vwapBands).toBe(false);
    expect(loaded.walls).toBe(true);
    expect(JSON.parse(storage.data.get(STORAGE_KEY)!)).toMatchObject({ swings: false });
  });

  it("has no switch for EMA 9, SMA 20 or VWAP, and ignores one saved before (owner, 2026-12-18)", () => {
    const labels = shownSwitches().map((s) => s.label);
    for (const always of ["EMA 9", "SMA 20", "VWAP"]) expect(labels).not.toContain(always);
    const old = memoryStorage({ [STORAGE_KEY]: JSON.stringify({ ema9: false, sma20: false, vwap: false }) });
    expect(loadSwitches(old)).toEqual(defaultSwitches());
  });

  it("falls back to the defaults on anything unreadable", () => {
    expect(loadSwitches(memoryStorage({ [STORAGE_KEY]: "{oops" }))).toEqual(defaultSwitches());
    const odd = memoryStorage({ [STORAGE_KEY]: JSON.stringify({ swings: "no", nope: false }) });
    expect(loadSwitches(odd)).toEqual(defaultSwitches());
    expect(loadSwitches(undefined)).toEqual(defaultSwitches());
  });

  it("survives a storage that refuses to save", () => {
    const full = {
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
    };
    expect(() => saveSwitches(full, defaultSwitches())).not.toThrow();
  });

  it("has a Shadow switch, on by default, that a saved choice from before keeps on (#179)", () => {
    expect(defaultSwitches().shadow).toBe(true);
    const before = memoryStorage({ [STORAGE_KEY]: JSON.stringify({ trades: false }) });
    expect(loadSwitches(before)).toMatchObject({ trades: false, shadow: true });
    expect(toggle(defaultSwitches(), "shadow").shadow).toBe(false);
  });
});

describe("the 5 min chart's Walls selector (#249)", () => {
  it("offers today and the two stable sets, today first", () => {
    expect(WALL_SETS.map((s) => s.label)).toEqual(["today", "stable (strong)", "stable (safe)"]);
  });

  it("is today until the owner picks another, and remembers the pick", () => {
    const storage = memoryStorage();
    expect(loadWallSet(storage)).toBe("today");
    saveWallSet(storage, "strong");
    expect(storage.data.get(WALL_SET_KEY)).toBe('"strong"');
    expect(loadWallSet(storage)).toBe("strong");
  });

  it("reads anything unknown or unreadable as today", () => {
    expect(loadWallSet(memoryStorage({ [WALL_SET_KEY]: '"loose"' }))).toBe("today");
    expect(loadWallSet(memoryStorage({ [WALL_SET_KEY]: "{" }))).toBe("today");
    expect(loadWallSet(undefined)).toBe("today");
  });
});
