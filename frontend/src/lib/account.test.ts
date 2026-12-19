import { describe, expect, it } from "vitest";
import type { AccountData, RegimeData } from "../schema";
import {
  AccountStore,
  balanceView,
  dayMeter,
  formatCompact,
  formatPct,
  formatPnlUsd,
  formatPrice,
  formatUsd,
  parseAccountMessage,
  pnlSplit,
  regimeView,
  signed,
  weekMeter,
} from "./account";

function account(over: Partial<AccountData> = {}): AccountData {
  return {
    connected: true,
    status: null,
    environment: "testnet",
    balance: 22_979,
    balance_coin: 0.2298,
    currency: "BTC",
    b: 74_366,
    margin_band_pct: 0.1,
    im_rate: 0.0309,
    day_pnl: 0,
    week_pnl: 0,
    day_pnl_pct: 0,
    week_pnl_pct: 0,
    open_pnl_usd: null,
    realized_pnl_usd: null,
    open_pnl_pct: null,
    realized_pnl_pct: null,
    day_limit: 0.5,
    day_target: 1,
    week_limit: 1.5,
    week_goal: 3,
    day_limit_usd: -371.83,
    day_target_usd: 743.66,
    week_limit_usd: -1115.49,
    week_goal_usd: 2230.98,
    to_day_target: 743.66,
    to_day_limit: 371.83,
    to_week_goal: 2230.98,
    to_week_limit: 1115.49,
    day_limit_reached: false,
    missing: [],
    flags: [],
    book_late: false,
    book_taken_at: null,
    as_of: "2026-12-18T14:00:00.000Z",
    ...over,
  };
}

const B = 74_366;
const round = (v: number) => Math.round(v * 100) / 100;

/** The day's P&L as the server sends it (#152): USD, its % of B = 74,366, the distances. */
function day(usd: number, over: Partial<AccountData> = {}): AccountData {
  return account({
    day_pnl: usd,
    day_pnl_pct: (usd / B) * 100,
    to_day_target: round(Math.max(0, 743.66 - usd)),
    to_day_limit: round(Math.max(0, usd + 371.83)),
    ...over,
  });
}

/** The week's, the same way. */
function week(usd: number, over: Partial<AccountData> = {}): AccountData {
  return account({
    week_pnl: usd,
    week_pnl_pct: (usd / B) * 100,
    to_week_goal: round(Math.max(0, 2230.98 - usd)),
    to_week_limit: round(Math.max(0, usd + 1115.49)),
    ...over,
  });
}

function regime(over: Partial<RegimeData> = {}): RegimeData {
  return {
    regime: "negative",
    flip: 99_100,
    spot: 98_620,
    distance: -480,
    distance_pct: (-480 / 99_100) * 100,
    computed_at: "2026-12-18T14:00:00.000Z",
    expiry: "2026-12-19T08:00:00.000Z",
    reason: null,
    ...over,
  };
}

describe("formatting", () => {
  it("signs P&L with a real minus and a plus on gains", () => {
    expect(formatPnlUsd(-150)).toBe("−150.00 USD");
    expect(formatPnlUsd(1234.5)).toBe("+1,234.50 USD");
    expect(formatPnlUsd(0)).toBe("0.00 USD");
    expect(formatPnlUsd(-0.001)).toBe("0.00 USD"); // no "−0.00"
    expect(formatPct(-0.375)).toBe("−0.38 % of B");
    expect(signed(-0.4844)).toBe("−0.48");
  });

  it("prices and balances group thousands", () => {
    expect(formatPrice(99_100)).toBe("99,100");
    expect(formatUsd(1034.5)).toBe("1,034.50 USD");
  });

  it("B is short on the bar: 74.4K", () => {
    expect(formatCompact(74_366)).toBe("74.4K");
    expect(formatCompact(1_250_000)).toBe("1.3M");
    expect(formatCompact(850)).toBe("850");
  });
});

describe("Scenario: the day against its limits", () => {
  it("B = 74,366 USD and a day P&L of −278.88 USD: −0.38 % of B, amber at 75 % of the −0.5 % drawdown, the distances", () => {
    const view = dayMeter(day(-278.88));
    expect(view.usd).toBe("−278.88 USD");
    expect(view.pct).toBe("−0.38 % of B");
    expect(view.state).toBe("warn");
    expect(view.text).toBe("⚠ 75 % of the daily drawdown");
    expect(view.distance).toBe("1,022.54 USD to the target · 92.95 USD to the drawdown");
    expect(view.minLabel).toBe("drawdown −0.5 %");
    expect(view.maxLabel).toBe("target +1 %");
    expect(view.ariaLabel).toContain("⚠ 75 % of the daily drawdown");
    expect(view.ariaLabel).toContain("92.95 USD to the drawdown");
  });
});

