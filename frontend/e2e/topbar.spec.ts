import { expect, test } from "@playwright/test";
import { account, fakeServer, LEVELS, regime } from "./fixtures";

// B = 74,366 USD (#152: 10 % of 22,979 USD at a 3.09 % initial-margin rate), fixed at 1.62726477 BTC
// at the index 45,700 (#168); the day −0.0061023 BTC (−278.88 USD at the index)
const DAY = {
  connected: true,
  status: null,
  environment: "testnet",
  balance: 22_700.12,
  balance_coin: 0.2298,
  b: 74_366,
  margin_band_pct: 0.1,
  im_rate: 0.0309,
  day_pnl: -278.88,
  week_pnl: -278.88,
  day_pnl_pct: -0.37501,
  week_pnl_pct: -0.37501,
  day_limit_usd: -371.83,
  day_target_usd: 743.66,
  week_limit_usd: -1115.49,
  week_goal_usd: 2230.98,
  to_day_target: 1022.54,
  to_day_limit: 92.95,
  to_week_goal: 2509.86,
  to_week_limit: 836.61,
  b_btc: 1.62726477,
  index_usd: 45_700,
  day_pnl_btc: -0.0061023,
  week_pnl_btc: -0.0061023,
  day_limit_btc: -0.00813632,
  day_target_btc: 0.01627265,
  week_limit_btc: -0.02440897,
  week_goal_btc: 0.04881794,
  to_day_target_btc: 0.02237495,
  to_day_limit_btc: 0.00203402,
  to_week_goal_btc: 0.05492024,
  to_week_limit_btc: 0.01830667,
  day_limit_reached: false,
  missing: [],
  flags: [],
  as_of: "2026-12-18T14:00:00.000Z",
};
const NEGATIVE = { regime: "negative" as const, flip: 99_100, spot: 98_620, distance: -480, distance_pct: -0.4844, reason: null };

test("Scenario: the day against its limits", async ({ page }) => {
  // Given B = 74,366 USD (1.62726477 BTC) and a day P&L of −0.0061023 BTC
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  await page.goto("/");
  // Then the bar shows −0.00610 BTC first, ≈ −278.88 USD, −0.38 % of B, amber, "drawdown −0.5 %",
  // and the distances in BTC (#168)
  const card = page.getByTestId("day-pnl");
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("−0.00610 BTC");
  await expect(page.getByTestId("day-pnl-usd")).toHaveText("≈ −278.88 USD");
  await expect(page.getByTestId("day-pnl-pct")).toHaveText("−0.38 % of B");
  await expect(card).toHaveAttribute("data-state", "warn");
  await expect(page.getByTestId("day-pnl-text")).toHaveText("⚠ 75 % of the daily drawdown");
  await expect(page.getByTestId("day-pnl-distance")).toHaveText("0.02237 BTC to the target · 0.00203 BTC to the drawdown");
  await expect(card).toContainText("drawdown −0.5 %");
  // amber: the warn token, #FF9F43
  await expect(page.getByTestId("day-pnl-text")).toHaveCSS("color", "rgb(255, 159, 67)");
  await expect(page.getByTestId("budget")).toHaveText("B 74.4K · 10 % band");
  await expect(page.getByTestId("week-pnl-distance")).toHaveText("0.05492 BTC to the goal · 0.01831 BTC to the drawdown");
  await expect(page.getByRole("meter", { name: /Day P&L −0.00610 BTC \(≈ −278.88 USD\)/ })).toBeVisible();
});

test("Scenario: the split", async ({ page }) => {
  // Given Day P&L +0.000453 BTC and an open short with +0.000724 BTC unrealized (#168: in BTC)
  const split = {
    ...DAY,
    day_pnl_btc: 0.000453,
    day_pnl: 20.7,
    day_pnl_pct: 0.0278,
    open_pnl_btc: 0.000724,
    realized_pnl_btc: -0.000271,
    open_pnl_usd: 33.1,
    realized_pnl_usd: -12.4,
    open_pnl_pct: 0.0445,
    realized_pnl_pct: -0.0167,
  };
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(split), regime(NEGATIVE)] });
  await page.goto("/");
  // Then the top bar shows Realized −0.00027 BTC · Open +0.00072 BTC under the total
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("+0.00045 BTC");
  await expect(page.getByTestId("day-pnl-usd")).toHaveText("≈ +20.70 USD");
  const line = page.getByTestId("day-pnl-split");
  await expect(line).toHaveText("Realized −0.00027 BTC · Open +0.00072 BTC");
  await expect(line).toHaveAttribute("title", /Realized −0\.00027 BTC \(≈ −12\.40 USD, −0\.02 % of B\) · Open \+0\.00072 BTC/);
  await expect(line).toHaveAttribute("title", /BTC price on the balance is in neither/);
});

test("Scenario: flat", async ({ page }) => {
  // Given no open position
  const flat = {
    ...DAY,
    open_pnl_btc: 0,
    realized_pnl_btc: -0.0061023,
    open_pnl_usd: 0,
    realized_pnl_usd: -278.88,
    open_pnl_pct: 0,
    realized_pnl_pct: -0.375,
  };
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(flat), regime(NEGATIVE)] });
  await page.goto("/");
  // Then Open shows 0.00000 BTC and Realized equals Day P&L
  await expect(page.getByTestId("day-pnl-split")).toHaveText("Realized −0.00610 BTC · Open 0.00000 BTC");
});

test("a deposit seen in the balance is flagged on the bar, with the weekly goal", async ({ page }) => {
  const flag = "Deposit of +0.010000 BTC (+980.00 USD) at 2026-12-18 13:05 UTC with no position open: kept out of the P&L";
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ ...DAY, flags: [flag] }), regime(NEGATIVE)],
  });
  await page.goto("/");
  await expect(page.getByTestId("account-flag")).toContainText("kept out of the P&L");
  await expect(page.getByTestId("week-pnl")).toContainText("goal +3 %");
});

