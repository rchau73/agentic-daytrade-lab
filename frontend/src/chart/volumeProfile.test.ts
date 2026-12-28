// The anchored volume profile on the 5 min and 30 s charts (#247, #257): the model the primitive paints, and its
// words (the header's legend and the tooltip).
import { describe, expect, it } from "vitest";
import type { VolumeProfileData } from "../schema";
import { anchorText, dayLegend, positionText, profileLegend, profileTooltip } from "../lib/volumeProfile";
import { anchorMark, buildProfile, EMPTY_DAY_PROFILE, EMPTY_PROFILE, profileLines, profileSlots } from "./volumeProfile";

const PROFILE: VolumeProfileData = {
  asset: "BTC",
  as_of: "2026-12-22T15:00:10.000Z",
  found: true,
  anchor_time: "2026-12-22T13:00:00.000Z",
  anchor_price: 48_900,
  anchor_kind: "swing high",
  ranges_crossed: 1,
  close: 47_520,
  bin: 9.5,
  poc: 47_504.75,
  va_low: 47_481,
  va_high: 47_538,
  node_low: 47_452.5,
  node_high: 47_566.5,
  position: "inside",
  bins: [
    { low: 47_471.5, high: 47_481, buy: 2, sell: 2, delta: 0 },
    { low: 47_481, high: 47_490.5, buy: 6, sell: 4, delta: 2 },
    { low: 47_490.5, high: 47_500, buy: 9, sell: 6, delta: 3 },
    { low: 47_500, high: 47_509.5, buy: 12, sell: 8, delta: 4 },
    { low: 47_509.5, high: 47_519, buy: 4, sell: 6, delta: -2 },
    { low: 47_519, high: 47_528.5, buy: 0, sell: 0, delta: 0 },
  ],
};

describe("the anchored volume profile on the 5 min and 30 s charts (#247)", () => {
  it("draws each bin as a bar sized by its share of the busiest bin, the value area's stronger", () => {
    const model = buildProfile(PROFILE, true);
    expect(model.bars.map((b) => b.share)).toEqual([0.2, 0.5, 0.75, 1, 0.5, 0]);
    expect(model.bars.map((b) => b.value)).toEqual([false, true, true, true, true, true]);
    expect(model.bars[3]!.buyShare).toBe(0.6);
    expect(model.bars[5]!.buyShare).toBe(0);
  });

  it("draws the POC line, the node band and the anchor's time", () => {
    const model = buildProfile(PROFILE, true);
    expect(model.poc).toBe(47_504.75);
    expect(model.node).toEqual({ low: 47_452.5, high: 47_566.5 });
    expect(model.anchor).toEqual({ time: Date.parse("2026-12-22T13:00:00Z") / 1000, price: 48_900 });
  });

  it("draws nothing with the switch off, before the first profile, or with no volume", () => {
    expect(buildProfile(PROFILE, false)).toBe(EMPTY_PROFILE);
    expect(buildProfile(null, true)).toBe(EMPTY_PROFILE);
    expect(buildProfile({ ...PROFILE, found: false, bins: [] }, true)).toBe(EMPTY_PROFILE);
    const silent = { ...PROFILE, bins: PROFILE.bins.map((b) => ({ ...b, buy: 0, sell: 0 })) };
    expect(buildProfile(silent, true)).toBe(EMPTY_PROFILE);
  });

  it("says where it starts and where the price is, in words", () => {
    expect(anchorText(PROFILE)).toBe("the swing high 48,900.0 · 10:00 BRT · 1 range back");
    expect(anchorText({ ...PROFILE, anchor_kind: "day open", anchor_time: "2026-12-22T00:00:00Z", ranges_crossed: 0 })).toBe(
      "the day's open (00:00 UTC) · 21:00 BRT",
    );
    expect(positionText("above")).toBe("above the node");
    expect(positionText(null)).toBe("–");
    expect(profileLegend(PROFILE)).toBe("VPVR · POC 47,504.8 · node 47,452.5–47,566.5 · inside");
    expect(profileLegend(null)).toBeNull();
    expect(profileTooltip(PROFILE).split("\n")).toEqual([
      "Volume profile from the swing high 48,900.0 · 10:00 BRT · 1 range back",
      "POC 47,504.8 (the most volume)",
      "Value area (70 %) 47,481.0–47,538.0",
      "Node 47,452.5–47,566.5",
      "Last close 47,520.0: inside the node",
      "Recorded and drawn only: no rule reads it yet",
    ]);
  });
});

describe("the anchor's line on a chart's time axis (#257)", () => {
  it("draws it inside the pane, at its x", () => {
    expect(anchorMark(0, 800)).toEqual({ x: 0 });
    expect(anchorMark(412.5, 800)).toEqual({ x: 412.5 });
    expect(anchorMark(800, 800)).toEqual({ x: 800 });
  });

  it("an anchor older than the 30 s chart's view falls off the left edge: a tag, no line", () => {
    expect(anchorMark(-0.5, 800)).toBe("left");
    expect(anchorMark(-12_000, 800)).toBe("left");
  });

  it("past the right edge, or not placeable (no bars yet), draws nothing", () => {
    expect(anchorMark(801, 800)).toBe("right");
    expect(anchorMark(null, 800)).toBeNull();
    expect(anchorMark(Number.NaN, 800)).toBeNull();
  });
});

describe("#396: the day's profile beside the anchored one, and their lines", () => {
  it("gives each profile its POC, VAH and VAL lines, high first", () => {
    const model = buildProfile(PROFILE, true);
    expect(model.kind).toBe("swing");
    expect(model.lines).toEqual([
      { mark: "VAH", price: 47_538 },
      { mark: "POC", price: 47_504.75 },
      { mark: "VAL", price: 47_481 },
    ]);
    expect(profileLines({ poc: 1, va_low: null, va_high: null })).toEqual([{ mark: "POC", price: 1 }]);
  });

  it("draws the day's profile with no node band and no anchor line", () => {
    const day = buildProfile({ ...PROFILE, anchor_kind: "day open", anchor_time: "2026-12-22T00:00:00.000Z" }, true, "day");
    expect(day.kind).toBe("day");
    expect(day.node).toBeNull();
    expect(day.anchor).toBeNull();
    expect(day.lines.map((l) => l.mark)).toEqual(["VAH", "POC", "VAL"]);
    expect(buildProfile(PROFILE, false, "day")).toBe(EMPTY_DAY_PROFILE);
  });

  it("puts one profile in the full slot, and both side by side with Both", () => {
    expect(profileSlots("swing").swing).toEqual({ offset: 0, share: 0.22 });
    expect(profileSlots("day").day).toEqual({ offset: 0, share: 0.22 });
    const both = profileSlots("both");
    // the swing's at the right edge, the day's just left of it: they never overlap
    expect(both.swing.offset).toBe(0);
    expect(both.day.offset).toBeGreaterThanOrEqual(both.swing.offset + both.swing.share);
  });

  it("words the day's legend", () => {
    expect(dayLegend({ ...PROFILE, node_low: null, node_high: null })).toBe("Day VP · POC 47,504.8 · VA 47,481.0–47,538.0");
    expect(dayLegend(null)).toBeNull();
  });
});
