// #390 (owner, 2026-12-28): the yellow ⚑ added/pulled flag leaves the price cell for Right 1 /
// Right 2, next to the row's 5-minute net ("⚑ +26.0"). The depth bars, removed then, are back
// (owner, 2026-12-28). One ladder row, rendered to markup (no browser needed).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { depthPct, LadderRow } from "./BookColumn";

function render(over: Record<string, unknown>): string {
  const props = {
    price: 98_600, bid: 30, ask: 0, flag: null, flagColumn: null, last: false, average: "", averageColor: null,
    markGlyph: "", markColor: "", markLabel: "", vpPct: null, deltaPct: null, deltaUp: false, vpMarks: "", vpLabel: "",
    net: null, netColumn: null,
    laneId: null, glyph: "", text: "", label: "", opacity: 0, extra: 0, book: false, level: false, zone: 0, area: 0,
    scale: 0, decimals: 0, showLane: false, compact: false, outlined: false, open: false, onMark: () => {},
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

  it("draws the depth bars behind the Bid and Ask numbers, in proportion to the size (owner, 2026-12-28)", () => {
    // the largest on screen is 40 BTC: a 30 BTC bid fills 75 %, a 10 BTC ask 25 %
    const html = render({ bid: 30, ask: 10, scale: 40 });
    const bid = cell(html, "ladder-bid");
    expect(bid).toMatch(/class="absolute inset-y-px right-0 bg-up\/25" style="width:75%"/);
    expect(bid).toContain('data-pct="75"');
    expect(bid.replace(/<[^>]+>/g, "")).toBe("30.0");
    const ask = cell(html, "ladder-ask");
    expect(ask).toMatch(/class="absolute inset-y-px left-0 bg-down\/25" style="width:25%"/);
    expect(ask.replace(/<[^>]+>/g, "")).toBe("10.0");
    // the number sits on top of the bar
    expect(ask.indexOf("depth-bar")).toBeLessThan(ask.indexOf('<span class="relative">'));
  });

  it("draws no bar where the side is empty, and caps a bar at the cell", () => {
    expect(cell(render({ bid: 0, ask: 0, scale: 40 }), "ladder-bid")).not.toContain("depth-bar");
    expect(depthPct(50, 40)).toBe(100);
    expect(depthPct(10, 0)).toBe(0);
    expect(depthPct(20, 40)).toBe(50);
  });

  it("draws a thin delta over the gray bar with a 2 px floor, and nothing where the row has no data", () => {
    // 1.5 % of the column: a delta far below the profile's largest |delta|, at the 30 % width
    const vp = cell(render({ vpPct: 5, deltaPct: 1.5, deltaUp: true, vpLabel: "VP 50 USD · Δ day +50 USD (buyers)" }), "ladder-vp");
    expect(vp).toMatch(/data-testid="delta-bar"/);
    expect(vp).toMatch(/bg-up" style="width:1.5%;min-width:2px"/);
    expect(vp).toContain('data-delta="+2"');
    // the hover text keeps the exact values
    expect(vp).toContain('title="VP 50 USD · Δ day +50 USD (buyers)"');
    // no data: no gray bar, no delta bar, not a zero one
    const empty = cell(render({ vpPct: null, deltaPct: null }), "ladder-vp");
    expect(empty).not.toContain("delta-bar");
    expect(empty).not.toContain("vp-bar");
    expect(empty).not.toContain("data-delta");
  });
});