test("a late book (#123): B · late, 11:39 BRT, with why in the tooltip", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ ...DAY, book_late: true, book_taken_at: "2026-12-18T14:39:02.000Z" }), regime(NEGATIVE)],
  });
  await page.goto("/");
  const late = page.getByTestId("book-late");
  await expect(late).toHaveText("B · late, 11:39 BRT");
  await expect(late).toHaveAttribute("title", /not in the day's P&L/);
  await expect(page.getByTestId("budget")).toContainText("B 74.4K");
});

test("an on-time book shows no late mark", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  await page.goto("/");
  await expect(page.getByTestId("budget")).toContainText("B 74.4K");
  await expect(page.getByTestId("book-late")).toHaveCount(0);
  await expect(page.getByTestId("budget-size")).toHaveCount(0);
});

test("half size on a quiet day (#214): ½ size · weekend next to B", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ ...DAY, size_factor: 0.5, size_reason: "weekend" }), regime(NEGATIVE)],
  });
  await page.goto("/");
  await expect(page.getByTestId("budget")).toHaveText("B 74.4K · 10 % band · ½ size · weekend");
  await expect(page.getByTestId("budget-size")).toHaveAttribute("title", /each slice is B ÷ 10/);
});

test("Scenario: no key", async ({ page }) => {
  // Given no API key
  await fakeServer(page);
  await page.goto("/");
  // Then the bar says "account not connected" and the rest of the page works
  await expect(page.getByTestId("balance")).toHaveText("account not connected");
  await expect(page.getByTestId("day-pnl-text")).toContainText("Unavailable");
  await expect(page.getByTestId("regime")).toHaveText("Unknown");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect(page.getByTestId("stream-state")).toContainText("Live");
});

test("a key that can trade is refused: read-only key needed", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ status: "account not connected: read-only key needed" }), regime()],
  });
  await page.goto("/");
  await expect(page.getByTestId("balance")).toHaveText("account not connected");
  await expect(page.getByTestId("balance-card")).toContainText("read-only key needed");
  await expect(page.getByTestId("balance-card")).not.toContainText("read_write");
});

test("Scenario: the gamma regime", async ({ page }) => {
  // Given the flip is 99,100 and the price 98,620
  const accounts: NonNullable<Parameters<typeof fakeServer>[4]>["sockets"] = [];
  await fakeServer(page, [], LEVELS, undefined, { sockets: accounts });
  await page.goto("/");
  await expect(page.getByTestId("regime")).toHaveText("Unknown");
  accounts.at(-1)!.send(regime(NEGATIVE));
  // Then the regime card shows "▼ NEGATIVE", "flip 99,100" and "spot 480 below the flip (−0.48 %)"
  await expect(page.getByTestId("regime")).toHaveText("▼ NEGATIVE");
  await expect(page.getByTestId("regime-flip")).toHaveText("flip 99,100");
  await expect(page.getByTestId("regime-spot")).toHaveText("spot 480 below the flip (−0.48 %)");
  // the card's border turns orange too
  await expect(page.getByTestId("regime-card")).toHaveCSS("border-top-color", "rgb(255, 159, 67)");
});

test("bad day: at the drawdown, flat until 21:00 BRT (00:00 UTC)", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [
      account({
        ...DAY,
        day_pnl_btc: -0.00813632,
        day_pnl: -371.83,
        day_pnl_pct: -0.5,
        to_day_limit_btc: 0,
        to_day_limit: 0,
        day_limit_reached: true,
      }),
      regime(),
    ],
  });
  await page.goto("/");
  await expect(page.getByTestId("day-pnl-text")).toHaveText("Daily drawdown reached: flat until 21:00 BRT (00:00 UTC)");
  await expect(page.getByTestId("day-pnl")).toHaveAttribute("data-state", "limit");
});

test("desktop: the top bar's eight cards (the trading mode's, #227; the Auto switch, #270) in one row, the range and open-trade cards open the middle column", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  await page.goto("/");
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("−0.00610 BTC");
  const tops = await page
    .getByTestId("top-bar")
    .locator(":scope > section")
    .evaluateAll((cards) => cards.map((c) => Math.round(c.getBoundingClientRect().top)));
  expect(tops).toHaveLength(8);
  expect(new Set(tops).size).toBe(1);
  // one range card: #28's, from the `sigma` message; the open trade under it
  await expect(page.getByTestId("day-range")).toHaveCount(1);
  await expect(page.getByTestId("day-range")).toContainText("98,580");
  await expect(page.getByTestId("open-trade")).toContainText("No open trade");
  const range = await page.getByTestId("day-range").boundingBox();
  const trade = await page.getByTestId("open-trade").boundingBox();
  expect(trade!.y).toBeGreaterThan(range!.y);
  // the whole top bar is in the first screen, no scrolling
  const bar = await page.getByTestId("top-bar").boundingBox();
  expect(bar!.y + bar!.height).toBeLessThan(1000);
});

test("phone: the top bar with the gamma card, no horizontal scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  await page.goto("/");
  await expect(page.getByTestId("regime")).toHaveText("▼ NEGATIVE");
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("−0.00610 BTC");
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
  const bar = await page.getByTestId("top-bar").boundingBox();
  const chart = await page.getByTestId("chart-5m").boundingBox();
  expect(chart!.y).toBeGreaterThan(bar!.y + bar!.height - 1); // the charts are under the top bar
  const gamma = await page.getByTestId("regime-card").boundingBox();
  expect(gamma!.width).toBeGreaterThan(300); // the gamma card spans the phone's width
});
