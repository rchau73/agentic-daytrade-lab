import { describe, expect, it } from "vitest";
import type { AccountData, RegimeData } from "../schema";
import {
  AccountStore,
  balanceView,
  dayMeter,
  approxUsd,
  formatBtc,
  formatCompact,
  formatPct,
  formatPnlBtc,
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
    b_btc: B_BTC,
    index_usd: INDEX,
    day_pnl_btc: 0,
    week_pnl_btc: 0,
    open_pnl_btc: null,
    realized_pnl_btc: null,
    day_limit_btc: -0.00813632,
    day_target_btc: 0.01627265,
    week_limit_btc: -0.02440897,
    week_goal_btc: 0.04881794,
    to_day_target_btc: 0.01627265,
    to_day_limit_btc: 0.00813632,
    to_week_goal_btc: 0.04881794,
    to_week_limit_btc: 0.02440897,
    size_factor: 1,
    size_reason: null,
    trading_mode: "counted",
    account_day_pnl_btc: null,
    account_day_pnl: null,
    test_day_pnl_btc: null,
    test_day_pnl: null,
    test_week_pnl_btc: null,
    test_week_pnl: null,
    ...over,
  };
}

// B = 74,366 USD fixed at 1.62726477 BTC at the index 45,700 (#168): the limits in BTC are the
// day's −0.00813632 and +0.01627265, the week's −0.02440897 and +0.04881794.
const B_BTC = 1.62726477;
const INDEX = 45_700;
const sat = (v: number) => Math.round(v * 1e8) / 1e8;
const cents = (v: number) => Math.round(v * 100) / 100;

/** The day's P&L as the server sends it (#168): BTC, its USD reference, its % of B, the
 * distances in BTC. */
function day(btc: number, over: Partial<AccountData> = {}): AccountData {
  return account({
    day_pnl_btc: btc,
    day_pnl: cents(btc * INDEX),
    day_pnl_pct: (btc / B_BTC) * 100,
    to_day_target_btc: sat(Math.max(0, 0.01627265 - btc)),
    to_day_limit_btc: sat(Math.max(0, btc + 0.00813632)),
    ...over,
  });
}

