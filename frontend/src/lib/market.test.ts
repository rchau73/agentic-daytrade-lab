import { describe, expect, it } from "vitest";
import type { CandleHistory } from "../schema";
import {
  candle,
  freshness,
  indicator,
  message,
  openTrade,
  openTradeMessage,
  T0,
  tradeEvent,
  tradeEventMessage,
} from "./fixtures";
import { MarketStore } from "./market";
import { toTime } from "./messages";

const NEXT = "2026-12-18T12:05:00.000Z";

function history(): CandleHistory {
  return {
    asset: "BTC",
    tf: "5m",
    candles: [candle({ start: "2026-12-18T11:55:00.000Z", closed: true }), candle()],
    indicators: [indicator({ start: "2026-12-18T11:55:00.000Z" }), indicator()],
  };
}

describe("Scenario: live candles", () => {
  it("a candle message updates the forming 5-minute candle without a reload", () => {
    const store = new MarketStore();
    store.loadHistory(history());
    let changes = 0;
    store.subscribe(() => (changes += 1));
    store.apply(message(candle({ close: 100_040, high: 100_060 })), 0);
    const series = store.get("5m");
    expect(series.bars).toHaveLength(2);
    expect(series.bars.at(-1)?.candle?.close).toBe(100_040);
    expect(series.bars.at(-1)?.indicator?.ema9).toBe(100_010); // kept
    expect(series.reset).toBe(false); // only the last bar is redrawn
    expect(changes).toBe(1);
  });

  it("a new candle is appended and the swing of an older one is set", () => {
    const store = new MarketStore();
    store.loadHistory(history());
    store.apply(message(candle({ start: NEXT })), 0);
    expect(store.get("5m").bars.map((b) => b.time)).toEqual([
      toTime("2026-12-18T11:55:00.000Z"),
      toTime(T0),
      toTime(NEXT),
    ]);
    store.apply(message(indicator({ start: "2026-12-18T11:55:00.000Z", swing: "high" })), 0);
    expect(store.get("5m").bars[0]?.indicator?.swing).toBe("high");
    expect(store.get("5m").reset).toBe(true); // an older bar changed: redraw it all
  });

  it("history loaded after the stream keeps the newer bars", () => {
    const store = new MarketStore();
    store.apply(message(candle({ start: NEXT, close: 1 })), 0);
    store.loadHistory(history());
    const bars = store.get("5m").bars;
    expect(bars).toHaveLength(3);
    expect(bars.at(-1)?.candle?.close).toBe(1);
    expect(store.get("5m").loaded).toBe(true);
  });

  it("keeps each timeframe apart and the data's age", () => {
    const store = new MarketStore();
    store.apply(message(candle({ tf: "30s" })), 0);
    store.apply(freshness({ candles_30s: 3 }), 42);
    expect(store.get("30s").bars).toHaveLength(1);
    expect(store.get("5m").bars).toHaveLength(0);
    expect(store.freshness?.data.candles_30s).toBe(3);
    expect(store.freshness?.receivedAt).toBe(42);
  });
});

describe("the bot's trades (#109)", () => {
  it("keeps the trade events once each, oldest first, and the open trade", () => {
    const store = new MarketStore();
    expect(store.trades.open).toBeUndefined();
    const e2 = tradeEvent({ label: "E2", time: "2026-12-18T12:01:10.000Z" });
    const e1 = tradeEvent();
    store.apply(tradeEventMessage(e2), 0);
    store.apply(tradeEventMessage(e1), 0);
    store.apply(tradeEventMessage(e1), 0); // a reconnect sends it again
    expect(store.trades.events.map((e) => e.label)).toEqual(["E1", "E2"]);
    store.apply(openTradeMessage(openTrade()), 0);
    expect(store.trades.open?.slices).toBe(2);
    const before = store.trades.revision;
    store.apply(openTradeMessage(null), 0);
    expect(store.trades.open).toBeNull();
    expect(store.trades.revision).toBe(before + 1);
  });
});
