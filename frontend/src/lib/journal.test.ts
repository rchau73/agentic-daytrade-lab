// The Detail page's words (#154), on the server's own answer for trade 5992083 of 2026-12-18
// (journal.fixture.json: tests/test_monitor_journal.py checks it is what the server sends).
import { describe, expect, it } from "vitest";
import type { JournalDay, JournalEventData } from "../schema";
import {
  btc,
  dayWindow,
  duration,
  emptyState,
  evidenceItems,
  fillLine,
  isDay,
  rowView,
  shiftDay,
  todayUtc,
  tradeView,
} from "./journal";
import fixture from "./journal.fixture.json";

const DAY = fixture as JournalDay;
const [TRADE] = DAY.trades;

function row(label: string): JournalEventData {
  const found = TRADE!.events.find((e) => e.label === label);
  if (!found) throw new Error(`no ${label} row`);
  return found;
}

function items(label: string): Record<string, string> {
  return Object.fromEntries(evidenceItems(row(label).evidence!).map((i) => [i.label, i.value]));
}

describe("Scenario: the decision's evidence", () => {
  it("the Look to buy row shows the close, the put range, positive gamma, the gate, EMA 9, SMA 20, RSI and the swing used", () => {
    const view = rowView(row("Look to buy"));
    expect(view.time).toBe("17:15:00"); // 20:15 UTC, the 17:10 BRT candle's close
    expect(view.timeTitle).toBe("2026-12-18 20:15:00.000 UTC");
    expect(view.side).toBe("▲ Buy");
    const shown = items("Look to buy");
    expect(shown["5 min close"]).toBe("45,621.5 · 17:15 BRT");
    expect(shown.Range).toBe("Put 45,363.5–45,636.5 · zone 45,363.5–45,773.0 · stop edge 45,227.0");
    expect(shown.Regime).toBe("▲ Positive gamma · flip 45,120.0");
    expect(shown["Flow gate"]).toBe("✓ go · ours 412,300 vs theirs 198,700 USD · net +213,600 USD");
    expect(shown["EMA 9"]).toBe("45,650.2");
    expect(shown["SMA 20"]).toBe("45,702.8");
    expect(shown["RSI 14"]).toBe("38.6");
    expect(shown["Swing low (5/5)"]).toBe("45,462.0 · 16:50 BRT");
    expect(shown.Stop).toBe("45,462.0 · swing low 16:50 BRT");
    expect(shown["B · slice · drawdown left"]).toBe("39,550 · 7,910 · 197.75 USD"); // a line from before #168
  });

  it("#247: the signal's evidence shows the anchored volume profile, older rows read not journaled", () => {
    expect(items("Look to buy")["Volume profile"]).toBe(
      "POC 45,584.8 · node 45,546.5–45,641.5 · inside the node · from the swing high 46,180.0 · 15:40 BRT · 1 range back",
    );
    expect(evidenceItems(row("Look to buy").evidence!).find((i) => i.label === "Volume profile")?.title).toMatch(
      /^value area \(70 %\) 45,518.0–45,689.0/,
    );
    expect(items("E2")["Volume profile"]).toBe("not journaled"); // a line from before #247
  });

  it("since #168 the drawdown left is in BTC, its USD at the index beside it", () => {
    const evidence = { ...row("Look to buy").evidence!, drawdown_left_btc: 0.00433457, drawdown_left: 197.75 };
    const shown = Object.fromEntries(evidenceItems(evidence).map((i) => [i.label, i.value]));
    expect(shown["B · slice · drawdown left"]).toBe("39,550 · 7,910 · 0.00433457 BTC (≈ 197.75 USD)");
    const btcOnly = { ...evidence, drawdown_left: null };
    expect(evidenceItems(btcOnly).find((i) => i.label === "B · slice · drawdown left")?.value).toBe(
      "39,550 · 7,910 · 0.00433457 BTC",
    );
  });

  it("E1 shows buy 7,910 USD (its BTC) at 45,626.5 with its stop", () => {
    const e1 = row("E1");
    expect(fillLine(e1)).toBe("E1 · buy 7,910 USD (0.1734 BTC) at 45,626.5 · stop 45,462.0");
    const view = rowView(e1);
    expect([view.side, view.price, view.usd, view.btc, view.stop]).toEqual([
      "▲ Buy",
      "45,626.5",
      "7,910",
      "0.1734",
      "45,462.0",
    ]);
    expect(view.time).toBe("17:15:30");
  });
});

