// #390: the DOM's left column: the profiles' bins on the ladder's rows, the POC / VAH / VAL rows.
import { describe, expect, it } from "vitest";
import type { VolumeBinData, VolumeProfileData } from "../schema";
import {
  barPct,
  binsToRows,
  DEFAULT_DELTA_WIDTH,
  DELTA_WIDTH_KEY,
  DELTA_WIDTHS,
  deltaBarPct,
  largest,
  LINE_EDGE,
  loadDeltaWidth,
  profileCellLabel,
  profileMarks,
  saveDeltaWidth,
  shortUsd,
  spanHead,
} from "./domProfile";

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

  it("words the delta by its span (#396)", () => {
    expect(profileCellLabel(undefined, 2_000, [], "swing")).toBe("Δ swing +2K USD (buyers)");
    expect(profileCellLabel(undefined, -2_000, ["VAL"], "day")).toBe("Δ day −2K USD (sellers) · VAL");
  });
});

describe("the delta's scale: the whole shown profile's largest |delta| (not #396's on-screen max, not #421's volume)", () => {
  // A profile like the live one on 2026-12-29: the busiest price traded 100,000 USD, balanced; the
  // most one-sided price's |delta| is 1,500 USD, 1.5 % of it (Day 1.4 %, Swing 1.6 %, live)
  const realistic = () =>
    binsToRows(
      [
        bin(48_500, 48_505, 50_000, 50_000),
        bin(48_505, 48_510, 40_750, 39_250),
        bin(48_510, 48_515, 30_000, 30_600),
        bin(48_515, 48_520, 20_200, 20_000),
      ],
      5,
      0.5,
    );

  it("Scenario: the profile's most one-sided price fills the Δ bar width (regression, #421)", () => {
    // Given net delta that is small against gross volume (largest |delta| 1.5 % of the largest volume)
    const rows = realistic();
    expect(largest(rows.volume)).toBe(100_000);
    const deltaScale = largest(rows.delta);
    expect(deltaScale).toBe(1_500);
    // Then the most one-sided price's bar is exactly the setting's width, at 30 % and at 100 %
    // (#421's volume scale gave 0.45 % and 1.5 %: the 2 px minimum, whatever the setting)
    expect(deltaBarPct(rows.delta.get(48_505)!, deltaScale, 30)).toBe(30);
    expect(deltaBarPct(rows.delta.get(48_505)!, deltaScale, 100)).toBe(100);
    // and every other row is in proportion: 600 of 1,500 and 200 of 1,500
    expect(deltaBarPct(rows.delta.get(48_510)!, deltaScale, 100)).toBeCloseTo(40);
    expect(deltaBarPct(rows.delta.get(48_515)!, deltaScale, 30)).toBeCloseTo(4);
    // the busiest price's balanced delta draws nothing
    expect(deltaBarPct(rows.delta.get(48_500)!, deltaScale, 100)).toBe(0);
  });

  it("Scenario: a breakout into a fresh, lightly traded region shows small delta bars", () => {
    // Given the realistic profile and, on screen, a region not yet traded today where every row
    // traded about 50 USD, all of it one-sided: every row on screen is similar
    const rows = binsToRows(
      [
        bin(48_500, 48_505, 50_000, 50_000),
        bin(48_505, 48_510, 40_750, 39_250),
        bin(48_900, 48_905, 50, 0),
        bin(48_905, 48_910, 0, 48),
        bin(48_910, 48_915, 45, 0),
      ],
      5,
      0.5,
    );
    const deltaScale = largest(rows.delta);
    expect(deltaScale).toBe(1_500);
    // Then their bars are small, against the profile's biggest delta, not the biggest on screen:
    // 30 % × 50 / 1,500 = 1 % of the column (#396 scaled them to 100 %, 96 %, 90 % of the width)
    expect(deltaBarPct(rows.delta.get(48_900)!, deltaScale, DEFAULT_DELTA_WIDTH)).toBeCloseTo(1);
    expect(deltaBarPct(rows.delta.get(48_905)!, deltaScale, DEFAULT_DELTA_WIDTH)).toBeCloseTo(0.96);
    for (const price of [48_900, 48_905, 48_910]) {
      expect(deltaBarPct(rows.delta.get(price)!, deltaScale, 100)).toBeLessThan(5);
    }
  });

  it("is at most the Δ bar width, for every choice", () => {
    for (const maxPct of DELTA_WIDTHS) {
      expect(deltaBarPct(1_000, 1_000, maxPct)).toBe(maxPct);
      expect(deltaBarPct(-5_000, 1_000, maxPct)).toBe(maxPct); // clamped
      expect(deltaBarPct(-500, 1_000, maxPct)).toBe(maxPct / 2);
    }
    expect(deltaBarPct(10, 0, 30)).toBe(0); // no profile, no scale
  });

  it("offers 20–100 % in steps of 10, 30 % by default", () => {
    expect(DELTA_WIDTHS).toEqual([20, 30, 40, 50, 60, 70, 80, 90, 100]);
    expect(DEFAULT_DELTA_WIDTH).toBe(30);
  });

  it("saves the Δ bar width per DOM, and ignores what it cannot use", () => {
    const data = new Map<string, string>();
    const storage = { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) };
    expect(loadDeltaWidth(storage, "panel")).toBe(30);
    saveDeltaWidth(storage, "panel", 60);
    saveDeltaWidth(storage, "phone", 20);
    expect(loadDeltaWidth(storage, "panel")).toBe(60);
    expect(loadDeltaWidth(storage, "phone")).toBe(20);
    expect(JSON.parse(data.get(DELTA_WIDTH_KEY)!)).toEqual({ panel: 60, phone: 20 });
    data.set(DELTA_WIDTH_KEY, JSON.stringify({ panel: 35, phone: "50" }));
    expect(loadDeltaWidth(storage, "panel")).toBe(30);
    expect(loadDeltaWidth(storage, "phone")).toBe(30);
    data.set(DELTA_WIDTH_KEY, "{oops");
    expect(loadDeltaWidth(storage, "panel")).toBe(30);
    expect(loadDeltaWidth(undefined, "panel")).toBe(30);
  });
});

