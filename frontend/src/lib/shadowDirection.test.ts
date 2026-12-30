// The direction shadows (PRD v3.48): "σ defence" and "phase A" beside each live decision, in
// words. Each simulates its own trade on today's rules and never places an order.
import { describe, expect, it } from "vitest";
import { entryLabel } from "../chart/shadow";
import {
  directionRows,
  entryText,
  isDirection,
  liveText,
  sigmaLevel,
  sigmaText,
  verdictText,
} from "./shadow";
import { directionDecision, SHADOW_DAY, shadowTrade } from "./shadow.fixture";

describe("the direction shadows in words (PRD v3.48)", () => {
  it("names the σ level with a true minus, its distance in widths and bp", () => {
    expect(sigmaLevel("-1σ")).toBe("−1σ");
    expect(sigmaLevel("+2σ")).toBe("+2σ");
    expect(sigmaText(directionDecision())).toBe("−1σ · 0.20 width · 4.6 bp");
  });

  it("says why the σ is missing, never a zero", () => {
    const missing = directionDecision({
      sigma_level: null,
      sigma_widths: null,
      sigma_bp: null,
      sigma_missing: "no sigma for the day",
    });
    expect(sigmaText(missing)).toBe("no sigma for the day");
  });

  it("reads each shadow's verdict and the live decision beside it", () => {
    expect(verdictText(directionDecision())).toBe("▲ buy · enter SD-5992000");
    expect(
      verdictText(
        directionDecision({
          side: "sell",
          verdict: "build goes on",
          opens: null,
        }),
      ),
    ).toBe("▼ sell · build goes on");
    expect(
      verdictText(
        directionDecision({
          setup: "phase A",
          side: null,
          verdict: "stand aside",
        }),
      ),
    ).toBe("stand aside");
    expect(liveText(directionDecision())).toBe("nothing");
    expect(
      liveText(
        directionDecision({
          live_action: "look to buy",
          live_rule: "close inside",
          live_trade: 5992000,
        }),
      ),
    ).toBe("look to buy (close inside) · trade 5992000");
    expect(
      liveText(
        directionDecision({
          live_action: "look to buy",
          live_blocked: "kill switch",
        }),
      ),
    ).toBe("look to buy · not opened: kill switch");
  });

  it("puts both shadows of one close in one row, by time", () => {
    const day = {
      ...SHADOW_DAY,
      decisions: [
        directionDecision({
          time: "2026-12-18T13:25:00.000Z",
          setup: "phase A",
          side: null,
          verdict: "stand aside" as const,
        }),
        directionDecision({
          setup: "phase A",
          side: null,
          verdict: "stand aside" as const,
        }),
        directionDecision(),
      ],
    };
    const rows = directionRows(day);
    expect(rows.map((r) => r.time)).toEqual([
      "2026-12-18T13:20:00.000Z",
      "2026-12-18T13:25:00.000Z",
    ]);
    expect(rows[0]?.sigma?.opens).toBe("SD-5992000");
    expect(rows[0]?.phaseA?.verdict).toBe("stand aside");
    expect(rows[1]?.sigma).toBeNull();
  });

  it("labels the trades shadow, with the split by σ band and gamma regime", () => {
    const sd = shadowTrade({
      id: "SD-5992000",
      setup: "sigma defence",
      regime: "negative",
      sigma_level: "-1σ",
      sigma_band: "under 0.5 width",
    });
    expect(isDirection(sd)).toBe(true);
    expect(entryLabel(sd)).toBe("Shadow σD");
    expect(entryText(sd)).toBe(
      "Shadow σ defence · buy 1,000 USD at 98,575.0 · stop 98,550.0 · −1σ, under 0.5 width · negative gamma · today's rules, simulated · not an order",
    );
    const pa = shadowTrade({
      id: "PA-5992000",
      setup: "phase A",
      wyckoff_phase: "A",
      live_trade: 5992000,
    });
    expect(entryLabel(pa)).toBe("Shadow PA");
    expect(entryText(pa)).toBe(
      "Shadow phase A · buy 1,000 USD at 98,575.0 · stop 98,550.0 · phase A · live trade 5992000 from the same decision · today's rules, simulated · not an order",
    );
    expect(entryLabel(shadowTrade())).toBe("Shadow E");
  });
});
