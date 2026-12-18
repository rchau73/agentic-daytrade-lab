import { describe, expect, it } from "vitest";
import type { TapeTrade } from "../schema";
import { BIG_PLAYERS_BTC, filterTape, formatUsdK, summarize, summaryLine, TAPE_MIN_BTC } from "./tape";

const NOW = Date.parse("2026-12-18T14:00:00.000Z");

function print(btc: number, over: Partial<TapeTrade> = {}): TapeTrade {
  const price = 100_000;
  return {
    id: `T${btc}-${over.time ?? ""}-${over.side ?? ""}`,
    time: "2026-12-18T13:59:30.000Z",
    price,
    amount: btc * price,
    amount_btc: btc,
    side: "buy",
    large: btc >= 20,
    block: false,
    ...over,
  };
}

describe("the tapes", () => {
  it("Scenario: the big-player tape", () => {
    // Given trades of 0.4, 2.0 and 7.5 BTC
    const trades = [print(7.5), print(2.0), print(0.4)];
    // Then the >= 5 BTC tape shows only the 7.5 BTC trade
    expect(filterTape(trades, BIG_PLAYERS_BTC).map((t) => t.amount_btc)).toEqual([7.5]);
    // and the >= 1 BTC tape shows 2.0 and 7.5
    expect(filterTape(trades, TAPE_MIN_BTC).map((t) => t.amount_btc)).toEqual([7.5, 2.0]);
  });

  it("sums the last 5 minutes by the server's clock, without block trades", () => {
    const trades = [
      print(7.5),
      print(3, { side: "sell" }),
      print(0.5),
      print(9, { block: true }),
      print(50, { time: "2026-12-18T13:54:59.000Z" }), // more than 5 minutes before NOW
    ];
    const s = summarize(trades, TAPE_MIN_BTC, NOW);
    expect(s).toEqual({ prints: 2, buy: 7.5, sell: 3, net: 4.5 });
    expect(summaryLine(s, TAPE_MIN_BTC)).toBe(
      "Last 5 min ≥ 1 BTC: 2 prints · buy 7.50 · sell 3.00 · net +4.50 BTC",
    );
    expect(summaryLine(summarize([print(6, { side: "sell" })], 5, NOW), 5)).toBe(
      "Last 5 min ≥ 5 BTC: 1 print · buy 0.00 · sell 6.00 · net −6.00 BTC",
    );
  });

  it("shows USD in thousands", () => {
    expect(formatUsdK(750_000)).toBe("750k");
    expect(formatUsdK(1_234_567)).toBe("1,235k");
    expect(formatUsdK(180)).toBe("<1k");
  });
});
