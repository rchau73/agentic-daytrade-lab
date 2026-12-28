import { describe, expect, it } from "vitest";
import { edgeText, entryText, exitsText, levelBadge, levelTooltip, nextShadowRead, resultText, resultTone, signalsSummary } from "./shadow";
import { SHADOW_DAY, shadowSignal, shadowTrade, sweepSignal } from "./shadow.fixture";

describe("the shadow day in words (#179)", () => {
  it("reads a few seconds after each 30 s close, so a level shows within one candle", () => {
    const close = Date.UTC(2026, 11, 18, 14, 0, 30);
    expect(nextShadowRead(close)).toBe(3_000);
    expect(nextShadowRead(close + 3_000)).toBe(30_000);
    expect(nextShadowRead(close + 10_000)).toBe(23_000);
    expect(nextShadowRead(close - 1)).toBe(3_001);
  });

  it("badges a level with its side, price, score and status", () => {
    expect(levelBadge(shadowSignal({ level: 46_520, score: 73.6, status: "new" }))).toBe("S 46,520 · 74 · new");
    expect(levelBadge(shadowSignal({ kind: "resistance", level: 46_520.5, status: "expired" }))).toBe(
      "R 46,520.5 · 74 · expired",
    );
  });

  it("gives a closed trade's result in R and BTC, an open one none", () => {
    expect(resultText(shadowTrade())).toBe("+1.50 R · +0.000012 BTC");
    expect(resultTone(shadowTrade({ result_r: -1, result_btc: -0.00001 }))).toBe("loss");
    expect(resultText(shadowTrade({ status: "open", result_r: null }))).toBe("open");
    expect(exitsText(shadowTrade())).toBe("partial 50 % at 98,625.0 (+2.00 R) · break-even 50 % at 98,600.0 (+1.00 R)");
  });

  it("names the flow exits on the live trade (#248) and never an order", () => {
    const t = shadowTrade({ setup: "flow exit", target: 47_642, amount_usd: 50_000, entry: 47_000 });
    const text = entryText(t);
    expect(text).toContain("Shadow flow exits");
    expect(text).toContain("the last target follows the flow (now 47,642.0)");
    expect(text).toContain("a reversal closes every slice and the runner · not an order");
  });

  it("names the edge first exit beside the live one (PRD v3.43), in BRT, and never an order", () => {
    const resting = shadowTrade({
      setup: "edge first exit", side: "sell", status: "open", live_trade: 5994751, amount_usd: 50_000, entry: 48_639.4,
      first_exit: 48_354.5, first_exit_levels: ["EDGE"], live_first_exit: 48_144, exits: [],
    });
    expect(entryText(resting)).toBe(
      "Shadow edge first exit · live trade 5994751's sell slices, 50,000 USD at 48,639.4 · first exit rests at 48,354.5, the range edge (live: 48,144.0) · stops at full risk · then today's exits · not an order",
    );
    const filled = shadowTrade({
      ...resting, first_exit: null, first_exit_at: "2026-12-28T00:10:30Z", first_exit_fill: 48_354.5,
      break_even_at: "2026-12-28T00:10:30Z",
    });
    expect(edgeText(filled)).toBe("first exit filled at 48,354.5 21:10 BRT (live: 48,144.0) · stops at break-even since 21:10 BRT");
  });

  it("sums up the day's levels by status", () => {
    expect(signalsSummary(SHADOW_DAY)).toBe("3 defended levels: 1 new, 1 entered, 1 skipped");
    expect(signalsSummary({ ...SHADOW_DAY, signals: [] })).toBe("No defended level detected this day.");
  });

  it("badges a sweep reclaim (#204) with its own glyph and word, long and short", () => {
    expect(levelBadge(sweepSignal())).toBe("⤴ sweep 98,540 · 60 · entered");
    expect(levelBadge(sweepSignal({ kind: "resistance", side: "sell", status: "new" }))).toBe("⤵ sweep 98,540 · 60 · new");
    expect(levelTooltip(sweepSignal()).split("\n")[0]).toBe("Shadow · Sweep below 98,540 reclaimed · score 60 · entered");
  });

  it("counts the sweeps apart from the defended levels", () => {
    const day = { ...SHADOW_DAY, signals: [...SHADOW_DAY.signals, sweepSignal(), sweepSignal({ id: "W-2", status: "expired" })] };
    expect(signalsSummary(day)).toBe("3 defended levels: 1 new, 1 entered, 1 skipped · 2 sweeps: 1 entered, 1 expired");
    expect(signalsSummary({ ...SHADOW_DAY, signals: [sweepSignal()] })).toBe("1 sweep: 1 entered");
  });
});
