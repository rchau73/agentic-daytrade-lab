import { describe, expect, it } from "vitest";
import type { AccountData, RegimeData } from "../schema";
import {
  AccountStore,
  balanceView,
  dayMeter,
  formatB,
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
    balance: 1000,
    balance_coin: 0.0105,
    currency: "BTC",
    b: 200,
    band_pct: 0.2,
    day_pnl: 0,
    week_pnl: 0,
    day_pnl_b: 0,
    week_pnl_b: 0,
    open_pnl_usd: null,
    realized_pnl_usd: null,
    open_pnl_b: null,
    realized_pnl_b: null,
    day_limit: 1,
    day_target: 2,
    week_limit: 3,
    week_goal: null,
    day_limit_reached: false,
    missing: [],
    flags: [],
    book_late: false,
    book_taken_at: null,
    as_of: "2026-12-18T14:00:00.000Z",
    ...over,
  };
}

/** The P&L as the server sends it: USD and its share of B = 200. */
function day(usd: number, over: Partial<AccountData> = {}): AccountData {
  return account({ day_pnl: usd, day_pnl_b: usd / 200, ...over });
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
    expect(formatB(-0.75)).toBe("−0.75 B");
    expect(signed(-0.4844)).toBe("−0.48");
  });

  it("prices and balances group thousands", () => {
    expect(formatPrice(99_100)).toBe("99,100");
    expect(formatUsd(1034.5)).toBe("1,034.50 USD");
  });
});

describe("Scenario: the day against its limits", () => {
  it("B = 200 USD and a day P&L of −150 USD: −150.00 USD, −0.75 B, amber, loss limit −1 B", () => {
    const view = dayMeter(day(-150));
    expect(view.usd).toBe("−150.00 USD");
    expect(view.b).toBe("−0.75 B");
    expect(view.state).toBe("warn");
    expect(view.text).toBe("⚠ 75 % of the daily loss limit");
    expect(view.minLabel).toBe("loss limit −1 B");
    expect(view.maxLabel).toBe("target +2 B");
    expect(view.ariaLabel).toContain("⚠ 75 % of the daily loss limit");
  });
});

describe("the day meter's states", () => {
  it("a small loss is red, with its share of the limit", () => {
    const view = dayMeter(day(-60));
    expect(view.state).toBe("loss");
    expect(view.text).toBe("30 % of the daily loss limit");
  });

  it("just under 75 % is not amber yet, and never reads 75 %", () => {
    const view = dayMeter(day(-149.9));
    expect(view.state).toBe("loss");
    expect(view.text).toBe("74 % of the daily loss limit");
  });

  it("at the limit: flat until 21:00 BRT (00:00 UTC)", () => {
    expect(dayMeter(day(-200, { day_limit_reached: true })).text).toBe(
      "Daily loss limit reached: flat until 21:00 BRT (00:00 UTC)",
    );
    expect(dayMeter(day(-200, { day_limit_reached: true })).state).toBe("limit");
  });

  it("a gain shows its share of the daily target, and the target when reached", () => {
    const gain = dayMeter(day(84));
    expect(gain.state).toBe("gain");
    expect(gain.text).toBe("21 % of the daily target");
    expect(dayMeter(day(400)).state).toBe("target");
    expect(dayMeter(day(400)).text).toBe("Daily target reached: no new trades today");
  });

  it("the meter runs from −1 B to +2 B with zero a third of the way", () => {
    const view = dayMeter(day(-150));
    expect(view.zero).toBeCloseTo(1 / 3);
    expect(view.position).toBeCloseTo(0.25 / 3);
    expect(dayMeter(day(-1000)).position).toBe(0); // clamped
  });

  it("without B or the P&L the meter says it is unavailable", () => {
    const view = dayMeter(account({ b: null, day_pnl: null, day_pnl_b: null }));
    expect(view.state).toBe("unavailable");
    expect(view.usd).toBeNull();
    expect(view.text).toBe("Unavailable: no day P&L in B yet");
    expect(dayMeter(null).state).toBe("unavailable");
  });
});

