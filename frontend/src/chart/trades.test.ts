import { describe, expect, it } from "vitest";
import { tradeEvent } from "../lib/fixtures";
import { toTime } from "../lib/messages";
import { barTime, markerTooltips, orderText, stopLines, tradeMarkers } from "./trades";
import { tokens } from "../lib/tokens";

const at = (hhmmss: string) => `2026-12-18T${hhmmss}.000Z`;
const t = (hhmmss: string) => toTime(at(hhmmss));

describe("the bot's trades on a chart (#109)", () => {
  it("puts an event on the bar of the chart's timeframe that holds it, never after the last bar", () => {
    expect(barTime(at("12:03:40"), 300, null)).toBe(t("12:00:00"));
    expect(barTime(at("12:03:40"), 30, null)).toBe(t("12:03:30"));
    expect(barTime(at("12:09:00"), 300, t("12:00:00"))).toBe(t("12:00:00"));
  });

  it("draws the signal square at its close, the entries and exits at their fill price (#153)", () => {
    const markers = tradeMarkers(
      [
        tradeEvent({ kind: "signal", label: "Look to buy", time: at("12:00:00"), price: 45_600 }),
        tradeEvent({ kind: "entry", label: "E1", time: at("12:00:40"), price: 45_626.5 }),
        tradeEvent({ kind: "exit", label: "X1", time: at("12:20:00"), price: 45_710 }),
        tradeEvent({ kind: "exit", label: "Stop", time: at("12:30:00"), price: 45_590 }),
        tradeEvent({ kind: "stop", label: "Stop", time: at("12:00:41"), stops: [{ price: 1, amount: 10 }] }),
      ],
      300,
      null,
    );
    // a long buys (▲ under its price) and exits by selling (▼ over it)
    expect(markers.map((m) => [m.text, m.shape, m.position, m.price, m.color])).toEqual([
      ["Look to buy", "square", "atPriceBottom", 45_600, tokens.entry],
      ["E1", "arrowUp", "atPriceBottom", 45_626.5, tokens.entry],
      ["X1", "arrowDown", "atPriceTop", 45_710, tokens.exit],
      ["Stop", "arrowDown", "atPriceTop", 45_590, tokens.stop],
    ]);
  });

  it("draws a short's entries ▼ over their price and its exits ▲ under it", () => {
    const markers = tradeMarkers(
      [
        tradeEvent({ kind: "signal", side: "sell", label: "Look to sell", price: 45_700 }),
        tradeEvent({ kind: "entry", side: "sell", label: "E1", price: 45_690 }),
        tradeEvent({ kind: "exit", side: "sell", label: "X2", price: 45_600 }),
        tradeEvent({ kind: "exit", side: "sell", label: "Stop", price: 45_760 }),
      ],
      300,
      null,
    );
    expect(markers.map((m) => [m.text, m.shape, m.position, m.price, m.color])).toEqual([
      ["Look to sell", "square", "atPriceTop", 45_700, tokens.entry],
      ["E1", "arrowDown", "atPriceTop", 45_690, tokens.entry],
      ["X2", "arrowUp", "atPriceBottom", 45_600, tokens.exit],
      ["Stop", "arrowUp", "atPriceBottom", 45_760, tokens.stop],
    ]);
  });

  it("points at the fill on the 30 s chart too, not at the candle's low", () => {
    const e1 = tradeEvent({ kind: "entry", label: "E1", time: at("12:03:40"), price: 45_626.5 });
    for (const step of [300, 30]) {
      expect(tradeMarkers([e1], step, null)[0]).toMatchObject({ position: "atPriceBottom", price: 45_626.5 });
    }
  });

  it("falls back to under or over the bar for an event without a price", () => {
    const markers = tradeMarkers(
      [tradeEvent({ kind: "entry", price: null }), tradeEvent({ kind: "exit", label: "X1", price: null })],
      300,
      null,
    );
    expect(markers.map((m) => [m.position, m.price])).toEqual([
      ["belowBar", undefined],
      ["aboveBar", undefined],
    ]);
  });

  it("draws the signals and the trades each under its own switch (owner, 2026-12-18)", () => {
    const events = [
      tradeEvent({ kind: "signal", label: "Look to sell", side: "sell", time: at("12:00:00") }),
      tradeEvent({ kind: "entry", label: "E1", time: at("12:00:40") }),
      tradeEvent({ kind: "exit", label: "X1", time: at("12:20:00") }),
    ];
    const texts = (show: { signals: boolean; trades: boolean }) =>
      tradeMarkers(events, 300, null, show).map((m) => m.text);
    expect(texts({ signals: false, trades: true })).toEqual(["E1", "X1"]);
    expect(texts({ signals: true, trades: false })).toEqual(["Look to sell"]);
    expect(texts({ signals: false, trades: false })).toEqual([]);
  });

  it("says which rule fired in the signal marker's tooltip (#122)", () => {
    const events = [
      tradeEvent({ kind: "signal", side: "sell", label: "Look to sell", reason: "rejected at the call range, positive gamma" }),
      tradeEvent({ kind: "signal", side: "sell", label: "Look to sell", reason: "close inside the call range, positive gamma" }),
      tradeEvent({ kind: "signal", label: "Look to buy", reason: null }),
    ];
    const markers = tradeMarkers(events, 300, null);
    const tips = markerTooltips(events);
    expect(markers.map((m) => (m.id === undefined ? null : tips.get(m.id) ?? null))).toEqual([
      "Look to sell: rejected at the call range, positive gamma",
      "Look to sell: close inside the call range, positive gamma",
      null,
    ]);
  });

  it("names each order's side, amount and fill price in its tooltip (#153)", () => {
    const events = [
      tradeEvent({ kind: "entry", label: "E2", amount: 14_870, price: 45_610 }),
      tradeEvent({ kind: "exit", label: "X1", amount: 2_970, price: 46_100.5 }),
      tradeEvent({ kind: "exit", side: "sell", label: "Stop", amount: 400, price: 45_800 }),
      tradeEvent({ kind: "stop", label: "Stop", stops: [{ price: 45_500, amount: 400 }] }),
    ];
    const markers = tradeMarkers(events, 300, null);
    const tips = markerTooltips(events);
    expect(markers.map((m) => (m.id === undefined ? null : tips.get(m.id) ?? null))).toEqual([
      "E2 · buy 14,870 USD (0.3260 BTC) at 45,610.0",
      "X1 · sell 2,970 USD (0.0644 BTC) at 46,100.5",
      "Stop · buy 400 USD (0.0087 BTC) at 45,800.0",
    ]);
    expect(orderText(tradeEvent({ label: "E1", amount: null, price: 45_610 }))).toBe("E1 · buy at 45,610.0");
    // only the markers the switches draw have one
    expect(markerTooltips(events, { signals: true, trades: false }).size).toBe(0);
  });

  it("draws one stop line per resting price, moving to break-even, ending when flat", () => {
    const stop = (time: string, prices: number[]) =>
      tradeEvent({ kind: "stop", label: "Stop", time: at(time), stops: prices.map((price) => ({ price, amount: 200 })) });
    const lines = stopLines(
      [
        stop("12:00:40", [99_700]),
        stop("12:20:05", [99_700, 100_000]), // exit 1: two slices to break-even
        stop("12:25:00", [100_000]), // exit 2: every stop at break-even
        stop("12:40:00", []), // flat
      ],
      300,
      t("12:45:00"),
    );
    expect(lines).toHaveLength(2);
    expect(lines[0]).toEqual([
      { time: t("12:00:00"), value: 99_700 },
      { time: t("12:20:00"), value: 99_700 },
      { time: t("12:25:00"), value: 100_000 },
      { time: t("12:40:00") },
    ]);
    expect(lines[1]).toEqual([
      { time: t("12:00:00") },
      { time: t("12:20:00"), value: 100_000 },
      { time: t("12:25:00") },
      { time: t("12:40:00") },
    ]);
  });

  it("extends the resting stops to the last bar", () => {
    const lines = stopLines(
      [tradeEvent({ kind: "stop", label: "Stop", time: at("12:00:40"), stops: [{ price: 99_700, amount: 400 }] })],
      300,
      t("12:10:00"),
    );
    expect(lines).toEqual([
      [
        { time: t("12:00:00"), value: 99_700 },
        { time: t("12:10:00"), value: 99_700 },
      ],
    ]);
  });

  it("a test trade's markers have their own colour and a T· label (#227)", () => {
    const events = [
      tradeEvent({ kind: "signal", label: "Look to buy", mode: "test", reason: "close inside" }),
      tradeEvent({ kind: "entry", label: "E1", mode: "test" }),
      tradeEvent({ kind: "entry", label: "E1", trade_id: "2" }),
    ];
    const markers = tradeMarkers(events, 300, null);
    expect(markers.map((m) => [m.text, m.color])).toEqual([
      ["T·Look to buy", tokens.test],
      ["T·E1", tokens.test],
      ["E1", tokens.entry],
    ]);
    const tips = markerTooltips(events);
    expect(tips.get("signal-0")).toBe("Test trade · Look to buy: close inside");
    expect(tips.get("trade-1")?.startsWith("Test trade · E1")).toBe(true);
  });
});