describe("the day meter's states", () => {
  it("a small loss is red, with its share of the drawdown", () => {
    const view = dayMeter(day(-111.55));
    expect(view.state).toBe("loss");
    expect(view.text).toBe("30 % of the daily drawdown");
  });

  it("just under 75 % is not amber yet, and never reads 75 %", () => {
    const view = dayMeter(day(-278.87));
    expect(view.state).toBe("loss");
    expect(view.text).toBe("74 % of the daily drawdown");
  });

  it("at the drawdown: flat until 21:00 BRT (00:00 UTC)", () => {
    const hit = dayMeter(day(-371.83, { day_limit_reached: true }));
    expect(hit.text).toBe("Daily drawdown reached: flat until 21:00 BRT (00:00 UTC)");
    expect(hit.state).toBe("limit");
    expect(hit.distance).toBe("1,115.49 USD to the target · 0.00 USD to the drawdown");
  });

  it("a gain shows its share of the daily target, and the target when reached", () => {
    const gain = dayMeter(day(156.17));
    expect(gain.state).toBe("gain");
    expect(gain.text).toBe("21 % of the daily target");
    expect(gain.pct).toBe("+0.21 % of B");
    expect(dayMeter(day(743.66)).state).toBe("target");
    expect(dayMeter(day(743.66)).text).toBe("Daily target reached: no new trades today");
  });

  it("the meter runs from −0.5 % to +1 % of B with zero a third of the way", () => {
    const view = dayMeter(day(-278.88));
    expect(view.zero).toBeCloseTo(1 / 3);
    expect(view.position).toBeCloseTo(0.125 / 1.5, 3);
    expect(dayMeter(day(-1000)).position).toBe(0); // clamped
  });

  it("without B or the P&L the meter says it is unavailable", () => {
    const view = dayMeter(account({ b: null, day_pnl: null, day_pnl_pct: null, to_day_limit: null, to_day_target: null }));
    expect(view.state).toBe("unavailable");
    expect(view.usd).toBeNull();
    expect(view.distance).toBeNull();
    expect(view.text).toBe("Unavailable: no day P&L in % of B yet");
    expect(dayMeter(null).state).toBe("unavailable");
  });
});

describe("Scenario: the split", () => {
  it("Day P&L +20.70 USD and an open short with +33.10 USD unrealized: Realized −12.40 USD · Open +33.10 USD", () => {
    const view = pnlSplit(
      day(20.7, { open_pnl_usd: 33.1, realized_pnl_usd: -12.4, open_pnl_pct: 0.0445, realized_pnl_pct: -0.0167 }),
    );
    expect(view?.text).toBe("Realized −12.40 USD · Open +33.10 USD");
    expect(view?.realized).toBe("Realized −12.40 USD");
    expect(view?.open).toBe("Open +33.10 USD");
  });
  it("the tooltip gives the shares of B and why realized moves with the BTC price", () => {
    const view = pnlSplit(
      day(20.7, { open_pnl_usd: 33.1, realized_pnl_usd: -12.4, open_pnl_pct: 0.0445, realized_pnl_pct: -0.0167 }),
    );
    expect(view?.note).toContain("Realized −12.40 USD (−0.02 % of B) · Open +33.10 USD (+0.04 % of B).");
    expect(view?.note).toContain("also carries the BTC price move on the balance");
  });
});

describe("Scenario: flat", () => {
  it("no open position: Open 0.00 USD and Realized equals Day P&L", () => {
    const view = pnlSplit(day(20.7, { open_pnl_usd: 0, realized_pnl_usd: 20.7, open_pnl_pct: 0, realized_pnl_pct: 0.0278 }));
    expect(view?.text).toBe("Realized +20.70 USD · Open 0.00 USD");
  });
  it("no split while either part is unknown", () => {
    expect(pnlSplit(null)).toBeNull();
    expect(pnlSplit(day(20.7, { open_pnl_usd: null, realized_pnl_usd: null }))).toBeNull();
    expect(pnlSplit(account({ day_pnl: null, open_pnl_usd: 0, realized_pnl_usd: null }))).toBeNull();
  });
});

describe("the week meter", () => {
  it("runs from −1.5 % to +3 % of B, warns at 75 % of the weekly drawdown, and shows the distances", () => {
    const view = weekMeter(week(-836.62));
    expect(view.minLabel).toBe("drawdown −1.5 %");
    expect(view.maxLabel).toBe("goal +3 %");
    expect(view.state).toBe("warn");
    expect(view.text).toBe("⚠ 75 % of the weekly drawdown");
    expect(view.pct).toBe("−1.13 % of B");
    expect(view.distance).toBe("3,067.60 USD to the goal · 278.87 USD to the drawdown");
    expect(weekMeter(week(-1115.49)).text).toBe(
      "Weekly drawdown reached: no entries until Sunday 21:00 BRT (Monday 00:00 UTC)",
    );
    expect(weekMeter(week(446.2)).text).toBe("20 % of the weekly goal");
    expect(weekMeter(week(2230.98)).text).toBe("Weekly goal reached");
  });
});

