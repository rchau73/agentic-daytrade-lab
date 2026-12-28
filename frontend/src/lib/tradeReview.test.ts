import { describe, expect, it } from "vitest";
import type { CandleData, CandleHistory, IndicatorData, TradeEventData, TradeReview } from "../schema";
import { AFTER_S, BEFORE_S, frameStore, reviewAt, reviewOf, reviewTitle, reviewUrl, reviewWindow, type ReviewData } from "./tradeReview";

const s = (iso: string) => Date.parse(iso) / 1000;

function event(kind: TradeEventData["kind"], time: string, label: string, price: number | null = 87_000): TradeEventData {
  return { kind, time, price, side: "buy", label, trade_id: "5994517", amount: 200, stops: [], reason: null, mode: "test" };
}

const REVIEW: TradeReview = {
  asset: "BTC",
  trade_id: "5994517",
  found: true,
  side: "buy",
  mode: "test",
  rule: "close inside",
  reason: "close inside the put range",
  decided_at: "2026-12-27T07:05:00.000Z",
  first_fill: "2026-12-27T07:05:40.000Z",
  last_fill: "2026-12-27T07:12:00.000Z",
  closed_at: "2026-12-27T07:12:01.000Z",
  events: [
    event("signal", "2026-12-27T07:05:00.000Z", "Look to buy"),
    event("entry", "2026-12-27T07:05:40.000Z", "E1"),
    event("exit", "2026-12-27T07:12:00.000Z", "X1"),
  ],
  targets: [
    { time: "2026-12-27T07:06:00.000Z", label: "x1", step: 1, action: "place", price: 87_100, amount: 200, levels: ["X1"], reason: null },
  ],
  days_read: ["2026-12-27"],
  as_of: "2026-12-27T12:00:00.000Z",
  flow_states: [],
  taken_over_at: null,
  taken_over_price: null,
  taken_over_reason: null,
};

function candle(start: string): CandleData {
  return { tf: "5m", start, open: 1, high: 2, low: 0.5, close: 1.5, volume: 1, buy_volume: 0.5, sell_volume: 0.5, closed: true } as CandleData;
}

function history(tf: "5m" | "30s", starts: string[]): CandleHistory {
  return {
    asset: "BTC",
    tf,
    candles: starts.map(candle).map((c) => ({ ...c, tf })),
    indicators: starts.map((start) => ({ tf, start }) as IndicatorData),
  };
}

describe("the review's URL (#321)", () => {
  it("reads a trade and its day from the Overview's query", () => {
    expect(reviewOf("?trade=5994517&date=2026-12-27")).toEqual({ trade: "5994517", day: "2026-12-27" });
    expect(reviewOf(reviewUrl({ trade: "5994544", day: "2026-12-27" }).slice(1))).toEqual({
      trade: "5994544",
      day: "2026-12-27",
    });
  });

  it("is no review without both, or with a malformed one", () => {
    expect(reviewOf("")).toBeNull();
    expect(reviewOf("?trade=5994517")).toBeNull();
    expect(reviewOf("?date=2026-12-27")).toBeNull();
    expect(reviewOf("?trade=../etc&date=2026-12-27")).toBeNull();
    expect(reviewOf("?trade=5994517&date=27/12/2026")).toBeNull();
    expect(reviewOf("?period=1d&unit=btc")).toBeNull();
  });

  it("builds the Overview's URL", () => {
    expect(reviewUrl({ trade: "5994517", day: "2026-12-27" })).toBe("/?trade=5994517&date=2026-12-27");
  });
});

describe("the review's window", () => {
  it("runs from an hour before the first fill to 30 min after the close", () => {
    expect(reviewWindow(REVIEW)).toEqual({
      from: s("2026-12-27T07:05:40Z") - BEFORE_S,
      to: s("2026-12-27T07:12:01Z") + AFTER_S,
    });
  });

  it("falls back to the decision and the last fill", () => {
    const open = { ...REVIEW, first_fill: null, closed_at: null };
    expect(reviewWindow(open)).toEqual({
      from: s("2026-12-27T07:05:00Z") - BEFORE_S,
      to: s("2026-12-27T07:12:00Z") + AFTER_S,
    });
    expect(reviewWindow({ ...REVIEW, first_fill: null, decided_at: null, last_fill: null, closed_at: null, events: [] })).toBeNull();
  });

  it("titles the banner in BRT", () => {
    expect(reviewTitle(REVIEW)).toBe("Reviewing trade 5994517 · 27/12 04:05 BRT");
  });
});

describe("the frame as of a time", () => {
  const data: ReviewData = {
    review: REVIEW,
    window: reviewWindow(REVIEW)!,
    // the 07:00 30 s candles are missing: the gap must stay a gap
    candles: {
      "5m": history("5m", ["2026-12-27T07:00:00Z", "2026-12-27T07:05:00Z", "2026-12-27T07:10:00Z"]),
      "30s": history("30s", ["2026-12-27T07:05:00Z", "2026-12-27T07:06:30Z"]),
    },
    walls: { asset: "BTC", walls: [] },
    profile: null,
  };

  it("keeps only what was known at the time", () => {
    const frame = reviewAt(data, s("2026-12-27T07:06:00Z"));
    expect(frame.candles["5m"].candles.map((c) => c.start)).toEqual(["2026-12-27T07:00:00Z", "2026-12-27T07:05:00Z"]);
    expect(frame.candles["30s"].candles.map((c) => c.start)).toEqual(["2026-12-27T07:05:00Z"]);
    expect(frame.events.map((e) => e.label)).toEqual(["Look to buy", "E1"]);
    expect(frame.targets.map((t) => t.action)).toEqual(["place"]);
    expect(frame.closedAt).toBeNull();
  });

  it("at the window's end holds everything, the gap included", () => {
    const frame = reviewAt(data, data.window.to);
    expect(frame.candles["30s"].candles).toHaveLength(2);
    expect(frame.events).toHaveLength(3);
    expect(frame.closedAt).toBe(s("2026-12-27T07:12:01Z"));
  });

  it("fills a store the charts read as the live one, with nothing invented", () => {
    const store = frameStore(reviewAt(data, data.window.to), "BTC");
    expect(store.get("5m").loaded).toBe(true);
    expect(store.get("30s").bars.map((b) => b.time)).toEqual([s("2026-12-27T07:05:00Z"), s("2026-12-27T07:06:30Z")]);
    expect(store.trades.events.map((e) => e.label)).toEqual(["Look to buy", "E1", "X1"]);
    expect(store.trades.open).toBeNull();
    expect(store.botOrders).toBeNull();
  });
});
