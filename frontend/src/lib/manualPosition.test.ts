// #270 follow-up: the open manual trade on the charts (the position line) and in the Open trade
// box (MANUAL), on the live message's own numbers.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { OpenTradeView } from "../components/OpenTradeCard";
import { ManualPrimitive, positionColor } from "../chart/manualPrimitive";
import { manualOrder, manualState, openTrade } from "./fixtures";
import { livePnlUsd, manualOpenView, positionLine } from "./manual";
import { tokens } from "./tokens";
import type { ManualTradeData } from "../schema";

const TRADE: ManualTradeData = {
  trade_id: "1798109631",
  side: "buy",
  opened_at: "2026-12-24T12:00:00Z",
  slices: 1,
  filled: 7170,
  open: 7170,
  average_entry: 48_215.5,
  unrealized_pnl_btc: -0.0000077,
  unrealized_pnl_usd: -0.37,
};

const ORDERS = [
  manualOrder({ label: "s1", role: "stop", side: "sell", type: "stop_market", price: 48_165.5, amount: 7170 }),
  manualOrder({ label: "t1", role: "target", side: "sell", type: "limit", price: 48_265.5, amount: 7170 }),
];

const OPEN = manualState({ trade: TRADE, orders: ORDERS, last_price: 48_213 });

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ");
}

describe("The position line", () => {
  it("is labelled with side, slices, USD, average entry and the P&L at the last price", () => {
    const line = positionLine(OPEN, 48_213);
    expect(line).toEqual({ price: 48_215.5, long: true, text: "Long 1/5 · 7,170 USD · 48,215.5 · −0.37 USD" });
  });

  it("follows the last price live", () => {
    expect(positionLine(OPEN, 48_315.5)?.text).toBe("Long 1/5 · 7,170 USD · 48,215.5 · +14.87 USD");
    expect(positionLine({ ...OPEN, trade: { ...TRADE, side: "sell" } }, 48_315.5)?.text).toBe(
      "Short 1/5 · 7,170 USD · 48,215.5 · −14.87 USD",
    );
  });

  it("uses the bot's P&L when there is no last price", () => {
    expect(livePnlUsd(TRADE, null)).toBe(-0.37);
  });

  it("is not drawn with no trade, nothing open or no entry", () => {
    expect(positionLine(manualState(), 48_000)).toBeNull();
    expect(positionLine(null, 48_000)).toBeNull();
    expect(positionLine({ ...OPEN, trade: { ...TRADE, open: 0 } }, 48_000)).toBeNull();
    expect(positionLine({ ...OPEN, trade: { ...TRADE, average_entry: null } }, 48_000)).toBeNull();
  });

  it("is green long, red short, has an axis label and cannot be grabbed", () => {
    const line = positionLine(OPEN, 48_213)!;
    expect(positionColor(line)).toBe(tokens.up);
    expect(positionColor({ long: false })).toBe(tokens.down);
    const p = new ManualPrimitive();
    p.setModel({ lines: [], preview: null, drag: null, position: line });
    const axis = p.priceAxisViews();
    expect(axis).toHaveLength(1);
    expect(axis[0]!.text()).toBe("48,215.5");
    expect(axis[0]!.backColor()).toBe(tokens.up);
    expect(p.drawnHits()).toEqual([]);
    p.setModel({ lines: [], preview: null, drag: null, position: null });
    expect(p.priceAxisViews()).toHaveLength(0);
  });
});

describe("The Open trade box shows the manual trade", () => {
  it("with a MANUAL badge, n/5, USD, entry, P&L in USD and bp, its stop and target", () => {
    const html = renderToStaticMarkup(createElement(OpenTradeView, { trade: null, manual: manualOpenView(OPEN, 48_213) }));
    const t = text(html);
    expect(html).toContain('data-testid="open-trade-manual-badge"');
    expect(t).toContain("MANUAL");
    expect(t).toContain("Long 1/5 · 7,170 USD @ 48,215.5");
    expect(t).toContain("−0.37 USD · −0.5 bp");
    expect(t).toContain("Stop 48,165.5");
    expect(t).toContain("Target 48,265.5");
    expect(t).not.toContain("No open trade");
  });

  it("shows both when both are open", () => {
    const html = renderToStaticMarkup(createElement(OpenTradeView, { trade: openTrade(), manual: manualOpenView(OPEN, 48_213) }));
    expect(html).toContain('data-testid="open-trade-manual"');
    expect(html).toContain('data-testid="open-trade-open"');
  });

  it("says No open trade when neither is open", () => {
    const t = text(renderToStaticMarkup(createElement(OpenTradeView, { trade: null, manual: manualOpenView(manualState(), 48_000) })));
    expect(t).toContain("No open trade");
    expect(t).not.toContain("MANUAL");
  });
});
