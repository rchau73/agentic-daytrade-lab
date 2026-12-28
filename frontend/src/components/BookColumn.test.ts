// #390 (owner, 2026-12-28): the yellow ⚑ added/pulled flag leaves the price cell for Right 1 /
// Right 2, next to the row's 5-minute net ("⚑ +26.0"); the depth bars are gone. One ladder row,
// rendered to markup (no browser needed).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LadderRow } from "./BookColumn";

function render(over: Record<string, unknown>): string {
  const props = {
    price: 98_600, bid: 30, ask: 0, flag: null, flagColumn: null, last: false, average: "", averageColor: null,
    markGlyph: "", markColor: "", markLabel: "", vpPct: null, deltaPct: null, deltaUp: false, vpMarks: "", vpLabel: "",
    net: null, netColumn: null,
    laneId: null, glyph: "", text: "", label: "", opacity: 0, extra: 0, book: false, level: false, zone: 0, area: 0,
    decimals: 0, showLane: false, compact: false, outlined: false, open: false, onMark: () => {},
    ...over,
  };
  return renderToStaticMarkup(createElement("table", null, createElement("tbody", null, createElement(LadderRow, props as never))));
}

/** The markup of one cell, by its test id. */
function cell(html: string, testId: string): string {
  const at = html.indexOf(`data-testid="${testId}"`);
  expect(at).toBeGreaterThan(-1);
  const start = html.lastIndexOf("<td", at);
  return html.slice(start, html.indexOf("</td>", at) + 5);
}

describe("a ladder row (#390)", () => {
  it("shows the ⚑ flag in Right 1 next to the net below the price, never in the price cell", () => {
    const html = render({ flag: "added", flagColumn: "r1", net: 26, netColumn: "r1" });
    const r1 = cell(html, "ladder-r1");
    expect(r1).toContain('data-testid="book-flag"');
    expect(r1.replace(/<[^>]+>/g, "")).toBe("⚑ added +26.0");
    expect(cell(html, "ladder-price")).not.toContain("⚑");
    expect(cell(html, "ladder-price")).not.toContain("book-flag");
    expect(cell(html, "ladder-r2")).not.toContain("book-flag");
  });

  it("shows a flag above the price in Right 2, even with no net on the row", () => {
    const html = render({ flag: "pulled", flagColumn: "r2" });
    expect(cell(html, "ladder-r2")).toContain('data-flag="pulled"');
    expect(cell(html, "ladder-r1")).not.toContain("book-flag");
    expect(cell(html, "ladder-price")).not.toContain("⚑");
  });

  it("draws the Bid and Ask as numbers only: no depth bar", () => {
    const html = render({ bid: 30, ask: 12.5 });
    expect(cell(html, "ladder-bid")).not.toContain("<span");
    expect(cell(html, "ladder-ask").replace(/<[^>]+>/g, "")).toBe("12.5");
  });
});
