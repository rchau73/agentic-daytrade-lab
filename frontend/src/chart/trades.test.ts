import { describe, expect, it } from "vitest";
import { tradeEvent } from "../lib/fixtures";
import { toTime } from "../lib/messages";
import { barTime, signalTooltips, stopLines, tradeMarkers } from "./trades";
import { tokens } from "../lib/tokens";

const at = (hhmmss: string) => `2026-12-18T${hhmmss}.000Z`;
const t = (hhmmss: string) => toTime(at(hhmmss));

describe("the bot's trades on a chart (#109)", () => {
  it("puts an event on the bar of the chart's timeframe that holds it, never after the last bar", () => {
    expect(barTime(at("12:03:40"), 300, null)).toBe(t("12:00:00"));
    expect(barTime(at("12:03:40"), 30, null)).toBe(t("12:03:30"));
    expect(barTime(at("12:09:00"), 300, t("12:00:00"))).toBe(t("12:00:00"));
  });

  it("draws the signal square, the entries under the bar and the exits over it", () => {
    const markers = tradeMarkers(
      [
        tradeEvent({ kind: "signal", label: "Look to buy", time: at("12:00:00") }),
        tradeEvent({ kind: "entry", label: "E1", time: at("12:00:40") }),
        tradeEvent({ kind: "exit", label: "X1", time: at("12:20:00") }),
        tradeEvent({ kind: "exit", label: "Stop", time: at("12:30:00") }),
        tradeEvent({ kind: "stop", label: "Stop", time: at("12:00:41"), stops: [{ price: 1, amount: 10 }] }),
      ],
      300,
      null,
    );
    expect(markers.map((m) => [m.text, m.shape, m.position, m.color])).toEqual([
      ["Look to buy", "square", "belowBar", tokens.entry],
      ["E1", "arrowUp", "belowBar", tokens.entry],
      ["X1", "arrowDown", "aboveBar", tokens.exit],
      ["Stop", "arrowDown", "aboveBar", tokens.stop],
    ]);
    const sell = tradeMarkers([tradeEvent({ kind: "signal", side: "sell", label: "Look to sell" })], 300, null);
    expect(sell[0]?.position).toBe("aboveBar");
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
      tradeEvent({ kind: "entry", label: "E1", reason: null }),
      tradeEvent({ kind: "signal", side: "sell", label: "Look to sell", reason: "close inside the call range, positive gamma" }),
      tradeEvent({ kind: "signal", label: "Look to buy", reason: null }),
    ];
    const markers = tradeMarkers(events, 300, null);
    const tips = signalTooltips(events);
    expect(markers.map((m) => (m.id === undefined ? null : tips.get(m.id) ?? null))).toEqual([
      "Look to sell: rejected at the call range, positive gamma",
      null,
      "Look to sell: close inside the call range, positive gamma",
      null,
    ]);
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
});
