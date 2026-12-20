import { describe, expect, it } from "vitest";
import { exitsText, levelBadge, nextShadowRead, resultText, resultTone, signalsSummary } from "./shadow";
import { SHADOW_DAY, shadowSignal, shadowTrade } from "./shadow.fixture";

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

  it("sums up the day's levels by status", () => {
    expect(signalsSummary(SHADOW_DAY)).toBe("3 defended levels: 1 new, 1 entered, 1 skipped");
    expect(signalsSummary({ ...SHADOW_DAY, signals: [] })).toBe("No defended level detected this day.");
  });
});
