import { describe, expect, it } from "vitest";
import { DEFAULT_FLOW_SETTINGS, FLOW_SETTINGS_KEY, loadFlowSettings, saveFlowSettings } from "./flowSettings";

function memory(): Pick<Storage, "getItem" | "setItem"> {
  const data = new Map<string, string>();
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

describe("the flow column's saved choices (#113)", () => {
  it("defaults to a 15 s half-life, aggregated prints and auto-center", () => {
    expect(loadFlowSettings(memory())).toEqual({ halfLife: 15, aggregate: true, autoCenter: true });
    expect(loadFlowSettings(undefined)).toEqual(DEFAULT_FLOW_SETTINGS);
  });

  it("keeps the half-life and the switches over a reload", () => {
    const storage = memory();
    saveFlowSettings(storage, { halfLife: 60, aggregate: false, autoCenter: false });
    expect(loadFlowSettings(storage)).toEqual({ halfLife: 60, aggregate: false, autoCenter: false });
  });

  it("ignores what it cannot use", () => {
    const storage = memory();
    storage.setItem(FLOW_SETTINGS_KEY, JSON.stringify({ halfLife: 30, aggregate: "yes", autoCenter: false }));
    expect(loadFlowSettings(storage)).toEqual({ halfLife: 15, aggregate: true, autoCenter: false });
    storage.setItem(FLOW_SETTINGS_KEY, "{oops");
    expect(loadFlowSettings(storage)).toEqual(DEFAULT_FLOW_SETTINGS);
  });
});