describe("the trade's line", () => {
  it("shows the server's average entry, P&L in USD, BTC and % of B, and the duration", () => {
    const view = tradeView(TRADE!);
    expect(view.title).toBe("Trade 5992083");
    expect(view.side).toBe("▲ Long");
    expect(view.decided).toBe("17:15 BRT");
    expect(view.average).toBe("45,595.8");
    // net of fees (#215): the fixture's fills carry none, so they are estimated at taker 0.05 %
    expect(view.pnl).toBe("−57.73 USD");
    expect(view.pnlBtc).toBe("−0.001269 BTC");
    expect(view.pnlB).toBe("−0.15 % of B");
    expect(view.pnlTitle).toBe(
      "Net of fees: gross −43.06 USD, fees −14.67 USD (estimated: taker 0.05 % of each fill, the exchange's fee was not journaled)",
    );
    expect(view.tone).toBe("loss");
    expect(view.duration).toBe("24 min 40 s");
    expect(view.slices).toBe("2 · 14,670 USD");
  });

  it("an open trade has no P&L and no duration yet", () => {
    const open = { ...TRADE!, status: "open" as const, pnl_usd: null, pnl_btc: null, pnl_b_pct: null, duration_s: null };
    const view = tradeView(open);
    expect([view.pnl, view.pnlB, view.duration, view.tone]).toEqual(["–", "% of B unknown", "open", "open"]);
  });
});

describe("rows and evidence", () => {
  it("a row without a rule or reason reads a dash; capped reads its rule", () => {
    expect(rowView(row("Capped by the drawdown left")).why).toMatch(/^C2: .*capped by the drawdown left/);
    expect(rowView({ ...row("Trade closed"), reason: null }).why).toBe("–");
  });

  it("a value the journal did not hold reads not journaled", () => {
    const bare = Object.fromEntries(Object.keys(row("E1").evidence!).map((k) => [k, null]));
    const shown = evidenceItems(bare as unknown as NonNullable<JournalEventData["evidence"]>);
    expect(shown.every((i) => i.value.startsWith("not journaled") || i.value.includes("not journaled"))).toBe(true);
  });

  it("a stop at the edge says so", () => {
    const e = { ...row("E1").evidence!, stop: 45_227, stop_basis: "edge" as const, stop_swing_time: null };
    expect(evidenceItems(e).find((i) => i.label === "Stop")!.value).toBe("45,227.0 · the edge");
  });

  it("formats BTC to 4 decimals and durations in words", () => {
    expect(btc(0.173364)).toBe("0.1734");
    expect([duration(35), duration(1479.85), duration(3900), duration(null)]).toEqual(["35 s", "24 min 40 s", "1 h 05 min", "–"]);
  });
});

describe("the day", () => {
  it("moves a UTC day and checks the picker's text", () => {
    expect(shiftDay("2026-12-18", -1)).toBe("2026-12-17");
    expect(shiftDay("2026-12-31", 1)).toBe("2027-01-01");
    expect(isDay("2026-12-18")).toBe(true);
    expect(isDay("2026-13-01") || isDay("18/12/2026") || isDay("")).toBe(false);
    expect(todayUtc(new Date("2026-12-18T23:30:00-03:00"))).toBe("2026-12-19");
  });

  it("names the UTC day's window in BRT", () => {
    expect(dayWindow("2026-12-18")).toBe("17/12 21:00 to 18/12 21:00 BRT");
  });

  it("says why a day has no rows", () => {
    const none = { ...DAY, trades: [], events: [] };
    expect(emptyState(DAY)).toBeNull();
    expect(emptyState({ ...none, day_found: false })).toMatch(/^No journal for 2026-12-18 \(UTC\)/);
    expect(emptyState({ ...none, day_found: true })).toMatch(/^No decisions on 2026-12-18/);
    expect(emptyState({ ...none, journal_found: false })).toMatch(/^No journal found/);
  });
});
