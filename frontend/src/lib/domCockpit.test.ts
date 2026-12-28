// #348: the narrow DOM's 5-minute averages and its level memory (averages.ts, levelMemory.ts).
import { describe, expect, it } from "vitest";
import type { IndicatorData, LevelMemoryData, LevelMemoryEvent } from "../schema";
import { averageLabel, latestAverages, pinnedLabel, placeAverages, type Average } from "./averages";
import { DEFAULT_GROUP, GROUPS } from "./book";
import { detailLine, glyphOf, markLabel, memoryRows, revisitText, whenText } from "./levelMemory";
import type { Bar } from "./market";
import { tokens } from "./tokens";

function bar(time: number, closed: boolean, over: Partial<IndicatorData> = {}): Bar {
  const start = new Date(time * 1000).toISOString();
  return {
    time,
    candle: {
      tf: "5m",
      start,
      open: 1,
      high: 1,
      low: 1,
      close: 1,
      volume: 1,
      buy_volume: 1,
      sell_volume: 0,
      volume_btc: 1,
      closed,
    },
    indicator: {
      tf: "5m",
      start,
      ema9: 48_687.5,
      sma20: 48_813.4,
      sma200: null,
      sma200_needs: 200,
      vwap: 49_013.1,
      vwap_p1: 0,
      vwap_m1: 0,
      vwap_p2: 0,
      vwap_m2: 0,
      rsi14: null,
      delta: 0,
      swing: null,
      ...over,
    },
  };
}

/** A ladder of 40 rows of 5 USD from 48,730 down. */
const PRICES = Array.from({ length: 40 }, (_, i) => 48_730 - 5 * i);

describe("the 5-minute averages on the ladder (#348)", () => {
  it("reads the newest closed 5-minute bar, not the forming one, and skips a warm-up's null", () => {
    const bars = [bar(0, true, { sma20: null }), bar(300, false, { ema9: 1 })];
    const found = latestAverages(bars);
    expect(found.map((a) => [a.name, a.value])).toEqual([
      ["EMA 9", 48_687.5],
      ["VWAP", 49_013.1],
    ]);
    expect(found.map((a) => a.color)).toEqual([tokens.ema9, tokens.vwap]);
    expect(latestAverages([bar(0, false)])).toEqual([]);
  });

  it("Scenario: an average on the ladder: EMA 9 at 48,687.5 with group 5 is on the 48,685 row", () => {
    expect(DEFAULT_GROUP).toBe(5);
    expect(GROUPS).toContain(5);
    const [ema] = latestAverages([bar(0, true)]);
    const placed = placeAverages([ema!], PRICES, 5, 0.5);
    expect(placed.rows.get(48_685)).toEqual([ema]);
    expect(averageLabel(ema!)).toBe("EMA 9 48,687.5 (5 min)");
    expect(ema!.color).toBe("#3FB950");
  });

  it("Scenario: an average off the ladder: VWAP 49,013.1 above the top is pinned with its distance", () => {
    const vwap: Average = { id: "vwap", name: "VWAP", value: 49_013.1, color: tokens.vwap };
    const low: Average = { id: "sma20", name: "SMA 20", value: 48_400, color: tokens.sma20 };
    const placed = placeAverages([vwap, low], PRICES, 5, 0.5);
    expect(placed.rows.size).toBe(0);
    expect(placed.above).toEqual([vwap]);
    expect(placed.below).toEqual([low]);
    expect(pinnedLabel(vwap, "above", 48_630)).toBe("▲ VWAP 49,013.1 +383");
    expect(pinnedLabel(low, "below", 48_630)).toBe("▼ SMA 20 48,400.0 −230");
    expect(pinnedLabel(vwap, "above", null)).toBe("▲ VWAP 49,013.1");
  });
});

function event(over: Partial<LevelMemoryEvent> = {}): LevelMemoryEvent {
  return {
    id: "live:A-1",
    kind: "absorbed",
    source: "live",
    // 23:31 BRT
    time: "2026-12-29T02:31:07.000Z",
    last: "2026-12-29T02:31:07.000Z",
    price: 48_701.5,
    side: "support",
    text: "1.21M USD sold, 540k absorbed, 2.1x the average, bids held",
    revisits: [],
    revisit_count: 0,
    checked_until: "2026-12-29T02:55:00.000Z",
    ...over,
  };
}

