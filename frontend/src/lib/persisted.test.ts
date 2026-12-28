// #218: every choice the Overview remembers on this device still loads after a deploy. The
// storage below is what the release before #218 wrote (the switches before "My cases" and
// "Shadow", the tapes and flow settings): nothing is wiped, but for the panel layout (#347: the
// Cockpit's panel set replaced the old one, so the old layout gives the Cockpit default).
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
  it("opens the Cockpit for a layout of the panels before it (#347), without breaking", () => {
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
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