describe("Scenario: the split", () => {
  it("Day P&L +20.70 USD and an open short with +33.10 USD unrealized: Realized −12.40 USD · Open +33.10 USD", () => {
    const view = pnlSplit(
      day(20.7, { open_pnl_usd: 33.1, realized_pnl_usd: -12.4, open_pnl_b: 0.1655, realized_pnl_b: -0.062 }),
    );
    expect(view?.text).toBe("Realized −12.40 USD · Open +33.10 USD");
    expect(view?.realized).toBe("Realized −12.40 USD");
    expect(view?.open).toBe("Open +33.10 USD");
  });
  it("the tooltip gives the B shares and why realized moves with the BTC price", () => {
    const view = pnlSplit(
      day(20.7, { open_pnl_usd: 33.1, realized_pnl_usd: -12.4, open_pnl_b: 0.1655, realized_pnl_b: -0.062 }),
    );
    expect(view?.note).toContain("Realized −12.40 USD (−0.06 B) · Open +33.10 USD (+0.17 B).");
    expect(view?.note).toContain("also carries the BTC price move on the balance");
  });
});

describe("Scenario: flat", () => {
  it("no open position: Open 0.00 USD and Realized equals Day P&L", () => {
    const view = pnlSplit(day(20.7, { open_pnl_usd: 0, realized_pnl_usd: 20.7, open_pnl_b: 0, realized_pnl_b: 0.1035 }));
    expect(view?.text).toBe("Realized +20.70 USD · Open 0.00 USD");
  });
  it("no split while either part is unknown", () => {
    expect(pnlSplit(null)).toBeNull();
    expect(pnlSplit(day(20.7, { open_pnl_usd: null, realized_pnl_usd: null }))).toBeNull();
    expect(pnlSplit(account({ day_pnl: null, open_pnl_usd: 0, realized_pnl_usd: null }))).toBeNull();
  });
});

describe("the week meter", () => {
  it("runs from −3 B to +3 B and warns at 75 % of the weekly loss limit", () => {
    const view = weekMeter(account({ week_pnl: -450, week_pnl_b: -2.25 }));
    expect(view.minLabel).toBe("loss limit −3 B");
    expect(view.maxLabel).toBe("+3 B");
    expect(view.state).toBe("warn");
    expect(view.text).toBe("⚠ 75 % of the weekly loss limit");
    expect(weekMeter(account({ week_pnl: -600, week_pnl_b: -3 })).text).toBe(
      "Weekly loss limit reached: no entries until Sunday 21:00 BRT (Monday 00:00 UTC)",
    );
    expect(weekMeter(account({ week_pnl: 120, week_pnl_b: 0.6 })).text).toBe("20 % of +3 B");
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

  it("connected: the balance, B and its DVOL band", () => {
    const view = balanceView(account());
    expect(view.balance).toBe("1,000.00 USD");
    expect(view.b).toBe("B 200.00 USD");
    expect(view.band).toBe("20 % DVOL band");
    expect(balanceView(account({ band_pct: null })).band).toBe("DVOL band unavailable");
    expect(balanceView(account()).late).toBeNull();
  });

  it("a late book (#123): B · late, 11:39 BRT, and why in the tooltip", () => {
    const view = balanceView(account({ book_late: true, book_taken_at: "2026-12-18T14:39:02.000Z" }));
    expect(view.b).toBe("B 200.00 USD");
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
    expect(store.account?.b).toBe(200);
    expect(store.regime?.regime).toBe("negative");
    expect(store.revision).toBe(2);
  });

  it("refuses another version, a bad body and an unknown type", () => {
    expect(parseAccountMessage(wrap("account", account(), 2))).toMatchObject({ ok: false, reason: "version" });
    expect(parseAccountMessage(wrap("account", { ...account(), day_limit: 0 }))).toMatchObject({ ok: false, reason: "malformed" });
    expect(parseAccountMessage(wrap("regime", { ...regime(), regime: "sideways" }))).toMatchObject({ ok: false });
    expect(parseAccountMessage(wrap("orders", {}))).toMatchObject({ ok: false, reason: "unknown-type" });
    expect(parseAccountMessage(wrap("day_range", {}))).toMatchObject({ ok: false, reason: "unknown-type" });
    expect(parseAccountMessage("{")).toMatchObject({ ok: false, reason: "malformed" });
  });
});
