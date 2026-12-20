// The Performance page's words and series (#155), on the server's own answers
// (performance.fixture.json: tests/test_monitor_performance.py checks it is what the server
// sends): snapshots every minute for 3 days up to 2026-12-22 21:00 UTC, books from 2026-12-18,
// and trade 5992083 of 2026-12-18.
import { describe, expect, it } from "vitest";
import type { PerformanceData } from "../schema";
import {
  bucketWords,
  chartLabel,
  choiceFrom,
  choiceUrl,
  emptyState,
  feesTile,
  formatCoin,
  formatPnl,
  lineStart,
  lineWindow,
  periodTiles,
  progress,
  series,
  staleState,
  tradeFees,
  tradeLine,
  tradeMarkers,
  tradesAt,
} from "./performance";
import fixture from "./performance.fixture.json";

const EIGHT = fixture["8h"] as PerformanceData;
const EIGHT_USD = fixture["8h_usd"] as PerformanceData;
const ALL = fixture.all as PerformanceData;

describe("Scenario: the period switch", () => {
  it("8h shows the last 8 hours", () => {
    expect(lineWindow(EIGHT)).toBe("22/12 10:00 to 22/12 18:00 BRT");
    const lines = series(EIGHT);
    expect(lines.pnl[0]).toEqual({ time: Date.UTC(2026, 11, 22, 13) / 1000, value: 0 });
    expect(lines.pnl.at(-1)!.time - lines.pnl[0]!.time).toBe(8 * 3600);
    expect(bucketWords(EIGHT.bucket_s)).toBe("one point per 2 min");
  });

  it("the tile shows that period's P&L in BTC and USD", () => {
    const [pnl] = periodTiles(EIGHT);
    expect(pnl!.label).toBe("P&L · the last 8 hours");
    expect(pnl!.value).toBe("+0.00001060 BTC");
    expect(pnl!.detail).toBe("+0.82 USD · +0.11 % of B"); // % of B in BTC (#168): 0.0000106 of 0.01006385
    expect(pnl!.tone).toBe("gain");
  });
});

describe("Scenario: from the start", () => {
  it("All starts at the first book row (2026-12-18) at 0", () => {
    expect(ALL.points[0]!.pnl).toBe(0);
    expect(lineStart(ALL)).toBe("Starts at 0 on 17/12 21:00 BRT, the book of 2026-12-18 (UTC)");
    expect(series(ALL).pnl[0]!.time).toBe(Date.UTC(2026, 11, 18) / 1000);
  });

  it("puts trade 5992083 on the line as a loss marker with its tooltip", () => {
    const [marker] = tradeMarkers(ALL);
    expect(marker).toEqual({
      time: Date.UTC(2026, 11, 19) / 1000,
      position: "belowBar",
      shape: "arrowDown",
      tone: "loss",
      text: "−57.73", // net of fees (#215)
      id: "5992083",
    });
    const [trade] = tradesAt(ALL, marker!.time);
    expect(tradeLine(trade!)).toBe(
      "Trade 5992083 · ▲ Long · closed 18/12 17:40:10 BRT · −57.73 USD (−0.00126936 BTC · −0.14 % of B)",
    );
    // the gross and the fees in the tooltip: estimated, the fixture's fills carry no fee
    expect(tradeFees(trade!)).toBe(
      "Net of fees: gross −43.06 USD, fees −14.67 USD (estimated: taker 0.05 % of each fill, the exchange's fee was not journaled)",
    );
    expect(tradesAt(ALL, marker!.time + 60)).toEqual([]);
  });

  it("counts the trades and the win rate", () => {
    const [, trades, drawdown] = periodTiles(ALL);
    expect(trades!.value).toBe("1 trade");
    expect(trades!.detail).toBe("0 % won · 0 won, 1 lost");
    expect(drawdown!.value).toBe("−0.00000501 BTC");
    expect(drawdown!.detail).toBe("−0.43 USD");
    expect(drawdown!.tone).toBe("loss");
  });
});

describe("the unit switch", () => {
  it("the line is in the unit asked for; the tiles keep both", () => {
    expect(series(EIGHT_USD).pnl.at(-1)!.value).toBe(8.2e-1);
    expect(series(EIGHT).pnl.at(-1)!.value).toBe(1.06e-5);
    expect(formatPnl(0.82, "usd")).toBe("+0.82 USD");
    expect(formatPnl(1.06e-5, "btc")).toBe("+0.00001060 BTC");
    expect(periodTiles(EIGHT_USD)).toEqual(periodTiles(EIGHT));
    expect(chartLabel(EIGHT_USD)).toContain("Accumulated P&L in USD over the last 8 hours");
    expect(chartLabel(EIGHT)).toContain("Accumulated P&L in BTC");
  });

  it("reads and writes the choice in the URL", () => {
    expect(choiceFrom("")).toEqual({ period: "1d", unit: "btc" });
    expect(choiceFrom("?period=8h&unit=usd")).toEqual({ period: "8h", unit: "usd" });
    expect(choiceFrom("?period=5h&unit=eur")).toEqual({ period: "1d", unit: "btc" });
    expect(choiceUrl("1d", "btc")).toBe("/performance");
    expect(choiceUrl("all", "usd")).toBe("/performance?period=all&unit=usd");
  });
});

