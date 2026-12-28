// #347: the status strip's chips, in words: the Data chip never hides a stale feed, the Day P&L
// chip says how far the target or the drawdown is, the Gamma chip follows the walls the charts
// draw, the trade chip is one line.
import { describe, expect, it } from "vitest";
import type { FreshnessMessage, RegimeData } from "../schema";
import { dayMeter, REGIME_WAITING } from "./account";
import { accountData, freshness, openTrade, walls } from "./fixtures";
import type { Freshness, Link } from "./market";
import { streamView } from "./status";
import { balanceChip, dataChip, gammaChip, pnlChip, tradeChip } from "./strip";

const OPEN: Link = { state: "open", attempt: 0, retryAt: null, lostAt: null, refused: null };
const fresh = (over: Parameters<typeof freshness>[0] = {}): Freshness => {
  const m = freshness(over) as FreshnessMessage;
  return { data: m.data, ts: m.ts, receivedAt: 0 };
};

describe("the Data chip (C10)", () => {
  it("all fresh: says so with the oldest feed's age", () => {
    const chip = dataChip(streamView(OPEN, fresh({ candles_30s: 12, walls: 30, flow: 0.4 }), 0));
    expect(chip).toMatchObject({ state: "ok", text: "All fresh · oldest 30 s" });
  });

  it("Scenario: a stale feed is never hidden: it turns red and names the feed", () => {
    // the walls past their C10 limit (2 min): 3 min old
    const chip = dataChip(streamView(OPEN, fresh({ walls: 180 }), 0));
    expect(chip).toMatchObject({ state: "stale", text: "Walls 3 min" });
    expect(chip.label).toContain("Walls 3 min (stale)");
  });

  it("names the worst feed first and counts the others", () => {
    const chip = dataChip(streamView(OPEN, fresh({ walls: 180, flow: 5 }), 0));
    expect(chip.state).toBe("stale");
    expect(chip.text).toBe("Walls 3 min · +1");
    expect(dataChip(streamView(OPEN, fresh({ walls: null }), 0)).text).toBe("Walls never");
  });

  it("amber while the stream is lost, even within the limits", () => {
    const chip = dataChip(streamView(OPEN, fresh({ stream: "reconnecting" }), 0));
    expect(chip.state).toBe("warn");
    expect(chip.text).toMatch(/^Walls 30 s · \+2$/);
  });
});

describe("the Day P&L chip", () => {
  const btc = (v: number) => accountData({ day_pnl_btc: v, day_pnl_pct: (v / 1.62726477) * 100 });
  it("a gain: % of the target", () => {
    expect(pnlChip(dayMeter(btc(0.00341)))).toEqual({ btc: "+0.00341 BTC", progress: "20 % of target" });
  });
  it("a loss: % of the drawdown, amber from 75 %", () => {
    expect(pnlChip(dayMeter(btc(-0.002))).progress).toBe("24 % of drawdown");
    expect(pnlChip(dayMeter(btc(-0.0061023))).progress).toBe("⚠ 75 % of drawdown");
    expect(pnlChip(dayMeter(accountData({ day_pnl_btc: -0.00813632, day_pnl_pct: -0.5, day_limit_reached: true }))).progress).toBe(
      "Drawdown reached",
    );
  });
  it("unavailable without the books", () => {
    expect(pnlChip(dayMeter(null))).toEqual({ btc: "–", progress: "–" });
  });
});

describe("the Balance chip", () => {
  it("USD, and ½ size on a quiet day", () => {
    expect(balanceChip(accountData())).toEqual({ text: "22,979 USD", connected: true });
    expect(balanceChip(accountData({ size_factor: 0.5, size_reason: "weekend" })).text).toBe("22,979 USD · ½ size");
  });
  it("not connected, or nothing yet", () => {
    expect(balanceChip(accountData({ connected: false }))).toEqual({ text: "Not connected", connected: false });
    expect(balanceChip(null).text).toBe("–");
  });
});

describe("the Gamma chip", () => {
  const known: RegimeData = {
    regime: "negative",
    flip: 99_100,
    spot: 98_620,
    distance: -480,
    distance_pct: -0.48,
    computed_at: "2026-12-18T14:00:00.000Z",
    expiry: null,
    reason: null,
  };
  const noWalls: RegimeData = { ...known, regime: null, flip: null, reason: "No walls yet: the first walls are computed at the next full minute" };

  it("#347: never 'Unknown · No walls yet' while the charts draw walls", () => {
    // the account stream's regime said no walls (or never came), the market stream drew them
    for (const regime of [noWalls, null]) {
      expect(gammaChip(regime, walls({ regime: "positive", flip: 42_000 }))).toEqual({
        tone: "positive",
        label: "▲ Positive",
        flip: "flip 42,000",
        reason: null,
      });
    }
  });

  it("the account's regime when the charts have no walls", () => {
    expect(gammaChip(known, null)).toMatchObject({ tone: "negative", label: "▼ Negative", flip: "flip 99,100" });
    expect(gammaChip(known, walls({ put: [], call: [], regime: null }))).toMatchObject({ tone: "negative" });
  });

  it("unknown says why: no walls, or no regime message yet", () => {
    expect(gammaChip(noWalls, null)).toMatchObject({ tone: "unknown", reason: noWalls.reason });
    expect(gammaChip(null, null)).toMatchObject({ tone: "unknown", reason: REGIME_WAITING });
  });
});

describe("the bot trade chip", () => {
  it("side, slices, average and the move in bp at the last price", () => {
    const short = openTrade({ side: "sell", slices: 2, max_slices: 5, average_entry: 46_455.5, open: 400 });
    expect(tradeChip(short, 46_400)).toEqual({ tone: "short", text: "Short 2/5 · avg 46,455.5 · +11.9 bp" });
    expect(tradeChip(short, null).text).toBe("Short 2/5 · avg 46,455.5");
  });
  it("flat, or still loading the journal", () => {
    expect(tradeChip(null, 1)).toEqual({ tone: "flat", text: "Flat" });
    expect(tradeChip(undefined, 1).tone).toBe("loading");
  });
});
