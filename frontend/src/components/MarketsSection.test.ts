// BTC and markets (#217) on the Research page, on the server's own answer
// (src/lib/markets.fixture.json: tests/test_cross_asset.py checks it is what the server sends): a
// synthetic world where BTC follows the Nasdaq-100 until late November, then moves on its own.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AnalystMarkets, MarketData } from "../schema";
import { MarketsView, WeekMarkets } from "./MarketsSection";
import { ageLine, corr, lines, pct, regimeLine } from "../lib/markets";
import fixture from "../lib/markets.fixture.json";

const DATA = fixture.markets as MarketData;
const WEEK = fixture.week as AnalystMarkets;

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");
}

describe("Scenario: the Research page shows BTC and markets as of the last US close", () => {
  const html = renderToStaticMarkup(createElement(MarketsView, { data: DATA }));
  const shown = text(html);

  it("shows the regime, the date and each market's 30- and 90-day correlation with its source", () => {
    expect(shown).toContain("As of the US close of 2026-12-18, the latest.");
    expect(shown).toContain("Decoupled since 2026-12-18 (30-day correlation with the Nasdaq-100 +0.49");
    expect(shown).toContain("Nasdaq-100 +0.49 +0.76 2026-12-18 FRED NASDAQ100");
    expect(shown).toContain("Dollar index (broad)");
    expect(shown).toContain("2026-12-11 FRED DTWEXBGS");
    expect(shown).toContain("Yahoo Finance GC=F (unofficial)");
  });

  it("draws one small multiple per market with a legend that is not colour alone", () => {
    for (const id of ["SP500", "NASDAQ100", "DTWEXBGS", "VIXCLS", "DGS10", "GOLD"]) {
      expect(html).toContain(`data-testid="markets-chart-${id}"`);
    }
    expect(shown).toContain("30 days (solid)");
    expect(shown).toContain("90 days (dashed)");
    expect(html).toContain("BTC&#x27;s 30- and 90-day correlation with the Nasdaq-100");
  });

  it("lists the flags and the large equity moves", () => {
    expect(shown).toContain("Regime flags since");
    expect(shown).toContain("2026-12-18 · Cross: 30-day correlation with the Nasdaq-100 crossed below +0.5");
    expect(shown).toMatch(/Nasdaq-100 moves over 2 %: \d+ days/);
  });

  it("says when the data is stale", () => {
    const stale = renderToStaticMarkup(createElement(MarketsView, { data: { ...DATA, stale: true, trading_days_old: 5 } }));
    expect(text(stale)).toContain("5 US trading days ago · stale (older than 3 US trading days)");
    expect(stale).toContain('role="alert"');
  });

  it("says when the job has not run", () => {
    const none = renderToStaticMarkup(
      createElement(MarketsView, { data: { found: false, summary: null, trading_days_old: null, stale: false, problem: null } }),
    );
    expect(text(none)).toContain("No data yet: the markets job (adl-research markets)");
  });
});

describe("Scenario: the week's report states the regime and the week's flags", () => {
  it("shows them", () => {
    const shown = text(renderToStaticMarkup(createElement(WeekMarkets, { markets: WEEK })));
    expect(shown).toContain("Decoupled since 2026-12-18");
    expect(shown).toContain("Flags in the week:");
    expect(shown).toContain("crossed below +0.5");
    expect(shown).toContain("2026-12-15: Nasdaq-100 −3.0 %, BTC −5.0 %.");
    expect(shown).not.toContain("Cycle phase");
  });

  it("shows the halving-cycle label when the report has one (#232)", () => {
    const line = "Cycle phase: bear since 2026-11-25 · halving 2024-04-20 + 32 months, cycle year 3 of 4 · ETF era";
    const shown = text(renderToStaticMarkup(createElement(WeekMarkets, { markets: { ...WEEK, cycle: line } })));
    expect(shown).toContain(line);
  });
});

describe("the words and lines", () => {
  it("formats correlations and moves signed", () => {
    expect([corr(0.553), corr(-0.16), corr(0), corr(null)]).toEqual(["+0.55", "−0.16", "0.00", "–"]);
    expect([pct(-3), pct(2.04), pct(null)]).toEqual(["−3.0 %", "+2.0 %", "–"]);
    expect(regimeLine(null, null, null)).toBe("Regime unknown: too few closes yet.");
    expect(ageLine("2026-12-18", 1, false)).toBe("As of the US close of 2026-12-18 · 1 US trading day ago.");
  });

  it("skips the days a window was short", () => {
    const nasdaq = DATA.summary!.series.find((s) => s.id === "NASDAQ100")!;
    const { c30, c90 } = lines(nasdaq);
    expect(c30.length).toBeGreaterThan(c90.length);
    expect(c30.at(-1)).toEqual({ time: Date.parse("2026-12-18T00:00:00Z") / 1000, value: nasdaq.corr_30 });
  });
});