/** The week's, the same way. */
function week(btc: number, over: Partial<AccountData> = {}): AccountData {
  return account({
    week_pnl_btc: btc,
    week_pnl: cents(btc * INDEX),
    week_pnl_pct: (btc / B_BTC) * 100,
    to_week_goal_btc: sat(Math.max(0, 0.04881794 - btc)),
    to_week_limit_btc: sat(Math.max(0, btc + 0.02440897)),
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

  it("BTC to 5 decimals, signed; USD as a reference", () => {
    expect(formatPnlBtc(-0.0061023)).toBe("−0.00610 BTC");
    expect(formatPnlBtc(0.016139)).toBe("+0.01614 BTC");
    expect(formatPnlBtc(0)).toBe("0.00000 BTC");
    expect(formatPnlBtc(-0.000001)).toBe("0.00000 BTC"); // no "−0.00000"
    expect(formatBtc(0.00203402)).toBe("0.00203 BTC");
    expect(approxUsd(-278.88)).toBe("≈ −278.88 USD");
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
  it("B = 1.62726477 BTC and a day P&L of −0.0061023 BTC: −0.38 % of B, amber at 75 % of the −0.5 % drawdown, the distances in BTC", () => {
    const view = dayMeter(day(-0.0061023));
    expect(view.btc).toBe("−0.00610 BTC");
    expect(view.usd).toBe("≈ −278.88 USD");
    expect(view.pct).toBe("−0.38 % of B");
    expect(view.state).toBe("warn");
    expect(view.text).toBe("⚠ 75 % of the daily drawdown");
    expect(view.distance).toBe("0.02237 BTC to the target · 0.00203 BTC to the drawdown");
    expect(view.minLabel).toBe("drawdown −0.5 %");
    expect(view.maxLabel).toBe("target +1 %");
    expect(view.ariaLabel).toContain("Day P&L −0.00610 BTC (≈ −278.88 USD), −0.38 % of B");
    expect(view.ariaLabel).toContain("⚠ 75 % of the daily drawdown");
    expect(view.ariaLabel).toContain("0.00203 BTC to the drawdown");
  });
});

describe("#168: a rally is not a profit", () => {
  it("the BTC balance unchanged: 0 BTC, 0 % of the target, whatever the USD balance did", () => {
    const view = dayMeter(day(0, { balance: 23_465 }));
    expect(view.btc).toBe("0.00000 BTC");
    expect(view.usd).toBe("≈ 0.00 USD");
    expect(view.pct).toBe("0.00 % of B");
    expect(view.state).toBe("gain");
    expect(view.text).toBe("0 % of the daily target");
  });

  it("the shares come from the BTC figures, not the USD ones", () => {
    // a USD reference that alone would read as past the target: the meter follows BTC
    const view = dayMeter(day(0.0034173, { day_pnl: 800, day_target_usd: 743.66 }));
    expect(view.text).toBe("21 % of the daily target");
  });
});

describe("the day meter's states", () => {
  it("a small loss is red, with its share of the drawdown", () => {
    const view = dayMeter(day(-0.0024409));
    expect(view.state).toBe("loss");
    expect(view.text).toBe("30 % of the daily drawdown");
  });

  it("just under 75 % is not amber yet, and never reads 75 %", () => {
    const view = dayMeter(day(-0.0061022));
    expect(view.state).toBe("loss");
    expect(view.text).toBe("74 % of the daily drawdown");
  });

  it("at the drawdown: flat until 21:00 BRT (00:00 UTC)", () => {
    const hit = dayMeter(day(-0.00813632, { day_limit_reached: true }));
    expect(hit.text).toBe("Daily drawdown reached: flat until 21:00 BRT (00:00 UTC)");
    expect(hit.state).toBe("limit");
    expect(hit.distance).toBe("0.02441 BTC to the target · 0.00000 BTC to the drawdown");
  });

  it("a gain shows its share of the daily target, and the target when reached", () => {
    const gain = dayMeter(day(0.0034173));
    expect(gain.state).toBe("gain");
    expect(gain.text).toBe("21 % of the daily target");
    expect(gain.pct).toBe("+0.21 % of B");
    expect(dayMeter(day(0.01627265)).state).toBe("target");
    expect(dayMeter(day(0.01627265)).text).toBe("Daily target reached: no new trades today");
  });

  it("the meter runs from −0.5 % to +1 % of B with zero a third of the way", () => {
    const view = dayMeter(day(-0.0061023));
    expect(view.zero).toBeCloseTo(1 / 3);
    expect(view.position).toBeCloseTo(0.125 / 1.5, 3);
    expect(dayMeter(day(-0.05)).position).toBe(0); // clamped
  });

  it("without B or the P&L the meter says it is unavailable", () => {
    const view = dayMeter(
      account({ b: null, b_btc: null, day_pnl: null, day_pnl_btc: null, day_pnl_pct: null, to_day_limit_btc: null, to_day_target_btc: null }),
    );
    expect(view.state).toBe("unavailable");
    expect(view.btc).toBeNull();
    expect(view.usd).toBeNull();
    expect(view.distance).toBeNull();
    expect(view.text).toBe("Unavailable: no day P&L in % of B yet");
    expect(dayMeter(null).state).toBe("unavailable");
  });
});

const SPLIT = {
  open_pnl_btc: 0.000724,
  realized_pnl_btc: -0.000271,
  open_pnl_usd: 33.1,
  realized_pnl_usd: -12.4,
  open_pnl_pct: 0.0445,
  realized_pnl_pct: -0.0167,
};

describe("Scenario: the split", () => {
  it("in BTC (#168): Realized −0.00027 BTC · Open +0.00072 BTC", () => {
    const view = pnlSplit(day(0.000453, SPLIT));
    expect(view?.text).toBe("Realized −0.00027 BTC · Open +0.00072 BTC");
    expect(view?.realized).toBe("Realized −0.00027 BTC");
    expect(view?.open).toBe("Open +0.00072 BTC");
  });
  it("the tooltip gives the USD references, the shares of B and how the parts are counted", () => {
    const view = pnlSplit(day(0.000453, SPLIT));
    expect(view?.note).toContain(
      "Realized −0.00027 BTC (≈ −12.40 USD, −0.02 % of B) · Open +0.00072 BTC (≈ +33.10 USD, +0.04 % of B).",
    );
    expect(view?.note).toContain("a move of the BTC price on the balance is in neither");
  });
});

describe("Scenario: flat", () => {
  it("no open position: Open 0.00000 BTC and Realized equals Day P&L", () => {
    const flat = { open_pnl_btc: 0, realized_pnl_btc: 0.000453, open_pnl_usd: 0, realized_pnl_usd: 20.7 };
    expect(pnlSplit(day(0.000453, flat))?.text).toBe("Realized +0.00045 BTC · Open 0.00000 BTC");
  });
  it("no split while either part is unknown", () => {
    expect(pnlSplit(null)).toBeNull();
    expect(pnlSplit(day(0.000453, { open_pnl_btc: null, realized_pnl_btc: null }))).toBeNull();
    expect(pnlSplit(account({ day_pnl_btc: null, open_pnl_btc: 0, realized_pnl_btc: null }))).toBeNull();
  });
});

describe("the week meter", () => {
  it("runs from −1.5 % to +3 % of B, warns at 75 % of the weekly drawdown, and shows the distances in BTC", () => {
    const view = weekMeter(week(-0.0183068));
    expect(view.minLabel).toBe("drawdown −1.5 %");
    expect(view.maxLabel).toBe("goal +3 %");
    expect(view.state).toBe("warn");
    expect(view.text).toBe("⚠ 75 % of the weekly drawdown");
    expect(view.pct).toBe("−1.13 % of B");
    expect(view.btc).toBe("−0.01831 BTC");
    expect(view.distance).toBe("0.06712 BTC to the goal · 0.00610 BTC to the drawdown");
    expect(weekMeter(week(-0.02440897)).text).toBe(
      "Weekly drawdown reached: no entries until Sunday 21:00 BRT (Monday 00:00 UTC)",
    );
    expect(weekMeter(week(0.00976359)).text).toBe("20 % of the weekly goal");
    expect(weekMeter(week(0.04881794)).text).toBe("Weekly goal reached");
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
        "at the exchange's 3.09 % rate; a slice is B ÷ 5. Fixed at 1.62726477 BTC at the 00:00 book: " +
        "the targets and drawdowns are in % of it, in BTC.",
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

  it("half size on a quiet day (#214): ½ size · weekend next to B, a slice of B ÷ 10", () => {
    const view = balanceView(account({ size_factor: 0.5, size_reason: "weekend" }));
    expect(view.size?.text).toBe("½ size · weekend");
    expect(view.size?.note).toBe(
      "Today is a weekend (UTC): each slice is B ÷ 10 instead of B ÷ 5. The daily and weekly limits stay on the full B.",
    );
    expect(view.bNote).toContain("a slice is B ÷ 10 today (half size on a quiet day).");
    expect(balanceView(account({ size_factor: 0.5, size_reason: "year-end" })).size?.note).toContain(
      "the year-end window (24 Dec – 1 Jan)",
    );
    expect(balanceView(account({ size_factor: 0.5, size_reason: "holiday" })).size?.text).toBe("½ size · holiday");
  });

  it("full size, or no B: nothing next to B", () => {
    expect(balanceView(account()).size).toBeNull();
    expect(balanceView(account({ size_factor: null, size_reason: null })).size).toBeNull();
    expect(balanceView(null).size).toBeNull();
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
    expect(parseAccountMessage(wrap("account", { ...account(), day_pnl_btc: "0" }))).toMatchObject({ ok: false, reason: "malformed" });
    expect(parseAccountMessage(wrap("account", { ...account(), size_reason: "sunday" }))).toMatchObject({ ok: false, reason: "malformed" });
    expect(parseAccountMessage(wrap("account", { ...account(), size_factor: 0.5, size_reason: "year-end" })).ok).toBe(true);
    expect(parseAccountMessage(wrap("regime", { ...regime(), regime: "sideways" }))).toMatchObject({ ok: false });
    expect(parseAccountMessage(wrap("orders", {}))).toMatchObject({ ok: false, reason: "unknown-type" });
    expect(parseAccountMessage(wrap("day_range", {}))).toMatchObject({ ok: false, reason: "unknown-type" });
    expect(parseAccountMessage("{")).toMatchObject({ ok: false, reason: "malformed" });
  });
});
