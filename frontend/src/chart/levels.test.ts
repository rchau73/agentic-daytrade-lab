import { describe, expect, it } from "vitest";
import { MarketStore } from "../lib/market";
import { toTime } from "../lib/messages";
import { defaultSwitches, toggle } from "../lib/switches";
import { tokens, withAlpha } from "../lib/tokens";
import { ranked, sigma, sigmaMessage, T0, walls, wallsMessage } from "../lib/fixtures";
import {
  buildLevels,
  edgeText,
  isNear,
  mainRange,
  NEAR_PCT,
  noWallsYet,
  pctLabel,
  shadowNote,
  WALL_ROW_S,
  wallLabel,
  wallsOf,
} from "./levels";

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
        fill: withAlpha(tokens.wallBand, 0.12), // gray, 12 %, every rank alike (#164)
        edge: withAlpha(tokens.wallBand, 0.45), // the dotted edges
      },
    ]);
    expect(segment?.lines).toEqual([
      { price: 40_000, color: withAlpha(tokens.wall, 0.55), width: 2, dash: "dotted" },
    ]);
    expect(segment?.from).toBe(toTime(T0));
    expect(segment?.to).toBeNull(); // the newest row reaches the right edge
  });

  it("ranks 1-3 are all traded (#164): drawn with the same weight, and each keeps the price scale", () => {
    const [segment] = buildLevels([walls()], null, ALL).segments;
    const line = { color: withAlpha(tokens.wall, 0.55), width: 2, dash: "dotted" };
    const band = { fill: withAlpha(tokens.wallBand, 0.12), edge: withAlpha(tokens.wallBand, 0.45) };
    for (const price of [44_000, 45_000, 46_000, 40_000, 39_000, 38_000]) {
      expect(segment?.lines.find((l) => l.price === price)).toEqual({ price, ...line });
      expect(segment?.bands.find((b) => b.low === price - 500)).toEqual({
        low: price - 500,
        high: price + 500,
        ...band,
      });
    }
    expect(segment?.main).toEqual([
      { wall: 44_000, prices: [43_500, 44_500, 44_000] },
      { wall: 45_000, prices: [44_500, 45_500, 45_000] },
      { wall: 46_000, prices: [45_500, 46_500, 46_000] },
      { wall: 40_000, prices: [39_500, 40_500, 40_000] },
      { wall: 39_000, prices: [38_500, 39_500, 39_000] },
      { wall: 38_000, prices: [37_500, 38_500, 38_000] },
    ]);
  });

  it("a far Call 3 does not widen the price scale: the near rule still uses ±2σ", () => {
    const row = walls({ call: [ranked(1, 101_000), ranked(2, 103_000), ranked(3, 110_000)], put: [] });
    const model = buildLevels([row], null, ALL);
    const today = sigma(); // ±2σ: 96,000-104,000
    expect(mainRange(model, 0, Infinity, (w) => isNear(w, 100_000, today))).toEqual({
      low: 100_500,
      high: 103_500,
    });
  });

  it("labels each wall on the axis with its OI and $γ: \"Call 1 · 2,140 BTC OI · $277M γ\"", () => {
    const { tags } = buildLevels([walls()], null, ALL);
    expect(tags.map((t) => t.text)).toEqual([
      "Call 1 · 2,140 BTC OI · $277M γ",
      "Call 2 · 900 BTC OI · $277M γ",
      "Call 3 · 400 BTC OI · $277M γ",
      "Put 1 · 2,140 BTC OI · $277M γ",
      "Put 2 · 900 BTC OI · $277M γ",
      "Put 3 · 400 BTC OI · $277M γ",
      "Gamma flip",
    ]);
    expect(wallLabel("Put", ranked(1, 43_500, 637.2, 277_373_204))).toBe("Put 1 · 637 BTC OI · $277M γ");
    expect(wallLabel("Call", ranked(2, 48_000, 12_345.6, 4_420_000))).toBe("Call 2 · 12,346 BTC OI · $4.4M γ");
    expect(wallLabel("Call", ranked(1, 45_500, null, null))).toBe("Call 1"); // recorded before #104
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
    // the walls (every rank) still keep the price scale
    expect(mainRange(off, 0, Infinity)).toEqual({ low: 38_000, high: 46_000 });
  });

  it("switching off the walls hides their lines and labels, and the ranges may stay", () => {
    const off = buildLevels([walls()], null, toggle(ALL, "walls"));
    expect(off.segments[0]?.lines.map((l) => l.price)).toEqual([42_000]); // the flip only
    expect(off.segments[0]?.bands).toHaveLength(6);
    expect(off.tags.map((t) => t.text)).toEqual(["Gamma flip"]);
  });
});

