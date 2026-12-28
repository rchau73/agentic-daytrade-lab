import { describe, expect, it } from "vitest";
import type { PerformanceTest, TradingModeView } from "../schema";
import { BANNER, BANNER_TITLE, consequence, switchView, testPanel } from "./tradingMode";

function view(over: Partial<TradingModeView> = {}): TradingModeView {
  return { mode: "counted", source: "default", changed_at: null, by: null, problem: null, writable: true, ...over };
}

function test(over: Partial<PerformanceTest> = {}): PerformanceTest {
  return {
    mode: "test",
    trades: [],
    wins: 0,
    losses: 0,
    pnl_btc: null,
    pnl_usd: null,
    fees_btc: null,
    fees_usd: null,
    today_btc: -0.001,
    today_usd: -50,
    week_btc: -0.001,
    week_usd: -50,
    daily_limit_pct: 0.5,
    weekly_limit_pct: 1.5,
    daily_limit_btc: -0.001,
    weekly_limit_btc: -0.003,
    of_daily_pct: 100,
    of_weekly_pct: 33.3,
    daily_reached: true,
    weekly_reached: false,
    ...over,
  };
}

describe("the test-mode switch (#227)", () => {
  it("the confirmation states the consequence", () => {
    const toTest = consequence("test");
    expect(toTest.text).toContain("New trades will not count in your metrics; the open trade keeps its mode.");
    expect(toTest.text).toContain("−0.5 % of B a day, −1.5 % of B a week");
    expect(consequence("counted").text).toContain("the open trade keeps its mode");
  });

  it("the banner says TEST · NOT COUNTED in words, and that the orders are real (#372)", () => {
    expect(BANNER_TITLE).toBe("TEST · NOT COUNTED");
    expect(BANNER.startsWith("real testnet orders that count in no book or limit")).toBe(true);
    expect(BANNER).toContain("−0.5 % of B a day, −1.5 % a week");
  });

  it("the switch's words say not counted, never paper (#372)", () => {
    expect(consequence("test").confirm).toBe("Switch to test (not counted)");
    expect(consequence("test").text).toContain("real testnet orders");
    expect(consequence("counted").confirm).toBe("Switch to counted");
  });

  it("the switch offers the other mode", () => {
    expect(switchView(view()).next).toBe("test");
    const on = switchView(view({ mode: "test", source: "file", changed_at: "2026-12-20T10:15:00.000Z" }));
    expect(on).toEqual({ label: "Test · not counted", detail: "new trades are test trades since 2026-12-20 10:15 UTC", next: "counted" });
    expect(switchView(view({ problem: "bad file" })).detail).toContain("ignored (counted)");
    expect(switchView(null).label).toBe("Mode unknown");
  });
});

describe("the Test panel (#227)", () => {
  it("a test loss of 0.5 % of B: the test daily drawdown is reached", () => {
    const panel = testPanel(test());
    expect(panel.today).toContain("−50");
    expect(panel.daily).toContain("100 % used");
    expect(panel.weekly).toContain("33 % used");
    expect(panel.reached).toBe("Test daily drawdown reached: no test entry until 00:00 UTC");
  });

  it("no test loss: nothing used, nothing reached", () => {
    const panel = testPanel(test({ today_btc: 0, today_usd: 0, of_daily_pct: null, of_weekly_pct: null, daily_reached: false }));
    expect(panel.daily).toContain("0 % used");
    expect(panel.reached).toBeNull();
  });
});
