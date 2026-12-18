import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import { aggregate } from "./prints";
import {
  BIG_PLAYERS_BTC,
  BIG_ROWS,
  flashClass,
  formatBtc,
  formatRange,
  formatUsdK,
  isFresh,
  SMALL_ROWS,
  summarize,
  summaryLine,
  TAPE_MIN_BTC,
  tapeRows,
} from "./tape";

const NOW = Date.parse("2026-12-18T14:00:00.000Z");

let nextId = 0;
function fill(btc: number, over: Partial<TapeTrade> = {}): TapeTrade {
  nextId += 1;
  const price = over.price ?? 100_000;
  return {
    id: `T${nextId}`,
    seq: nextId,
    time: `2026-12-18T13:59:30.${String(nextId % 1000).padStart(3, "0")}Z`,
    price,
    amount: btc * price,
    amount_btc: btc,
    side: "buy",
    large: btc >= 20,
    block: false,
    ...over,
  };
}

/** 7 buy fills of one millisecond: 0.3 BTC from 44,250.0 to 44,253.5, sent out of order. */
function sweep(): TapeTrade[] {
  const time = "2026-12-18T13:59:40.123Z";
  const levels: [number, number][] = [
    [44_250.0, 0.03],
    [44_250.5, 0.05],
    [44_251.0, 0.04],
    [44_251.5, 0.06],
    [44_252.0, 0.04],
    [44_253.0, 0.05],
    [44_253.5, 0.03],
  ];
  const fills = levels.map(([price, btc], i) => fill(btc, { price, time, seq: 900 + i, id: `S${i}` }));
  return [...fills.slice(3), ...fills.slice(0, 3)];
}

describe("the tapes", () => {
  it("Scenario: one sweep is one print", () => {
    // Given 7 buy fills at the same millisecond, 0.3 BTC in total, from 44,250.0 to 44,253.5
    const rows = tapeRows(aggregate(sweep()), TAPE_MIN_BTC, true);
    // Then the tape shows one buy row of 0.3 BTC, 44,250.0→44,253.5, ×7
    expect(rows).toHaveLength(1);
    const [row] = rows;
    expect(row?.side).toBe("buy");
    expect(formatBtc(row?.btc ?? 0)).toBe("0.30");
    expect(formatRange(row?.first ?? 0, row?.last ?? 0)).toBe("44,250.0→44,253.5");
    expect(row?.fills).toHaveLength(7);
  });

  it("keeps a sell of the same millisecond, and a block, apart from the sweep", () => {
    const time = "2026-12-18T13:59:40.123Z";
    const prints = aggregate([...sweep(), fill(0.2, { time, side: "sell" }), fill(0.5, { time, block: true })]);
    expect(prints.map((p) => [p.side, p.block, p.fills.length])).toEqual(
      expect.arrayContaining([
        ["buy", false, 7],
        ["sell", false, 1],
        ["buy", true, 1],
      ]),
    );
    expect(prints).toHaveLength(3);
  });

  it("aggregation off: one row per fill, newest first, filtered by the fill's size", () => {
    const rows = tapeRows(aggregate(sweep()), 0.05, false);
    expect(rows.map((r) => r.btc)).toEqual([0.05, 0.06, 0.05]);
    expect(rows.map((r) => r.first)).toEqual([44_253.0, 44_251.5, 44_250.5]);
    expect(rows.every((r) => r.fills.length === 1)).toBe(true);
    // the same row object frame after frame, so the memoised row is not redrawn
    const prints = aggregate(sweep());
    expect(tapeRows(prints, 0.05, false)[0]).toBe(tapeRows(prints, 0.05, false)[0]);
  });

  it("the filter applies to the aggregated size", () => {
    const time = "2026-12-18T13:59:41.000Z";
    const prints = aggregate(Array.from({ length: 7 }, () => fill(0.2, { time, side: "sell" })));
    // 7 fills of 0.2 BTC: one sell order of 1.4 BTC, on the >= 1 BTC tape
    const big = tapeRows(prints, BIG_PLAYERS_BTC, true);
    expect(big.map((r) => [r.side, r.fills.length])).toEqual([["sell", 7]]);
    expect(big[0]?.btc).toBeCloseTo(1.4, 9);
    expect(summaryLine(summarize(prints, 1, NOW), 1)).toBe(
      "Last 5 min ≥ 1 BTC: 1 print · buy 0.00 · sell 1.40 · net −1.40 BTC",
    );
    // with aggregation off, no single fill reaches 1 BTC
    expect(tapeRows(prints, BIG_PLAYERS_BTC, false)).toEqual([]);
    expect(summarize(prints, 1, NOW, false).prints).toBe(0);
  });

  it("Scenario: the tapes fill their space", () => {
    // Given 4 trades above the big filter
    const prints = aggregate([fill(1.5), fill(2), fill(3), fill(8), fill(0.4)]);
    // Then the big tape shows 4 rows in a box sized for 15 (and the other tape's for 30)
    expect(tapeRows(prints, BIG_PLAYERS_BTC, true)).toHaveLength(4);
    expect(BIG_ROWS).toBe(15);
    expect(SMALL_ROWS).toBe(30);
  });

  it("Scenario: the big-player tape", () => {
    // Given trades of 0.4, 2.0 and 7.5 BTC
    const prints = aggregate([fill(0.4), fill(2.0), fill(7.5)]);
    // Then a >= 5 BTC tape shows only the 7.5 BTC trade and a >= 1 BTC tape shows 2.0 and 7.5
    expect(tapeRows(prints, 5, true).map((t) => t.btc)).toEqual([7.5]);
    expect(tapeRows(prints, 1, true).map((t) => t.btc)).toEqual([7.5, 2.0]);
  });

  it("sums the last 5 minutes by the server's clock, without block trades", () => {
    const prints = aggregate([
      fill(7.5),
      fill(3, { side: "sell" }),
      fill(0.5),
      fill(9, { block: true }),
      fill(50, { time: "2026-12-18T13:54:59.000Z" }), // more than 5 minutes before NOW
    ]);
    const s = summarize(prints, 1, NOW);
    expect(s).toEqual({ prints: 2, buy: 7.5, sell: 3, net: 4.5 });
    expect(summaryLine(s, 1)).toBe("Last 5 min ≥ 1 BTC: 2 prints · buy 7.50 · sell 3.00 · net +4.50 BTC");
  });

  it("shows USD in thousands, and one price or a sweep's range", () => {
    expect(formatUsdK(750_000)).toBe("750k");
    expect(formatUsdK(1_234_567)).toBe("1,235k");
    expect(formatUsdK(180)).toBe("<1k");
    expect(formatRange(98_620, 98_620)).toBe("98,620.0");
  });
});

describe("a new row's flash (#113)", () => {
  it("flashes a row that just arrived, by the server's clock", () => {
    expect(isFresh(NOW - 1000, NOW)).toBe(true);
    expect(isFresh(NOW - 3000, NOW)).toBe(false); // the welcome's old prints
    expect(flashClass(false, true)).toBe("row-flash");
    expect(flashClass(false, false)).toBe("");
  });

  it("reduced motion: no flash", () => {
    expect(flashClass(true, true)).toBe("");
  });
});