describe("today and this week against the limits", () => {
  it("shows the P&L in BTC first (#168), the share of the target and the distances in BTC", () => {
    const today = progress(EIGHT.tiles.today, "day");
    expect(today.label).toBe("Today · target +1 %, drawdown −0.5 % of B");
    expect(today.value).toBe("+0.00001871 BTC · +0.19 % of B · ≈ +0.84 USD");
    expect(today.state).toBe("19 % of the daily target");
    expect(today.distances).toBe("0.00008184 BTC to the target · 0.00006898 BTC to the drawdown");
    expect(today.tone).toBe("gain");
    const week = progress(EIGHT.tiles.week, "week");
    expect(week.label).toBe("This week · goal +3 %, drawdown −1.5 % of B");
    expect(week.state).toBe("18 % of the weekly goal");
  });

  it("warns from 75 % of the drawdown and at the limit", () => {
    const base = EIGHT.tiles.today;
    const losing = { ...base, pnl_usd: -1.8, of_target_pct: null, of_drawdown_pct: 79.6 };
    expect(progress(losing, "day").state).toBe("⚠ 80 % of the daily drawdown");
    expect(progress(losing, "day").warn).toBe(true);
    expect(progress({ ...losing, limit_reached: true }, "day").state).toBe("Daily loss limit reached");
    expect(progress({ ...base, pnl_btc: null }, "day").value).toBe("–");
  });
});

describe("the states", () => {
  it("empty history", () => {
    const none: PerformanceData = {
      ...EIGHT,
      points: [],
      trades: [],
      books_found: false,
      snapshots_found: false,
      first_book: null,
      first_snapshot: null,
      last_snapshot: null,
      age_s: null,
    };
    expect(emptyState(none)).toMatch(/^No history yet: the books service writes the day's book at 21:00 BRT \(00:00 UTC\)/);
    expect(emptyState({ ...EIGHT, points: [] })).toBe(
      "No equity reading in the last 8 hours. The last snapshot is from 22/12 18:00 BRT. Pick a longer period.",
    );
    expect(emptyState(EIGHT)).toBeNull();
  });

  it("stale data shows its age", () => {
    expect(staleState(EIGHT)).toBeNull();
    const stale = { ...EIGHT, stale: true, age_s: 612 };
    expect(staleState(stale)).toBe(
      "The last equity snapshot is 10 min 12 s old (18:00:00 BRT): the books service stores one a minute, so it is not writing. Showing the data as it is; the line ends there.",
    );
  });

  it("formats a coin amount with its sign", () => {
    expect(formatCoin(-0.00094715)).toBe("−0.00094715 BTC");
    expect(formatCoin(0)).toBe("0.00000000 BTC");
    expect(formatCoin(null)).toBe("–");
  });
});

describe("fees today (#215)", () => {
  it("says what today's trades paid and the account's rest as funding & other", () => {
    const tile = feesTile({
      trades: 16,
      gross_usd: -120.4,
      gross_btc: -0.00136,
      fees_usd: 250.6,
      fees_btc: 0.00283,
      net_usd: -371.0,
      net_btc: -0.00419,
      account_usd: -371.3,
      account_btc: -0.004193,
      other_usd: -0.3,
      other_btc: -0.000003,
      fees_source: "exchange",
    });
    expect(tile!.label).toBe("Fees today");
    expect(tile!.value).toBe("−250.60 USD");
    expect(tile!.detail).toBe("16 trades net −371.00 USD · funding & other −0.30 USD");
    expect(tile!.tone).toBe("loss");
    expect(tile!.title).toContain("gross −120.40 USD, fees −250.60 USD, net −371.00 USD");
    expect(tile!.title).toContain("The account's change: −371.30 USD.");
    expect(tile!.title).toContain("Fees: the exchange's.");
  });

  it("with no trade today the account is all funding & other", () => {
    const tile = feesTile(ALL.tiles.fees_today);
    expect([tile!.value, tile!.tone]).toEqual(["0.00 USD", "flat"]);
    expect(tile!.detail).toBe("0 trades net 0.00 USD · funding & other +0.84 USD");
  });

  it("no tile when the server sent none", () => {
    expect(feesTile(null)).toBeNull();
  });
});
