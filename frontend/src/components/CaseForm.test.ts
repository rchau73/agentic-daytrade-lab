// "I'd take this" (#203): the form as drawn, the cases list and a report's case study, on the
// server's own answers (src/lib/cases.fixture.json, checked by tests/test_cases.py).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AnalystReport, CaseData, CaseList } from "../schema";
import { draftOf, newDraft } from "../lib/cases";
import fixture from "../lib/cases.fixture.json";
import { CaseForm, type CaseFormProps } from "./CaseForm";
import { CasesList, CaseStudies } from "./CasesSection";
import { ReportView } from "./ResearchPage";

const LIST = fixture.list as CaseList;
const REPORT = fixture.report as AnalystReport;
const [CASE] = LIST.cases as [CaseData];

function text(html: string): string {
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
}

const noop = () => {};

function form(change: Partial<CaseFormProps> = {}): string {
  const props: CaseFormProps = {
    draft: newDraft(
      "long",
      { tf: "30s", start: "2026-12-20T03:08:30.000Z", high: 46_262, low: 46_129.5, close: 46_250 },
      [],
    ),
    title: "I'd take this",
    ohlc: "O 46,180.0 H 46,262.0 L 46,129.5 C 46,250.0",
    onEarlier: noop,
    onLater: null,
    onChange: noop,
    onSide: noop,
    onSave: noop,
    onCancel: noop,
    problems: [],
    error: null,
    saving: false,
    writable: true,
    ...change,
  };
  return renderToStaticMarkup(createElement(CaseForm, props));
}

describe("Scenario: the owner opens \"I'd take this\" on a candle", () => {
  it("shows the candle in BRT, the side, the prefilled plan and the note", () => {
    const html = form();
    const shown = text(html);
    expect(shown).toContain("★ I'd take this");
    expect(shown).toContain("Candle: the 30 s candle of 20/12 00:08:30 BRT");
    expect(shown).toContain("O 46,180.0 H 46,262.0 L 46,129.5 C 46,250.0");
    expect(html).toContain('value="46250.0"');
    expect(html).toContain('value="46129.0"');
    expect(shown).toContain("Prefilled: a tick under the candle's low.");
    expect(shown).toContain("Stop 26.2 bp from the entry.");
    expect(shown).toContain("0 / 500");
    expect(shown).toContain("never sent anywhere else, and the bot never reads it");
  });

  it("is keyboard-first: real buttons and labels, the side pressed, no candle after the last", () => {
    const html = form();
    expect(html).toMatch(/<button type="button" aria-pressed="true"[^>]*data-testid="case-side-long"/);
    expect(html).toMatch(/aria-pressed="false"[^>]*data-testid="case-side-short"/);
    expect(html).toMatch(/disabled=""[^>]*aria-label="The candle after"/);
    expect(html).toMatch(/aria-label="The candle before"/);
    expect(html).toContain('inputMode="decimal"');
    expect(html).toContain('type="submit"');
  });

  it("puts a refusal under its field and says nothing was written", () => {
    const html = form({
      problems: [{ field: "stop", message: "A long's stop is below its entry." }],
      error: "Refused, nothing was written: stop: a long's stop is below its entry.",
    });
    expect(html).toMatch(/aria-invalid="true"[^>]*data-testid="case-stop"/);
    expect(text(html)).toContain("× A long's stop is below its entry.");
    expect(html).toContain('role="alert"');
  });

  it("cannot save where the cases folder is read only", () => {
    const html = form({ writable: false });
    expect(text(html)).toContain("The cases folder is read only here");
    expect(html).toMatch(/disabled=""[^>]*data-testid="case-save"/);
  });

  it("editing a saved case: no candle steps", () => {
    const html = form({ draft: draftOf(CASE), title: "Edit case", ohlc: null, onEarlier: undefined, onLater: undefined });
    expect(text(html)).toContain("Edit case");
    expect(html).not.toContain("The candle before");
    expect(html).toContain('value="46666.5"');
  });
});

describe("Scenario: the cases are listed on the Research page", () => {
  it("lists each with its candle in BRT, side, plan and note, to edit or delete", () => {
    const html = renderToStaticMarkup(createElement(CasesList, { list: LIST, failed: null, onChanged: noop }));
    const shown = text(html);
    expect(shown).toContain(
      "20/12 00:08:30 30 s ▲ Long 46,250.0 46,129.0 46,666.5 exactly the type of market condition I want to catch",
    );
    expect(html).toContain('aria-label="Edit the case of 20/12 00:08:30 BRT"');
    expect(html).toContain('aria-label="Delete the case of 20/12 00:08:30 BRT"');
  });

  it("says how to tag one when there is none", () => {
    const html = renderToStaticMarkup(
      createElement(CasesList, { list: { ...LIST, cases: [] }, failed: null, onChanged: noop }),
    );
    expect(text(html)).toContain("No case yet: on the Overview, click a candle on any chart");
  });
});

describe("Scenario: the analyst's report lists a case's features and its similar moments", () => {
  const cases = REPORT.cases;
  if (!cases) throw new Error("the fixture's report studies a case");
  const [study] = cases.studies;
  if (!study) throw new Error("one study");

  it("lists the features at the moment", () => {
    const shown = text(renderToStaticMarkup(createElement(CaseStudies, { cases })));
    expect(shown).toContain("From the open −1.02 % (−0.43 σ)");
    expect(shown).toContain("Sweep (last 5 min) the day's low (44,500.0) by 6.7 bp, reclaimed on the bar");
    expect(shown).toContain("Aggression (last 5 min) buy 56.2 %");
    expect(shown).toContain("Session (UTC) Asia");
    expect(shown).toContain("The bot no journal that day");
    expect(shown).toContain("Pattern: long · -1 to 0 sigma from the open · after a sweep");
    expect(shown).toContain("stop 25 bp (yours 15.8 bp)");
  });

  it("gives the similar moments with their replayed results and counts", () => {
    const shown = text(renderToStaticMarkup(createElement(CaseStudies, { cases })));
    const all = study.results.find((r) => r.key === "all");
    expect(all?.count).toBe(study.moments.length);
    expect(shown).toContain(`${study.moments.length} similar moments, of ${study.candidates} that share the pattern`);
    expect(shown).toContain(`all ${all?.count} ${all?.wins}`);
    expect(shown).toContain("newer half (out of sample)");
    expect(shown).toContain("None yet: a pattern becomes one when 10 of your cases share it.");
  });

  it("is part of the report's page", () => {
    const shown = text(renderToStaticMarkup(createElement(ReportView, { report: REPORT })));
    expect(shown).toContain("My cases studied");
  });
});
