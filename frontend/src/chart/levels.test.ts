import { describe, expect, it } from "vitest";
import { MarketStore } from "../lib/market";
import { toTime } from "../lib/messages";
import { defaultSwitches, toggle } from "../lib/switches";
import { tokens, withAlpha } from "../lib/tokens";
import { ranked, sigma, sigmaMessage, T0, walls, wallsMessage } from "../lib/fixtures";
import { buildLevels, mainRange, noWallsYet, WALL_ROW_S, wallLabel } from "./levels";

const ALL = defaultSwitches();
const NEXT = "2026-12-18T12:01:00.000Z";

describe("Scenario: a wall range on the chart", () => {
  it("a put wall at 40,000 with the range 39,500–40,500: a gray band, dotted edges, a yellow dotted line", () => {
    const row = walls({ put: [ranked(1, 40_000)], call: [], flip: null });
    const [segment] = buildLevels([row], null, ALL).segments;
    expect(segment?.bands).toEqual([
      {
        low: 39_500,
        high: 40_500,
        fill: withAlpha(tokens.wallBand, 0.12), // gray, 12 % for the main wall
        edge: withAlpha(tokens.wallBand, 0.45), // the dotted edges
      },
    ]);
    expect(segment?.lines).toEqual([
      { price: 40_000, color: withAlpha(tokens.wall, 0.55), width: 2, dash: "dotted" },
    ]);
    expect(segment?.from).toBe(toTime(T0));
    expect(segment?.to).toBeNull(); // the newest row reaches the right edge
  });

  it("ranks 2 and 3 are fainter and thinner, and only the main walls keep the price scale", () => {
    const [segment] = buildLevels([walls()], null, ALL).segments;
    const second = segment?.lines.find((l) => l.price === 39_000);
    expect(second).toMatchObject({ color: withAlpha(tokens.wall, 0.3), width: 1 });
    expect(segment?.bands.find((b) => b.low === 38_500)?.fill).toBe(withAlpha(tokens.wallBand, 0.05));
    expect(segment?.main.sort()).toEqual([39_500, 40_000, 40_500, 43_500, 44_000, 44_500].sort());
  });

  it("labels each wall on the axis: \"Call 1 · 2,140 BTC OI\"", () => {
    const { tags } = buildLevels([walls()], null, ALL);
    expect(tags.map((t) => t.text)).toEqual([
      "Call 1 · 2,140 BTC OI",
      "Call 2 · 900 BTC OI",
      "Call 3 · 400 BTC OI",
      "Put 1 · 2,140 BTC OI",
      "Put 2 · 900 BTC OI",
      "Put 3 · 400 BTC OI",
      "Gamma flip",
    ]);
    expect(wallLabel("Put", ranked(1, 40_000, 12_345.6))).toBe("Put 1 · 12,346 BTC OI");
    const hidden = buildLevels([walls()], null, toggle(ALL, "wallLabels")).tags;
    expect(hidden.map((t) => t.text)).toEqual(["Gamma flip"]);
  });

  it("draws the gamma flip as a cyan dashed line", () => {
    const [segment] = buildLevels([walls()], null, ALL).segments;
    expect(segment?.lines.find((l) => l.price === 42_000)).toEqual({
      price: 42_000,
      color: withAlpha(tokens.flip, 0.6),
      width: 1,
      dash: "dashed",
    });
    const off = buildLevels([walls()], null, toggle(ALL, "flip"));
    expect(off.segments[0]?.lines.some((l) => l.price === 42_000)).toBe(false);
  });
});

