import { describe, expect, it } from "vitest";
import { toTime } from "../lib/messages";
import { SHADOW_DAY, shadowSignal, shadowTrade } from "../lib/shadow.fixture";
import { buildShadow, LEVEL_TAIL_S, shadowTooltips } from "./shadow";

const t = (hhmm: string) => toTime(`2026-12-18T${hhmm}:00.000Z`);
const ALL = { shadow: true, trades: true };

describe("defended levels and shadow trades on a chart (#179)", () => {
  it("draws each level as a short line at its price with its score badge, from its first test", () => {
    const { levels } = buildShadow(SHADOW_DAY, ALL, 300, null);
    expect(levels.map((l) => [l.price, l.badge])).toEqual([
      [98_560, "S 98,560 · 74 · entered"],
      [98_640, "R 98,640 · 55 · skipped"],
      [98_580, "S 98,580 · 61 · new"],
    ]);
    // entered: to its trade's last exit; skipped: a short tail after the signal; new: the right edge
    expect(levels.map((l) => [l.from, l.to])).toEqual([
      [t("13:05"), t("13:50")],
      [t("13:30"), t("13:40") + LEVEL_TAIL_S],
      [t("13:45"), null],
    ]);
  });

  it("tells the statuses apart by style and by word, never by colour alone", () => {
    const statuses = ["new", "entered", "skipped", "expired", "invalidated"] as const;
    const day = { ...SHADOW_DAY, trades: [], signals: statuses.map((status, i) => shadowSignal({ id: `x${i}`, status })) };
    const levels = buildShadow(day, ALL, 30, null).levels;
    expect(levels.map((l) => [l.dash, l.width, l.badge.split(" · ").at(-1)])).toEqual([
      ["solid", 2, "new"],
      ["solid", 2, "entered"],
      ["dashed", 1, "skipped"],
      ["dotted", 1, "expired"],
      ["dotted", 1, "× invalidated"],
    ]);
    expect(levels[3]!.alpha).toBeLessThan(1);
  });

  it("gives each level its reason, and why it ended, as the tooltip", () => {
    const tips = shadowTooltips(buildShadow(SHADOW_DAY, ALL, 300, null));
    expect(tips.get("level-s-1")).toBe(
      "Shadow · Support 98,560 defended · score 74 · entered\n" +
        "Support 98,560 defended: 2 tests rejected, absorption 41 BTC sold into it without a new low",
    );
    expect(tips.get("level-s-2")).toContain("Why skipped: against gamma: score under 80");
  });

  it("draws a shadow trade like the bot's: on its bar, at the exact price, a buy ▲ and the exits ▼", () => {
    const { marks } = buildShadow(SHADOW_DAY, ALL, 300, null);
    expect(marks.map((m) => [m.text, m.time, m.price, m.shape])).toEqual([
      ["Shadow E", t("13:20"), 98_575, "arrowUp"],
      ["Shadow partial", t("13:35"), 98_625, "arrowDown"],
      ["Shadow break-even", t("13:50"), 98_600, "arrowDown"],
    ]);
    expect(marks[0]!.tooltip).toBe(
      "Shadow entry · buy 1,000 USD at 98,575.0 · stop 98,550.0 · score 74 · not an order",
    );
    expect(marks[2]!.tooltip).toBe(
      "Shadow break-even · sell 50 % at 98,600.0 · +1.00 R · no breakout · result +1.50 R · +0.000012 BTC",
    );
  });

  it("draws a pullback slice (#222) like a shadow trade, its entry labelled PB with its own stop", () => {
    const pb = shadowTrade({ id: "P-1-1", setup: "pullback slice", stop: 98_550, exits: [] });
    const { marks } = buildShadow({ ...SHADOW_DAY, trades: [pb] }, ALL, 300, null);
    expect(marks.map((m) => m.text)).toEqual(["Shadow PB"]);
    expect(marks[0]!.tooltip).toBe(
      "Shadow pullback slice · buy 1,000 USD at 98,575.0 · its own stop 98,550.0 · added to the live trade · not an order",
    );
  });

  it("draws a short's entry ▼ over its price and its exits ▲", () => {
    const day = { ...SHADOW_DAY, trades: [shadowTrade({ side: "sell", entry: 98_630 })] };
    expect(buildShadow(day, ALL, 30, null).marks.map((m) => m.shape)).toEqual(["arrowDown", "arrowUp", "arrowUp"]);
  });

  it("draws the stops dashed: the initial one, and the moved one from the first exit", () => {
    const { stops } = buildShadow(SHADOW_DAY, ALL, 300, null);
    expect(stops.map((s) => [s.text, s.price, s.from, s.to])).toEqual([
      ["Shadow stop", 98_550, t("13:21"), t("13:50")],
      ["Shadow stop (moved)", 98_575, t("13:35"), t("13:50")],
    ]);
    const open = { ...SHADOW_DAY, trades: [shadowTrade({ status: "open", stop: 98_550, exits: [], result_r: null })] };
    expect(buildShadow(open, ALL, 300, null).stops).toEqual([
      { id: "shadow-s-1-stop", price: 98_550, from: t("13:21"), to: null, text: "Shadow stop" },
    ]);
  });

  it("keeps the trades to the 5 min and 30 s charts, the levels on every chart", () => {
    const higher = buildShadow(SHADOW_DAY, { shadow: true, trades: false }, 3600, null);
    expect(higher.levels).toHaveLength(3);
    expect(higher.marks).toEqual([]);
    expect(higher.stops).toEqual([]);
  });

  it("draws nothing with the Shadow switch off, or before the day is read", () => {
    expect(buildShadow(SHADOW_DAY, { shadow: false, trades: true }, 300, null)).toEqual({ levels: [], marks: [], stops: [] });
    expect(buildShadow(null, ALL, 300, null).levels).toEqual([]);
  });
});
