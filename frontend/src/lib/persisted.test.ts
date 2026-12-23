// #218: every choice the Overview remembers on this device still loads after a deploy. The
// storage below is what the release before #218 wrote (the DOM 4 columns wide, before #182, the
// switches before "My cases" and "Shadow", the tapes and flow settings): nothing is wiped.
import { describe, expect, it } from "vitest";
import { FLOW_SETTINGS_KEY, loadFlowSettings } from "./flowSettings";
import { defaultLayouts, loadLayouts, STORAGE_KEY as LAYOUT_KEY } from "./layout";
import { loadSwitches, loadWallSet, STORAGE_KEY as SWITCHES_KEY } from "./switches";
import { loadFilters, STORAGE_KEY as TAPES_KEY } from "./tapeFilters";
import { loadView } from "./zoom";

const previous: Record<string, string> = {
  [LAYOUT_KEY]: JSON.stringify({
    version: 1,
    layouts: {
      "3xl": [
        { id: "dom", x: 0, y: 0, w: 4, h: 50 },
        { id: "chart5m", x: 4, y: 0, w: 8, h: 20 },
        { id: "chart30s", x: 12, y: 0, w: 7, h: 19 },
        { id: "chart15m", x: 4, y: 20, w: 8, h: 11 },
        { id: "chart1h", x: 12, y: 19, w: 7, h: 11 },
        { id: "range", x: 19, y: 0, w: 5, h: 10 },
        { id: "big", x: 19, y: 10, w: 5, h: 15 },
        { id: "small", x: 19, y: 25, w: 5, h: 26 },
      ],
    },
  }),
  [SWITCHES_KEY]: JSON.stringify({ vwapBands: false, daySigma: true, walls: true, wallRanges: false, swings: false, trades: true }),
  [TAPES_KEY]: JSON.stringify({ big: 2, small: 0.2 }),
  [FLOW_SETTINGS_KEY]: JSON.stringify({ aggregate: false }),
};
const storage = { getItem: (k: string) => previous[k] ?? null };

describe("a saved state from the previous format still loads (#218)", () => {
  it("keeps the layout, growing the DOM to its new minimum and adding the new panel", () => {
    const layout = loadLayouts(storage)["3xl"];
    const at = (id: string) => layout.find((i) => i.id === id);
    expect(at("dom")).toMatchObject({ x: 0, y: 0, w: 5, h: 50 }); // grown from 4 to 5 columns
    // the chart the wider DOM now covers keeps its size and goes down under it, as a move pushes
    expect(at("chart5m")).toEqual({ id: "chart5m", x: 4, y: 50, w: 8, h: 20 });
    expect(at("chart30s")).toEqual({ id: "chart30s", x: 12, y: 0, w: 7, h: 19 }); // the others stay
    expect(at("range")).toEqual({ id: "range", x: 19, y: 0, w: 5, h: 10 });
    // the panel the save did not have: its default columns, under the owner's panel there
    expect(at("aggression")).toEqual({ id: "aggression", x: 14, y: 30, w: 5, h: 5 });
    expect(loadLayouts(storage).xl).toEqual(defaultLayouts().xl); // a width never arranged
  });

  it("keeps the switches, tapes and flow settings, new ones at their defaults", () => {
    const switches = loadSwitches(storage);
    expect(switches).toMatchObject({ vwapBands: false, wallRanges: false, swings: false, trades: true });
    expect(switches).toMatchObject({ shadow: true, cases: true, openPct: false }); // new since
    expect(loadFilters(storage)).toEqual({ big: 2, small: 0.2 });
    expect(loadFlowSettings(storage).aggregate).toBe(false);
    expect(loadWallSet(storage)).toBe("today"); // #249: no wall set saved yet: today's walls
  });

  it("has no zoom saved yet: every chart opens on its span", () => {
    expect(loadView(storage, "5m")).toBeNull();
  });
});
