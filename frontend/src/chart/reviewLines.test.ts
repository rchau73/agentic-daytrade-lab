import { describe, expect, it } from "vitest";
import type { TradeEventData, TradeTargetChange } from "../schema";
import { reviewStopLines, stepPoints, targetLines } from "./reviewLines";

const s = (iso: string) => Date.parse(iso) / 1000;
const T = (hhmmss: string) => `2026-12-27T${hhmmss}.000Z`;

function change(time: string, action: TradeTargetChange["action"], price: number | null, amount: number | null = 200, label = "adl-r-1-x1", step: number | null = 1): TradeTargetChange {
  return { time: T(time), label, step, action, price, amount, levels: action === "fill" ? [] : ["X2"], reason: null };
}

function stop(time: string, prices: number[]): TradeEventData {
  return {
    kind: "stop",
    time: T(time),
    price: prices[0] ?? null,
    side: "buy",
    label: "Stop",
    trade_id: "5994544",
    amount: null,
    stops: prices.map((price) => ({ price, amount: 100 })),
    reason: null,
    mode: "counted",
  };
}

describe("a step line's points (#321)", () => {
  it("runs to where it ended and never bridges a gap", () => {
    expect(
      stepPoints(
        [
          [0, 10],
          [30, 11],
          [60, null],
          [150, 12],
        ],
        30,
        240,
      ),
    ).toEqual([
      { time: 0, value: 10 },
      { time: 30, value: 11 },
      { time: 60, value: 11 },
      { time: 90 },
      { time: 150, value: 12 },
      { time: 240, value: 12 },
    ]);
  });

  it("draws nothing for a price that never rested", () => {
    expect(stepPoints([[0, null]], 30, 60)).toEqual([]);
  });
});

describe("the targets over time", () => {
  it("places, moves, then ends at the fill that takes all of it", () => {
    const lines = targetLines(
      [change("09:21:00", "place", 87_500), change("09:22:10", "move", 87_520), change("09:24:00", "fill", 87_520)],
      30,
      s("2026-12-27T09:50:00Z"),
      s("2026-12-27T09:25:01Z"),
    );
    expect(lines).toHaveLength(1);
    expect(lines[0]?.title).toBe("X1 · X2 SMA 20");
    expect(lines[0]?.points).toEqual([
      { time: s("2026-12-27T09:21:00Z"), value: 87_500 },
      { time: s("2026-12-27T09:22:00Z"), value: 87_520 },
      { time: s("2026-12-27T09:24:00Z"), value: 87_520 },
    ]);
  });

  it("a partial fill keeps the rest resting until the trade closes", () => {
    const lines = targetLines(
      [change("09:21:00", "place", 87_500), change("09:22:00", "fill", 87_500, 100)],
      30,
      s("2026-12-27T09:50:00Z"),
      s("2026-12-27T09:25:01Z"),
    );
    expect(lines[0]?.points.at(-1)).toEqual({ time: s("2026-12-27T09:25:00Z"), value: 87_500 });
  });

  it("a cancel ends it; a skip changes nothing; one line per step", () => {
    const lines = targetLines(
      [
        change("09:21:00", "place", 87_500),
        change("09:21:30", "skip", 87_600),
        change("09:23:00", "cancel", null),
        change("09:21:00", "place", 87_700, 200, "adl-r-1-x2", 2),
      ],
      30,
      s("2026-12-27T09:30:00Z"),
      null,
    );
    expect(lines.map((l) => l.title)).toEqual(["X1 · X2 SMA 20", "X2 · X2 SMA 20"]);
    expect(lines[0]?.points).toEqual([
      { time: s("2026-12-27T09:21:00Z"), value: 87_500 },
      { time: s("2026-12-27T09:23:00Z"), value: 87_500 },
    ]);
    // still resting, no close yet: to the chart's last bar
    expect(lines[1]?.points.at(-1)).toEqual({ time: s("2026-12-27T09:30:00Z"), value: 87_700 });
  });

  it("on the 5 min chart several changes in one bar keep the bar's last price", () => {
    const lines = targetLines(
      [change("09:21:00", "place", 87_500), change("09:22:00", "move", 87_520), change("09:31:00", "fill", 87_520)],
      300,
      s("2026-12-27T10:00:00Z"),
      null,
    );
    expect(lines[0]?.points).toEqual([
      { time: s("2026-12-27T09:20:00Z"), value: 87_520 },
      { time: s("2026-12-27T09:30:00Z"), value: 87_520 },
    ]);
  });
});

describe("the stops over time", () => {
  it("one line per slot, each running to where its stop ended", () => {
    const lines = reviewStopLines(
      [stop("09:20:30", [87_200]), stop("09:22:00", [87_200, 87_400]), stop("09:24:00", [87_400]), stop("09:25:00", [])],
      30,
      s("2026-12-27T09:50:00Z"),
      s("2026-12-27T09:25:01Z"),
    );
    expect(lines).toHaveLength(2);
    expect(lines[0]).toEqual([
      { time: s("2026-12-27T09:20:30Z"), value: 87_200 },
      { time: s("2026-12-27T09:24:00Z"), value: 87_400 },
      { time: s("2026-12-27T09:25:00Z"), value: 87_400 },
    ]);
    expect(lines[1]).toEqual([
      { time: s("2026-12-27T09:22:00Z"), value: 87_400 },
      { time: s("2026-12-27T09:24:00Z"), value: 87_400 },
    ]);
  });
});