function memory(events: LevelMemoryEvent[]): LevelMemoryData {
  return {
    asset: "BTC",
    as_of: "2026-12-29T02:55:10.000Z",
    since: "2026-12-28T00:00:00.000Z",
    live_since: "2026-12-28T20:00:00.000Z",
    candles_until: "2026-12-29T02:55:00.000Z",
    level_usd: 5,
    near_bp: 3,
    away_bp: 12,
    break_bp: 6,
    levels: [{ price: 48_700, events }],
  };
}

describe("the level memory (#348)", () => {
  it("Scenario: a level remembers: the 48,700 row shows ⊠ and its line says revisited once since", () => {
    const revisited = event({ revisits: [{ at: "2026-12-29T02:50:00.000Z", outcome: "held" }], revisit_count: 1 });
    const rows = memoryRows(memory([revisited]), 5, 0.5);
    const events = rows.get(48_700)!;
    expect(glyphOf(events[0]!)).toBe("⊠");
    expect(detailLine(48_700, 0, events, "2026-12-29T02:55:10.000Z")).toBe(
      "48,700: absorbed. 1.21M USD sold, 540k absorbed, 2.1x the average, bids held, 23:31 BRT. Revisited once since: held.",
    );
    expect(markLabel(48_700, 0, events, "2026-12-29T02:55:10.000Z")).toBe("48,700: absorbed, 23:31 BRT. Show the details");
  });

  it("says when a level was never revisited, and when nothing is known yet", () => {
    expect(revisitText(event())).toBe("Not revisited since.");
    expect(revisitText(event({ checked_until: null }))).toBe("No price recorded since: revisits not known yet.");
    const three = event({
      revisit_count: 12,
      revisits: [
        { at: "2026-12-29T02:40:00.000Z", outcome: "held" },
        { at: "2026-12-29T02:45:00.000Z", outcome: "broke" },
        { at: "2026-12-29T02:50:00.000Z", outcome: "testing" },
      ],
    });
    expect(revisitText(three)).toBe("Revisited 12 times since (the last 3): held, broke, testing it now.");
    expect(revisitText(event({ revisit_count: 2, revisits: [three.revisits[0]!, three.revisits[1]!] }))).toBe(
      "Revisited twice since: held, broke.",
    );
  });

  it("puts each event on its grouping's row, newest first, a defended level before its signs", () => {
    const old = event({ id: "pull", kind: "pulled", time: "2026-12-28T02:00:00.000Z", text: "6.0 BTC pulled from the bids" });
    const defended = event({ id: "j", kind: "defended", side: "resistance", time: "2026-12-29T02:40:00.000Z" });
    const sign = event({ id: "j:a", kind: "delta turned", time: "2026-12-29T02:40:00.000Z" });
    const rows = memoryRows(memory([old, sign, defended]), 5, 0.5);
    expect(rows.get(48_700)!.map((e) => e.id)).toEqual(["j", "j:a", "pull"]);
    expect(glyphOf(defended)).toBe("R");
    // at group 10 the 48,701.5 event is on the 48,700 row too; at 1, on 48,701
    expect([...memoryRows(memory([old]), 10, 0.5).keys()]).toEqual([48_700]);
    expect([...memoryRows(memory([old]), 1, 0.5).keys()]).toEqual([48_701]);
    // yesterday (BRT) gets its date
    expect(whenText(old.time, "2026-12-29T02:55:10.000Z")).toBe("27/12 23:00 BRT");
    const line = detailLine(48_700, 0, rows.get(48_700)!, "2026-12-29T02:55:10.000Z");
    expect(line).toContain("Earlier here: ↺ delta turned 23:40 BRT, ⇣ pulled 27/12 23:00 BRT.");
  });

  it("has no rows without data", () => {
    expect(memoryRows(null, 5, 0.5).size).toBe(0);
  });
});
