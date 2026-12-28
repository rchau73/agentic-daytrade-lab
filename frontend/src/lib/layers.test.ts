// #347: the Layers menu's presets set the Show switches; a hand-made set is no preset.
import { describe, expect, it } from "vitest";
import { applyPreset, layersLabel, presetOf } from "./layers";
import { defaultSwitches, toggle } from "./switches";

describe("the Layers presets", () => {
  it("Walls only: the walls, ranges, labels and the flip, nothing else", () => {
    const on = Object.entries(applyPreset("walls")).filter(([, v]) => v).map(([k]) => k);
    expect(on).toEqual(["walls", "wallRanges", "wallLabels", "flip"]);
    expect(presetOf(applyPreset("walls"))).toBe("walls");
  });

  it("Review: every layer on; Trading: no shadow, cases or open %", () => {
    expect(Object.values(applyPreset("review")).every(Boolean)).toBe(true);
    const trading = applyPreset("trading");
    expect(trading).toMatchObject({ shadow: false, cases: false, openPct: false, walls: true, signals: true, vpvr: true });
  });

  it("names the preset, or counts the layers of a hand-made set", () => {
    expect(layersLabel(applyPreset("trading"))).toBe("Trading");
    const mine = toggle(applyPreset("trading"), "swings");
    expect(presetOf(mine)).toBeNull();
    expect(layersLabel(mine)).toBe("9 of 13");
    // the first visit's defaults (all but the open % levels) are a hand-made set too
    expect(presetOf(defaultSwitches())).toBeNull();
  });
});