describe("the day σ", () => {
  it("today only: ±1σ purple solid 2 px, ±2σ purple dashed 1 px, the open yellow dotted 2 px", () => {
    const { segments, tags } = buildLevels([], sigma(), ALL);
    expect(segments).toHaveLength(1);
    expect(segments[0]?.from).toBe(toTime("2026-12-18T00:00:00Z"));
    expect(segments[0]?.main).toEqual([]); // the σ lines never widen the price scale
    expect(segments[0]?.lines).toEqual([
      { price: 104_000, color: withAlpha(tokens.sigma, 0.5), width: 1, dash: "dashed" },
      { price: 102_000, color: withAlpha(tokens.sigma, 0.5), width: 2, dash: "solid" },
      { price: 100_000, color: withAlpha(tokens.open, 1), width: 2, dash: "dotted" },
      { price: 98_000, color: withAlpha(tokens.sigma, 0.5), width: 2, dash: "solid" },
      { price: 96_000, color: withAlpha(tokens.sigma, 0.5), width: 1, dash: "dashed" },
    ]);
    expect(tags.map((t) => t.text)).toEqual(["+2σ", "+1σ", "Open 21:00 BRT", "−1σ", "−2σ"]);
    expect(tags[2]?.color).toBe(tokens.open); // the open's tag in its own yellow, the σ tags purple
    expect(tags[1]?.color).toBe(tokens.sigma);
    expect(buildLevels([], sigma(), toggle(ALL, "daySigma")).segments).toEqual([]);
  });

  it("Scenario: a restart after 00:00: the σ labels say when the IV was taken", () => {
    // #119: recorded late, the IV at 14:04 UTC; the open stays the day's, at 00:00 UTC
    const late = sigma({ late: true, iv_at: "2026-12-18T14:04:00.000Z" });
    const { segments, tags } = buildLevels([], late, ALL);
    expect(tags.map((t) => t.text)).toEqual([
      "+2σ · IV at 11:04 BRT",
      "+1σ · IV at 11:04 BRT",
      "Open 21:00 BRT",
      "−1σ · IV at 11:04 BRT",
      "−2σ · IV at 11:04 BRT",
    ]);
    expect(segments[0]?.from).toBe(toTime("2026-12-18T00:00:00Z")); // drawn from the open
    expect(segments[0]?.lines).toEqual(buildLevels([], sigma(), ALL).segments[0]?.lines);
  });

  it("a σ recorded before #119 (no iv_at) has the plain labels", () => {
    const old = buildLevels([], sigma({ iv_at: null }), ALL);
    expect(old.tags.map((t) => t.text)).toEqual(["+2σ", "+1σ", "Open 21:00 BRT", "−1σ", "−2σ"]);
  });

  it("State: no σ today: no σ lines", () => {
    const store = new MarketStore();
    store.apply(sigmaMessage(null), 0);
    expect(store.levels.sigma).toBeNull();
    expect(buildLevels([], store.levels.sigma ?? null, ALL)).toEqual({ segments: [], tags: [], edges: [] });
  });
});