describe("#396: the lines and the header", () => {
  it("scales to nothing when the profile has no delta, and by size whatever the sign", () => {
    expect(largest(new Map())).toBe(0);
    expect(largest(new Map([[1, 5], [2, -8], [3, 0]]))).toBe(8);
  });

  it("puts VAH at its row's top, the POC through the middle, VAL at the bottom", () => {
    expect(LINE_EDGE).toEqual({ VAH: "top", POC: "middle", VAL: "bottom" });
    // the value area 48,480–48,530 on 5 USD rows: VAH's line on top of the 48,525 row is 48,530,
    // VAL's under the 48,480 row is 48,480: the lines sit on the area's own edges
    const marks = profileMarks(profile({ poc: 48_502.5, va_low: 48_480, va_high: 48_530 }), 5, 0.5);
    const top = (row: number) => row + 5;
    const edge = (row: number, mark: "VAH" | "VAL") => (LINE_EDGE[mark] === "top" ? top(row) : row);
    expect(edge(48_525, "VAH")).toBe(48_530);
    expect(edge(48_480, "VAL")).toBe(48_480);
    expect(marks.get(48_500)).toEqual(["POC"]);
  });

  it("shows the longest header words that fit the column, or none", () => {
    const measure = (text: string) => text.length * 6; // 6 px a character
    expect(spanHead("swing", 100, measure, 7)).toBe("VP · Δ Swing"); // 72 + 7
    expect(spanHead("swing", 50, measure, 7)).toBe("Swing"); // 30 + 7
    expect(spanHead("day", 20, measure, 7)).toBe("D"); // "Day" needs 25
    expect(spanHead("day", 4, measure, 7)).toBe(""); // nothing that would clip
    expect(spanHead("day", null, null, 7)).toBe("VP · Δ Day"); // before the ladder is measured
  });
});
