// #390: the DOM's left column: the profiles' bins on the ladder's rows, the POC / VAH / VAL rows.
import { describe, expect, it } from "vitest";
import type { VolumeBinData, VolumeProfileData } from "../schema";
import { barPct, binsToRows, largest, profileCellLabel, profileMarks, shortUsd } from "./domProfile";

const bin = (low: number, high: number, buy: number, sell: number): VolumeBinData => ({ low, high, buy, sell, delta: buy - sell });

function profile(over: Partial<VolumeProfileData>): VolumeProfileData {
  return {
    asset: "BTC", as_of: "2026-12-18T14:00:00.000Z", found: true, anchor_time: null, anchor_price: null, anchor_kind: "day open",
    ranges_crossed: 0, close: 48_520, bin: 9.5, poc: null, va_low: null, va_high: null, node_low: null, node_high: null,
    position: null, bins: [], ...over,
  };
}

describe("the profile on the DOM's rows", () => {
  it("spreads a bin over the rows it overlaps, in proportion to the overlap", () => {
    // a 9.5 USD bin from 48,497.5: 2.5 USD in the 48,495 row, 5 in 48,500, 2 in 48,505
    const rows = binsToRows([bin(48_497.5, 48_507, 6, 3.5)], 5, 0.5);
    expect(rows.volume.get(48_495)).toBeCloseTo((9.5 * 2.5) / 9.5);
    expect(rows.volume.get(48_500)).toBeCloseTo((9.5 * 5) / 9.5);
    expect(rows.volume.get(48_505)).toBeCloseTo((9.5 * 2) / 9.5);
    expect(rows.delta.get(48_500)).toBeCloseTo((2.5 * 5) / 9.5);
    const total = [...rows.volume.values()].reduce((a, b) => a + b, 0);
    expect(total).toBeCloseTo(9.5); // no volume made up or lost
  });

  it("sums the bins that share a row", () => {
    const rows = binsToRows([bin(48_500, 48_502.5, 1, 0), bin(48_502.5, 48_505, 0, 2)], 5, 0.5);
    expect(rows.volume.get(48_500)).toBe(3);
    expect(rows.delta.get(48_500)).toBe(-1);
  });

  it("leaves a row with no bin out: no bar, never a zero one", () => {
    const rows = binsToRows([bin(48_500, 48_505, 1, 1)], 5, 0.5);
    expect(rows.volume.has(48_505)).toBe(false);
    expect(rows.delta.has(48_495)).toBe(false);
    expect(binsToRows([], 5, 0.5).volume.size).toBe(0);
  });

  it("maps onto finer rows than the bin, and on rows under the tick each tick", () => {
    const rows = binsToRows([bin(48_500, 48_502, 2, 2)], 0.01, 0.5);
    expect([...rows.volume.keys()]).toEqual([48_500, 48_500.5, 48_501, 48_501.5]);
    expect(rows.volume.get(48_501)).toBe(1);
  });

  it("Scenario: the left column: the POC row and the buyers' green rows", () => {
    // Given the anchored VPVR has its POC at 48,500 and buyers dominated 48,450–48,470 today
    const anchored = profile({ poc: 48_502, va_low: 48_480, va_high: 48_530, bins: [bin(48_480, 48_500, 4, 4), bin(48_500, 48_510, 20, 10), bin(48_510, 48_530, 3, 3)] });
    const day = profile({ bins: [bin(48_450, 48_475, 50, 10)] });
    const vp = binsToRows(anchored.bins, 5, 0.5);
    const widest = [...vp.volume].sort((a, b) => b[1] - a[1])[0]?.[0];
    // Then the 48,500 row shows the widest gray bar marked POC
    expect(widest).toBe(48_500);
    expect(profileMarks(anchored, 5, 0.5).get(48_500)).toEqual(["POC"]);
    // and the 48,450–48,470 rows a green delta bar
    const delta = binsToRows(day.bins, 5, 0.5).delta;
    for (const row of [48_450, 48_455, 48_460, 48_465, 48_470]) expect(delta.get(row)).toBeGreaterThan(0);
  });

  it("marks the value area's edges on their rows: its high is the top bin's upper edge", () => {
    const marks = profileMarks(profile({ poc: 48_502.5, va_low: 48_480, va_high: 48_530 }), 5, 0.5);
    expect(marks.get(48_480)).toEqual(["VAL"]);
    expect(marks.get(48_525)).toEqual(["VAH"]);
    expect(marks.has(48_530)).toBe(false);
    expect(profileMarks(profile({ found: false, poc: 48_500 }), 5, 0.5).size).toBe(0);
    expect(profileMarks(null, 5, 0.5).size).toBe(0);
  });

  it("scales the bars to the largest row, and words the cell", () => {
    expect(largest(new Map([[1, -30], [2, 10]]))).toBe(30);
    expect(barPct(-15, 30)).toBe(50);
    expect(barPct(5, 0)).toBe(0);
    expect(shortUsd(1_234_000)).toBe("1.2M");
    expect(shortUsd(-85_000, true)).toBe("−85K");
    expect(profileCellLabel(1_200_000, 340_000, ["POC"])).toBe("VP 1.2M USD · Δ day +340K USD (buyers) · POC");
    expect(profileCellLabel(undefined, -5_000, [])).toBe("Δ day −5K USD (sellers)");
    expect(profileCellLabel(undefined, undefined, [])).toBe("");
  });
});