describe("Scenario: the open % levels on the chart (#157)", () => {
  // The issue's open, 45,709.5, and the levels the server computed from it (`open_pct`)
  const issue = sigma({
    open: 45_709.5,
    levels: { "-2": 43_424.1, "-1": 44_566.8, "0": 45_709.5, "1": 46_852.2, "2": 47_994.9 },
    open_pct: {
      "-2.0": 44_795.3,
      "-1.5": 45_023.9,
      "-1.0": 45_252.4,
      "-0.5": 45_481.0,
      "+0.5": 45_938.0,
      "+1.0": 46_166.6,
      "+1.5": 46_395.1,
      "+2.0": 46_623.7,
    },
  });
  const ON = toggle(ALL, "openPct");

  it("off by default: nothing beyond the σ lines", () => {
    const { segments } = buildLevels([], issue, ALL);
    expect(segments).toHaveLength(1); // the σ lines only
    expect(segments[0]?.lines.map((l) => l.price)).toEqual([47_994.9, 46_852.2, 45_709.5, 44_566.8, 43_424.1]);
  });

  it("switched on: thin dashed lines at ±0.5, 1, 1.5 and 2 %, top to bottom, labelled", () => {
    const { segments, tags } = buildLevels([], issue, ON);
    const pct = segments[1]!;
    expect(pct.from).toBe(toTime("2026-12-18T00:00:00Z"));
    expect(pct.main).toEqual([]); // never widen the price scale
    expect(pct.lines.map((l) => l.price)).toEqual([
      46_623.7, 46_395.1, 46_166.6, 45_938.0, 45_481.0, 45_252.4, 45_023.9, 44_795.3,
    ]);
    expect(pct.lines.every((l) => l.width === 1 && l.dash === "dashed")).toBe(true);
    expect(pct.lines[0]?.color).toBe(withAlpha(tokens.open, 0.4));
    expect(tags.slice(5).map((t) => `${t.text} ${t.price}`)).toEqual([
      "+2.0 % 46623.7",
      "+1.5 % 46395.1",
      "+1.0 % 46166.6",
      "+0.5 % 45938",
      "−0.5 % 45481",
      "−1.0 % 45252.4",
      "−1.5 % 45023.9",
      "−2.0 % 44795.3",
    ]);
  });

  it("with the day σ off, the open is drawn with them as their anchor", () => {
    const { segments, tags } = buildLevels([], issue, toggle(ON, "daySigma"));
    expect(segments).toHaveLength(1);
    expect(segments[0]?.lines.at(-1)).toEqual({
      price: 45_709.5,
      color: withAlpha(tokens.open, 1),
      width: 2,
      dash: "dotted",
    });
    expect(tags.at(-1)?.text).toBe("Open 21:00 BRT");
    expect(tags.some((t) => t.text.includes("σ"))).toBe(false);
  });

  it("no σ today: no % levels either", () => {
    expect(buildLevels([], null, ON).segments).toEqual([]);
  });

  it("labels with a true minus", () => {
    expect(pctLabel("+1.0")).toBe("+1.0 %");
    expect(pctLabel("-0.5")).toBe("−0.5 %");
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

describe("Scenario: a far wall does not squash the candles", () => {
  it("without σ, a main wall is near within 3 % of the last price; on the limit counts as near", () => {
    expect(NEAR_PCT).toBe(0.03);
    expect(isNear(103_000, 100_000, null)).toBe(true); // exactly +3 %
    expect(isNear(97_000, 100_000, null)).toBe(true); // exactly −3 %
    expect(isNear(103_001, 100_000, null)).toBe(false);
    expect(isNear(60_000, 44_600, null)).toBe(false);
    expect(isNear(40_000, 44_600, null)).toBe(false);
    expect(isNear(60_000, null, null)).toBe(true); // no price yet: nothing to squash
  });

  it("with today's σ, a main wall is near within ±2σ; on the limit counts as near", () => {
    const today = sigma(); // ±2σ: 96,000 – 104,000
    expect(isNear(104_000, 100_000, today)).toBe(true);
    expect(isNear(96_000, 100_000, today)).toBe(true);
    expect(isNear(104_001, 100_000, today)).toBe(false);
    expect(isNear(102_500, 100_000, today)).toBe(true); // past 3 %, inside 2σ: σ decides
    expect(isNear(95_500, 99_000, today)).toBe(false);
  });

  it("only the near main walls widen the price scale", () => {
    const far = walls({ call: [ranked(1, 60_000)], put: [ranked(1, 40_000)], flip: null });
    const model = buildLevels([far], null, ALL);
    expect(mainRange(model, 0, Infinity, (w) => isNear(w, 44_600, null))).toBeNull();
    const near = walls({ call: [ranked(1, 45_000)], put: [ranked(1, 40_000)], flip: null });
    expect(mainRange(buildLevels([near], null, ALL), 0, Infinity, (w) => isNear(w, 44_600, null))).toEqual({
      low: 44_500,
      high: 45_500,
    });
  });

  it("the edge marker reads \"▲ Call 1 · 60,000 · +34.5 %\" and \"▼ Put 1 · 40,000 · −10.3 %\"", () => {
    expect(edgeText({ side: "Call", wall: 60_000 }, 44_600)).toBe("▲ Call 1 · 60,000 · +34.5 %");
    expect(edgeText({ side: "Put", wall: 40_000 }, 44_600)).toBe("▼ Put 1 · 40,000 · −10.3 %");
  });

  it("edge markers for the main walls only, in 55 % yellow, and only with \"Call/put walls\" on", () => {
    const { edges } = buildLevels([walls()], null, ALL);
    expect(edges).toEqual([
      { side: "Call", wall: 44_000, color: tokens.bg, background: withAlpha(tokens.wall, 0.55) },
      { side: "Put", wall: 40_000, color: tokens.bg, background: withAlpha(tokens.wall, 0.55) },
    ]);
    expect(buildLevels([walls()], null, toggle(ALL, "walls")).edges).toEqual([]);
  });
});

describe("Scenario: the owner compares the stable walls (#249)", () => {
  const stable = { put: [ranked(1, 39_500)], call: [ranked(1, 44_500)] };
  const rows = [walls({ stable_strong: stable }), walls({ computed_at: NEXT })];

  it("today draws the rows as they are: the traded walls", () => {
    expect(wallsOf(rows, "today")).toBe(rows);
    expect(shadowNote("today")).toBeNull();
  });

  it("a stable set draws its shadow walls with the same drawing, and none where none was recorded", () => {
    const [first, second] = wallsOf(rows, "strong");
    expect(first?.put.map((w) => w.wall)).toEqual([39_500]);
    expect(first?.call.map((w) => w.wall)).toEqual([44_500]);
    expect(second?.put).toEqual([]); // recorded before #249
    expect(wallsOf(rows, "safe").every((r) => r.put.length === 0 && r.call.length === 0)).toBe(true);
    const today = buildLevels([rows[0]!], null, ALL).segments[0]!;
    const shadow = buildLevels([first!], null, ALL, "strong").segments[0]!;
    expect(shadow.lines[0]).toEqual({ ...today.lines[0], price: 44_500 });
    expect(shadow.bands[0]).toEqual({ ...today.bands[0], low: 44_000, high: 45_000 });
  });

  it("labels a stable wall as shadow, not traded", () => {
    const [first] = wallsOf(rows, "strong");
    const texts = buildLevels([first!], null, ALL, "strong").tags.map((t) => t.text);
    expect(texts).toContain("Call 1 · stable (strong), not traded · 2,140 BTC OI · $277M γ");
    expect(texts).toContain("Put 1 · stable (strong), not traded · 2,140 BTC OI · $277M γ");
    const todays = buildLevels([rows[0]!], null, ALL).tags.map((t) => t.text);
    expect(todays).toContain("Call 1 · 2,140 BTC OI · $277M γ");
  });
});