describe("the balance card", () => {
  it("no key: account not connected", () => {
    const view = balanceView(
      account({ connected: false, status: "account not connected: no Deribit API key", balance: null, b: null }),
    );
    expect(view.connected).toBe(false);
    expect(view.balance).toBe("account not connected");
    expect(view.b).toBe("B unavailable");
  });

  it("a key that can trade: account not connected, read-only key needed", () => {
    const view = balanceView(
      account({ connected: false, status: "account not connected: read-only key needed", balance: null, b: null }),
    );
    expect(view.balance).toBe("account not connected");
    expect(view.status).toBe("account not connected: read-only key needed");
  });

  it("connected: the balance, B and its margin band: B 74.4K · 10 % band", () => {
    const view = balanceView(account());
    expect(view.balance).toBe("22,979.00 USD");
    expect(`${view.b} · ${view.band}`).toBe("B 74.4K · 10 % band");
    expect(view.bNote).toBe(
      "B 74,366.00 USD: the full trade's notional, sized so its initial margin is 10 % of the collateral " +
        "at the exchange's 3.09 % rate; a slice is B ÷ 5.",
    );
    expect(balanceView(account({ margin_band_pct: null })).band).toBe("band unavailable");
    expect(balanceView(account()).late).toBeNull();
  });

  it("a late book (#123): B · late, 11:39 BRT, and why in the tooltip", () => {
    const view = balanceView(account({ book_late: true, book_taken_at: "2026-12-18T14:39:02.000Z" }));
    expect(view.b).toBe("B 74.4K");
    expect(view.late?.text).toBe("B · late, 11:39 BRT");
    expect(view.late?.note).toContain("the books service missed 21:00 BRT (00:00 UTC)");
    expect(view.late?.note).toContain("count from the balance at 11:39 BRT");
    expect(view.late?.note).toContain("not in the day's P&L");
  });

  it("a book from before #123 (no taken_at) reads as on time", () => {
    expect(balanceView(account({ book_late: false, book_taken_at: null })).late).toBeNull();
  });
});

describe("Scenario: the gamma regime", () => {
  it("flip 99,100 and price 98,620: ▼ NEGATIVE, flip 99,100, spot 480 below the flip (−0.48 %)", () => {
    const view = regimeView(regime());
    expect(view.tone).toBe("negative");
    expect(view.label).toBe("▼ NEGATIVE");
    expect(view.flip).toBe("flip 99,100");
    expect(view.spot).toBe("spot 480 below the flip (−0.48 %)");
    // #114: the 0DTE expiry, a UTC rule, in both zones; when the walls were computed, in BRT
    expect(view.expiry).toBe("0DTE expiry 05:00 BRT (08:00 UTC)");
    expect(view.computedAt).toEqual({ text: "18/12 11:00 BRT", utc: "2026-12-18 14:00:00.000 UTC" });
  });

  it("positive: ▲ POSITIVE, spot above the flip", () => {
    const view = regimeView(regime({ regime: "positive", spot: 99_600, distance: 500, distance_pct: 0.5045 }));
    expect(view.label).toBe("▲ POSITIVE");
    expect(view.spot).toBe("spot 500 above the flip (+0.50 %)");
  });

  it("unknown when there are no walls", () => {
    const view = regimeView(regime({ regime: null, flip: null, distance: null, distance_pct: null, reason: "No walls yet" }));
    expect(view.label).toBe("Unknown");
    expect(view.flip).toBeNull();
    expect(view.meaning).toBe("No walls yet");
    expect(regimeView(null).label).toBe("Unknown");
  });
});

describe("parseAccountMessage", () => {
  const wrap = (type: string, data: object, v = 1) =>
    JSON.stringify({ v, type, asset: "BTC", ts: "2026-12-18T14:00:00.000Z", data });

  it("reads both messages into the store", () => {
    const store = new AccountStore();
    for (const text of [wrap("account", account()), wrap("regime", regime())]) {
      const parsed = parseAccountMessage(text);
      expect(parsed.ok).toBe(true);
      if (parsed.ok) store.apply(parsed.message);
    }
    expect(store.account?.b).toBe(74_366);
    expect(store.regime?.regime).toBe("negative");
    expect(store.revision).toBe(2);
  });

  it("refuses another version, a bad body and an unknown type", () => {
    expect(parseAccountMessage(wrap("account", account(), 2))).toMatchObject({ ok: false, reason: "version" });
    expect(parseAccountMessage(wrap("account", { ...account(), day_limit: 0 }))).toMatchObject({ ok: false, reason: "malformed" });
    expect(parseAccountMessage(wrap("account", { ...account(), to_day_limit: "92.95" }))).toMatchObject({ ok: false, reason: "malformed" });
    expect(parseAccountMessage(wrap("regime", { ...regime(), regime: "sideways" }))).toMatchObject({ ok: false });
    expect(parseAccountMessage(wrap("orders", {}))).toMatchObject({ ok: false, reason: "unknown-type" });
    expect(parseAccountMessage(wrap("day_range", {}))).toMatchObject({ ok: false, reason: "unknown-type" });
    expect(parseAccountMessage("{")).toMatchObject({ ok: false, reason: "malformed" });
  });
});