describe("Scenario: walls move", () => {
  it("when the walls are recomputed the band moves, and the old one stays in the history at its time", () => {
    const store = new MarketStore();
    store.loadWalls({ asset: "BTC", walls: [walls()] });
    store.apply(wallsMessage(walls({ computed_at: NEXT, put: [ranked(1, 41_000)], call: [] })), 0);
    const [old, moved] = buildLevels(store.levels.walls, null, ALL).segments;
    expect(old).toMatchObject({ from: toTime(T0), to: toTime(NEXT) });
    expect(old?.bands[0]).toMatchObject({ low: 43_500, high: 44_500 }); // the calls first
    expect(old?.bands.some((b) => b.low === 39_500)).toBe(true);
    expect(moved).toMatchObject({ from: toTime(NEXT), to: null });
    expect(moved?.bands.map((b) => [b.low, b.high])).toEqual([[40_500, 41_500]]);
  });

  it("a row sent again replaces itself; a gap in the recording stays a gap", () => {
    const store = new MarketStore();
    store.apply(wallsMessage(walls()), 0);
    store.apply(wallsMessage(walls()), 0);
    store.loadWalls({ asset: "BTC", walls: [walls(), walls({ computed_at: "2026-12-18T12:10:00.000Z" })] });
    expect(store.levels.walls).toHaveLength(2);
    const [first] = buildLevels(store.levels.walls, null, ALL).segments;
    expect(first?.to).toBe(toTime(T0) + WALL_ROW_S);
  });
});

describe("Scenario: switching off the ranges keeps the walls", () => {
  it("no bands and no edges, the wall lines stay", () => {
    const off = buildLevels([walls()], null, toggle(ALL, "wallRanges"));
    const [segment] = off.segments;
    expect(segment?.bands).toEqual([]);
    expect(segment?.lines.filter((l) => l.dash === "dotted").map((l) => l.price)).toEqual([
      44_000, 45_000, 46_000, 40_000, 39_000, 38_000,
    ]);
    // the main walls still keep the price scale
    expect(mainRange(off, 0, Infinity)).toEqual({ low: 40_000, high: 44_000 });
  });

  it("switching off the walls hides their lines and labels, and the ranges may stay", () => {
    const off = buildLevels([walls()], null, toggle(ALL, "walls"));
    expect(off.segments[0]?.lines.map((l) => l.price)).toEqual([42_000]); // the flip only
    expect(off.segments[0]?.bands).toHaveLength(6);
    expect(off.tags.map((t) => t.text)).toEqual(["Gamma flip"]);
  });
});

describe("the day σ", () => {
  it("purple, today only: ±1σ solid 2 px, ±2σ dashed 1 px, the open dotted at 30 %", () => {
    const { segments, tags } = buildLevels([], sigma(), ALL);
    expect(segments).toHaveLength(1);
    expect(segments[0]?.from).toBe(toTime("2026-12-18T00:00:00Z"));
    expect(segments[0]?.main).toEqual([]); // the σ lines never widen the price scale
    expect(segments[0]?.lines).toEqual([
      { price: 104_000, color: withAlpha(tokens.sigma, 0.5), width: 1, dash: "dashed" },
      { price: 102_000, color: withAlpha(tokens.sigma, 0.5), width: 2, dash: "solid" },
      { price: 100_000, color: withAlpha(tokens.sigma, 0.3), width: 1, dash: "dotted" },
      { price: 98_000, color: withAlpha(tokens.sigma, 0.5), width: 2, dash: "solid" },
      { price: 96_000, color: withAlpha(tokens.sigma, 0.5), width: 1, dash: "dashed" },
    ]);
    expect(tags.map((t) => t.text)).toEqual(["+2σ", "+1σ", "Open", "−1σ", "−2σ"]);
    expect(buildLevels([], sigma(), toggle(ALL, "daySigma")).segments).toEqual([]);
  });

  it("State: no σ today: no σ lines", () => {
    const store = new MarketStore();
    store.apply(sigmaMessage(null), 0);
    expect(store.levels.sigma).toBeNull();
    expect(buildLevels([], store.levels.sigma ?? null, ALL)).toEqual({ segments: [], tags: [] });
  });
});

describe("State: no walls yet", () => {
  it("an empty walls row draws no walls, ranges or flip", () => {
    const empty = walls({ put: [], call: [], flip: null, regime: null, expiry: null });
    expect(noWallsYet(empty)).toBe(true);
    expect(noWallsYet(walls())).toBe(false);
    expect(noWallsYet(null)).toBe(false); // not known yet: no banner
    const model = buildLevels([empty], null, ALL);
    expect(model.segments[0]).toMatchObject({ bands: [], lines: [], main: [] });
    expect(model.tags).toEqual([]);
  });
});
