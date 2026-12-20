// The Research page (#180), on the server's own answers (src/lib/research.fixture.json:
// tests/test_analyst.py checks it is what the server sends): the fixture week to 2026-12-20,
// whose narrative passed its number check with one proposal, and the day 2026-12-17, whose
// narrative cited 9.99 BTC (not in the statistics) and so failed it.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AnalystReport, AnalystReportList } from "../schema";
import { ReportListView, ReportView } from "./ResearchPage";
import { cell, changeRow, checkView, periodWords, PROPOSAL_NOTE, reportFrom, reportUrl, sections } from "../lib/research";
import fixture from "../lib/research.fixture.json";

const LIST = fixture.list as AnalystReportList;
const WEEK = fixture.week as AnalystReport;
const DAY = fixture.day as AnalystReport;

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
}

describe("Scenario: the list of reports", () => {
  it("lists them newest first, each with its check, its trades and a link that opens it", () => {
    const html = renderToStaticMarkup(createElement(ReportListView, { list: LIST }));
    const shown = text(html);
    expect(shown).toContain("Week · 2026-12-14 to 2026-12-20 ✓ Check passed 3 +0.227 2 +0.75 1");
    expect(shown).toContain("Day · 2026-12-17 ✗ Check failed 1 +1.192 0 – 0");
    expect(html).toContain('href="/research?report=2026-12-20-week"');
    expect(html.indexOf("2026-12-20-week")).toBeLessThan(html.indexOf('href="/research?report=2026-12-17"'));
  });

  it("says when the analyst has not written any", () => {
    const html = renderToStaticMarkup(
      createElement(ReportListView, { list: { reports: [], found: false, unreadable: [] } }),
    );
    expect(text(html)).toContain("No reports yet: the analyst writes the first one tonight");
  });
});

describe("Scenario: a report whose narrative passed its check", () => {
  const html = renderToStaticMarkup(createElement(ReportView, { report: WEEK }));
  const shown = text(html);

  it("shows the check, the narrative and each proposal marked as needing the owner", () => {
    expect(shown).toContain("✓ Check passed. Every number in the narrative is in the statistics (model ollama qwen).");
    expect(shown).toContain("What worked");
    expect(shown).toContain("The continuation trade 103 earned 1.192 R");
    expect(html).toContain('data-testid="research-proposal"');
    expect(shown).toContain(`${PROPOSAL_NOTE} wall range in negative gamma : run a shadow challenger that skips it`);
  });

  it("shows the statistics tables as the server computed them", () => {
    expect(shown).toContain("All all 3 66.7 +0.227 +0.00129138 9.901 +0.00387415 +0.841 −1 – – −0.0019802 +0.00192308");
    expect(shown).toContain("Setup wall range 2 50 −0.255");
    expect(shown).toContain("continuation 1 100 +1.192");
    expect(shown).toContain("Shadow trades");
    expect(shown).toContain("defended level 2 50 +0.75 +0.00015");
    expect(shown).toContain("live Expectancy R +0.227 −1 +1.227");
    expect(shown).toContain("Defended levels · too few cases · 2026-12-21");
  });
});

describe("Scenario: a report whose narrative failed its check", () => {
  it("shows the statistics only, says why, and no narrative or proposal", () => {
    const html = renderToStaticMarkup(createElement(ReportView, { report: DAY }));
    const shown = text(html);
    expect(shown).toContain("✗ Check failed. The narrative cited numbers that are not in the statistics (9.99)");
    expect(shown).toContain("this report is the statistics only");
    expect(html).not.toContain('data-testid="research-narrative"');
    expect(html).not.toContain(PROPOSAL_NOTE);
    expect(shown).toContain("continuation 1 100 +1.192");
    expect(html).toContain('data-testid="research-table-shadow-empty"');
  });
});

describe("the words and numbers", () => {
  it("reads the report from the URL, and only a report's id", () => {
    expect(reportFrom("?report=2026-12-20-week")).toBe("2026-12-20-week");
    expect(reportFrom("?report=../../etc")).toBeNull();
    expect(reportFrom("")).toBeNull();
    expect(reportUrl("2026-12-17")).toBe("/research?report=2026-12-17");
    expect(reportUrl(null)).toBe("/research");
  });

  it("formats as the statistics hold them", () => {
    expect(cell(0.00129138, "btc")).toBe("+0.00129138");
    expect(cell(-0.0019802, "btc")).toBe("−0.0019802");
    expect(cell(-1, "r")).toBe("−1");
    expect(cell(null, "r")).toBe("–");
    expect(periodWords("week", "2026-12-20")).toBe("Week · 2026-12-14 to 2026-12-20");
    expect(checkView("no_llm").label).toBe("Statistics only");
    expect(sections(WEEK.statistics.live).map((s) => s.by)).toEqual([
      "All",
      "Setup",
      "Session (UTC)",
      "Gamma regime",
      "Day",
    ]);
    const shadow = WEEK.statistics.changes.find((c) => c.source === "shadow" && c.metric === "expectancy_r")!;
    expect(changeRow(shadow)).toEqual({ label: "Expectancy R", now: "+0.75", before: "–", change: "–" });
  });
});
