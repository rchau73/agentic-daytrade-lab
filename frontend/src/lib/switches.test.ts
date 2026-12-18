import { describe, expect, it } from "vitest";
import {
  defaultSwitches,
  loadSwitches,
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
      "EMA 9",
      "SMA 20",
      "VWAP",
      "VWAP σ bands",
      "Day σ (implied)",
      "Call/put walls",
      "Wall ranges",
      "Wall labels",
      "Gamma flip",
      "Swings",
      "Signals & trades",
    ]);
  });

  it("starts with everything on", () => {
    expect(Object.values(loadSwitches(memoryStorage())).every(Boolean)).toBe(true);
  });

  it("remembers the choice on the device", () => {
    const storage = memoryStorage();
    const off = toggle(toggle(defaultSwitches(), "ema9"), "vwapBands");
    saveSwitches(storage, off);
    const loaded = loadSwitches(storage);
    expect(loaded.ema9).toBe(false);
    expect(loaded.vwapBands).toBe(false);
    expect(loaded.sma20).toBe(true);
    expect(JSON.parse(storage.data.get(STORAGE_KEY)!)).toMatchObject({ ema9: false });
  });

  it("falls back to the defaults on anything unreadable", () => {
    expect(loadSwitches(memoryStorage({ [STORAGE_KEY]: "{oops" }))).toEqual(defaultSwitches());
    const odd = memoryStorage({ [STORAGE_KEY]: JSON.stringify({ ema9: "no", nope: false }) });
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
});
