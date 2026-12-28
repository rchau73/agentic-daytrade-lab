// #218: every choice the Overview remembers on this device still loads after a deploy. The
// storage below is what the release before #218 wrote (the switches before "My cases" and
// "Shadow", the tapes and flow settings): nothing is wiped. (#347: the Cockpit grid replaced the
// movable panels, so their saved layout is no longer read.)
import { describe, expect, it } from "vitest";
import { FLOW_SETTINGS_KEY, loadFlowSettings } from "./flowSettings";
import { loadSwitches, loadWallSet, STORAGE_KEY as SWITCHES_KEY } from "./switches";
import { loadFilters, STORAGE_KEY as TAPES_KEY } from "./tapeFilters";
import { loadView } from "./zoom";

const previous: Record<string, string> = {
  [SWITCHES_KEY]: JSON.stringify({ vwapBands: false, daySigma: true, walls: true, wallRanges: false, swings: false, trades: true }),
  [TAPES_KEY]: JSON.stringify({ big: 2, small: 0.2 }),
  [FLOW_SETTINGS_KEY]: JSON.stringify({ aggregate: false }),
};
const storage = { getItem: (k: string) => previous[k] ?? null };

describe("a saved state from the previous format still loads (#218)", () => {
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
