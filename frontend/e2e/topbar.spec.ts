import { expect, test } from "@playwright/test";
import { account, envelope, fakeServer, LEVELS, regime } from "./fixtures";

// #347 (design "Cockpit"): the eight header cards became the status strip's chips; each opens a
// popover with what its card said. What moved to the Performance page is checked there.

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
  // the chip: the figure, a bar from the drawdown to the target, and how far along it is
  await expect(page.getByTestId("chip-pnl-btc")).toHaveText("−0.00610 BTC");
  await expect(page.getByTestId("chip-pnl-progress")).toHaveText("⚠ 75 % of drawdown");
  await expect(page.getByTestId("chip-pnl-progress")).toHaveCSS("color", "rgb(255, 159, 67)");
  // Then its popover shows −0.00610 BTC first, ≈ −278.88 USD, −0.38 % of B, amber, "drawdown −0.5 %"
  const chip = page.getByTestId("chip-pnl");
  await expect(chip).toHaveAttribute("aria-expanded", "false");
  await chip.click();
  await expect(chip).toHaveAttribute("aria-expanded", "true");
  const card = page.getByTestId("day-pnl");
  await expect(card).toBeVisible();
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("−0.00610 BTC");
  await expect(page.getByTestId("day-pnl-usd")).toHaveText("≈ −278.88 USD");
  await expect(page.getByTestId("day-pnl-pct")).toHaveText("−0.38 % of B");
  await expect(card).toHaveAttribute("data-state", "warn");
  await expect(page.getByTestId("day-pnl-text")).toHaveText("⚠ 75 % of the daily drawdown");
  await expect(card).toContainText("drawdown −0.5 %");
  // amber: the warn token, #FF9F43
  await expect(page.getByTestId("day-pnl-text")).toHaveCSS("color", "rgb(255, 159, 67)");
  await expect(page.getByRole("meter", { name: /Day P&L −0.00610 BTC \(≈ −278.88 USD\)/ })).toBeVisible();
  await expect(page.getByTestId("week-pnl")).toBeVisible();
  // Escape closes it and gives the focus back to the chip
  await page.keyboard.press("Escape");
  await expect(card).toBeHidden();
  await expect(chip).toBeFocused();
  // the balance chip's popover: B and its band
  await page.getByTestId("chip-balance").click();
  await expect(page.getByTestId("budget")).toHaveText("B 74.4K · 10 % band");
  await expect(page.getByTestId("chip-balance-text")).toHaveText("22,700 USD");
  // the distances in BTC (#168) are on the Performance page, with the split (#347)
  await page.getByTestId("nav-performance").click();
  await expect(page.getByTestId("day-pnl-distance")).toHaveText("0.02237 BTC to the target · 0.00203 BTC to the drawdown");
  await expect(page.getByTestId("week-pnl-distance")).toHaveText("0.05492 BTC to the goal · 0.01831 BTC to the drawdown");
  await expect(page.getByTestId("today-b-note")).toContainText("B 74,366.00 USD: the full trade's notional");
  await expect(page.getByTestId("today-balance-coin")).toHaveText("0.2298 BTC");
});

test("Scenario: the split, on the Performance page", async ({ page }) => {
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
  await expect(page.getByTestId("chip-pnl-btc")).toHaveText("+0.00045 BTC");
  await expect(page.getByTestId("chip-pnl-progress")).toHaveText("2 % of target");
  await page.getByTestId("chip-pnl").click();
  await expect(page.getByTestId("day-pnl-usd")).toHaveText("≈ +20.70 USD");
  // Then the Performance page shows Realized −0.00027 BTC · Open +0.00072 BTC
  await page.getByTestId("to-performance").first().click();
  const line = page.getByTestId("day-pnl-split");
  await expect(line).toHaveText("Realized −0.00027 BTC · Open +0.00072 BTC");
  await expect(line).toHaveAttribute("title", /Realized −0\.00027 BTC \(≈ −12\.40 USD, −0\.02 % of B\) · Open \+0\.00072 BTC/);
  await expect(line).toHaveAttribute("title", /BTC price on the balance is in neither/);
  await expect(page.getByTestId("books-reset")).toHaveText("Books reset 21:00 BRT (00:00 UTC)");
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
  await page.goto("/performance");
  // Then Open shows 0.00000 BTC and Realized equals Day P&L
  await expect(page.getByTestId("day-pnl-split")).toHaveText("Realized −0.00610 BTC · Open 0.00000 BTC");
});

test("a deposit seen in the balance is flagged in its popover, with the weekly goal", async ({ page }) => {
  const flag = "Deposit of +0.010000 BTC (+980.00 USD) at 2026-12-18 13:05 UTC with no position open: kept out of the P&L";
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ ...DAY, flags: [flag] }), regime(NEGATIVE)],
  });
  await page.goto("/");
  await page.getByTestId("chip-balance").click();
  await expect(page.getByTestId("account-flag")).toContainText("kept out of the P&L");
  await page.getByTestId("chip-pnl").click();
  await expect(page.getByTestId("account-flag")).toBeHidden(); // one popover at a time
  await expect(page.getByTestId("week-pnl")).toContainText("goal +3 %");
});

test("a late book (#123): B · late, 11:39 BRT, with why in the tooltip", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ ...DAY, book_late: true, book_taken_at: "2026-12-18T14:39:02.000Z" }), regime(NEGATIVE)],
  });
  await page.goto("/");
  await page.getByTestId("chip-balance").click();
  const late = page.getByTestId("book-late");
  await expect(late).toHaveText("B · late, 11:39 BRT");
  await expect(late).toHaveAttribute("title", /not in the day's P&L/);
  await expect(page.getByTestId("budget")).toContainText("B 74.4K");
});

test("an on-time book shows no late mark", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  await page.goto("/");
  await page.getByTestId("chip-balance").click();
  await expect(page.getByTestId("budget")).toContainText("B 74.4K");
  await expect(page.getByTestId("book-late")).toHaveCount(0);
  await expect(page.getByTestId("budget-size")).toHaveCount(0);
});

test("half size on a quiet day (#214): USD · ½ size on the chip, ½ size · weekend next to B", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ ...DAY, size_factor: 0.5, size_reason: "weekend" }), regime(NEGATIVE)],
  });
  await page.goto("/");
  await expect(page.getByTestId("chip-balance-text")).toHaveText("22,700 USD · ½ size");
  await page.getByTestId("chip-balance").click();
  await expect(page.getByTestId("budget")).toHaveText("B 74.4K · 10 % band · ½ size · weekend");
  await expect(page.getByTestId("budget-size")).toHaveAttribute("title", /each slice is B ÷ 10/);
});

test("Scenario: no key", async ({ page }) => {
  // Given no API key
  await fakeServer(page);
  await page.goto("/");
  // Then the strip says "Not connected" and the rest of the page works
  await expect(page.getByTestId("chip-balance-text")).toHaveText("Not connected");
  await page.getByTestId("chip-balance").click();
  await expect(page.getByTestId("balance")).toHaveText("account not connected");
  await expect(page.getByTestId("chip-pnl-progress")).toHaveText("–");
  await page.getByTestId("chip-pnl").click();
  await expect(page.getByTestId("day-pnl-text")).toContainText("Unavailable");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect(page.getByTestId("stream-state")).toContainText("Live");
});

test("#347: the Gamma chip follows the walls the charts draw, never 'Unknown, no walls yet' beside them", async ({ page }) => {
  // Given the charts draw the walls (regime negative, flip 98,700) and the account stream's regime
  // says no walls yet (as it did before its first wall-file read)
  await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("chip-gamma-text")).toHaveText("▼ Negative · flip 98,700");
  await page.getByTestId("chip-gamma").click();
  await expect(page.getByTestId("regime")).toHaveText("▼ NEGATIVE");
  await expect(page.getByTestId("regime-card")).not.toContainText("No walls");
});

test("a key that can trade is refused: read-only key needed", async ({ page }) => {
  await fakeServer(page, [], LEVELS, undefined, {
    welcome: [account({ status: "account not connected: read-only key needed" }), regime()],
  });
  await page.goto("/");
  await page.getByTestId("chip-balance").click();
  await expect(page.getByTestId("balance")).toHaveText("account not connected");
  await expect(page.getByTestId("balance-card")).toContainText("read-only key needed");
  await expect(page.getByTestId("balance-card")).not.toContainText("read_write");
});

test("Scenario: the gamma regime", async ({ page }) => {
  // Given no walls on the charts yet, the flip is 99,100 and the price 98,620 (the account's regime)
  const accounts: NonNullable<Parameters<typeof fakeServer>[4]>["sockets"] = [];
  await fakeServer(page, [], { ...LEVELS, walls: [] }, undefined, { sockets: accounts });
  await page.goto("/");
  await expect(page.getByTestId("chip-gamma-text")).toHaveText("Unknown");
  accounts.at(-1)!.send(regime(NEGATIVE));
  // Then the chip shows "▼ Negative · flip 99,100", its popover "spot 480 below the flip (−0.48 %)"
  await expect(page.getByTestId("chip-gamma-text")).toHaveText("▼ Negative · flip 99,100");
  await page.getByTestId("chip-gamma").click();
  await expect(page.getByTestId("regime")).toHaveText("▼ NEGATIVE");
  await expect(page.getByTestId("regime-flip")).toHaveText("flip 99,100");
  await expect(page.getByTestId("regime-spot")).toHaveText("spot 480 below the flip (−0.48 %)");
  // the chip's border turns orange too
  await expect(page.getByTestId("chip-gamma")).toHaveCSS("border-top-color", "rgb(255, 159, 67)");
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
  await expect(page.getByTestId("chip-pnl-progress")).toHaveText("Drawdown reached");
  await page.getByTestId("chip-pnl").click();
  await expect(page.getByTestId("day-pnl-text")).toHaveText("Daily drawdown reached: flat until 21:00 BRT (00:00 UTC)");
  await expect(page.getByTestId("day-pnl")).toHaveAttribute("data-state", "limit");
});

test("Scenario: the charts start near the top", async ({ page }) => {
  // Given a 1600x1000 window
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  // When the Overview loads
  await page.goto("/");
  await expect(page.getByTestId("chip-pnl-btc")).toHaveText("−0.00610 BTC");
  // Then the strip is one row about 56 px tall
  const strip = (await page.getByTestId("status-strip").boundingBox())!;
  expect(strip.height).toBeLessThanOrEqual(64);
  const tops = await page
    .getByTestId("status-strip")
    .locator(":scope > *")
    .evaluateAll((chips) => chips.map((c) => Math.round(c.getBoundingClientRect().top)));
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThan(10);
  // the first chart's top is under 120 px
  const five = (await page.getByTestId("chart-5m").boundingBox())!;
  expect(five.y).toBeLessThan(120);
  // and the DOM and the tapes start above the fold, right of the charts: DOM, then T&T
  const thirty = (await page.getByTestId("chart-30s").boundingBox())!;
  const dom = (await page.getByTestId("dom").boundingBox())!;
  const big = (await page.getByTestId("tape-big").boundingBox())!;
  const small = (await page.getByTestId("tape-small").boundingBox())!;
  expect(thirty.x).toBeGreaterThan(five.x + five.width - 1);
  expect(dom.x).toBeGreaterThan(thirty.x + thirty.width - 1);
  expect(big.x).toBeGreaterThan(dom.x + dom.width - 1);
  for (const box of [dom, big, small]) expect(box.y).toBeLessThan(1000);
  // the design's ~212 px tapes as the nearest whole columns of the panel grid (3 of 24 from
  // 1600 px: about 189 px), and #390 (owner, 2026-12-28) the DOM 4 (about 256 px), default
  // sizes the owner can change (#156)
  expect(big.width).toBeGreaterThan(170);
  expect(big.width).toBeLessThan(230);
  expect(dom.width).toBeGreaterThan(230);
  expect(dom.width).toBeLessThan(280);
  // the Flow card under the 30 s chart
  const flow = (await page.getByTestId("flow-card").boundingBox())!;
  expect(flow.y).toBeGreaterThan(thirty.y + thirty.height - 1);
  await expect(page.getByTestId("day-range")).toContainText("98,580");
  // the bot's trade: flat
  await expect(page.getByTestId("chip-trade-text")).toHaveText("Flat");
  await page.getByTestId("chip-trade").click();
  await expect(page.getByTestId("open-trade")).toContainText("No open trade");
});

test("under 1280 px the columns wrap", async ({ page }) => {
  await page.setViewportSize({ width: 1100, height: 900 });
  await fakeServer(page);
  await page.goto("/");
  const five = (await page.getByTestId("chart-5m").boundingBox())!;
  const thirty = (await page.getByTestId("chart-30s").boundingBox())!;
  const dom = (await page.getByTestId("dom").boundingBox())!;
  expect(Math.abs(five.y - thirty.y)).toBeLessThan(2);
  expect(dom.y).toBeGreaterThan(five.y + 100); // on the next row
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
});

test("Scenario: a stale feed is never hidden", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("stream-state")).toContainText("Live");
  // Given the walls are past their C10 limit (2 min): 130 s old
  sockets.at(-1)!.send(
    envelope("freshness", { candles_30s: 5, walls: 130, flow: 0.2, flow_feed: "100ms", stream: "live", since: "2026-12-18T13:00:00.000Z" }),
  );
  // Then the Data chip is red and says "Walls 2 min"
  const text = page.getByTestId("chip-data-text");
  await expect(text).toContainText("Walls 2 min");
  await expect(text).toHaveAttribute("data-state", "stale");
  await expect(page.getByTestId("chip-data")).toHaveCSS("color", "rgb(255, 122, 118)");
  // its popover: one feed per row against its limit
  await page.getByTestId("chip-data").click();
  await expect(page.getByTestId("age-walls")).toHaveAttribute("data-state", "stale");
  await expect(page.getByTestId("age-walls")).toContainText("limit 2 min");
  await expect(page.getByTestId("age-candles_30s")).toHaveAttribute("data-state", "ok");
});

test("Scenario: a candle gap shows in the Data popover (#294)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/");
  await expect(page.getByTestId("stream-state")).toContainText("Live");
  // Given the recorder's 30 s candles have a 25-minute hole the backfill could not fill
  const candle_gap = { start: "2026-12-18T13:35:00.000Z", end: "2026-12-18T14:00:00.000Z", seconds: 1500 };
  sockets.at(-1)!.send(
    envelope("freshness", { candles_30s: 5, walls: 30, flow: 0.2, flow_feed: "100ms", stream: "live", since: "2026-12-18T13:00:00.000Z", candle_gap }),
  );
  // Then the Data popover names it, its length and its times in BRT
  await page.getByTestId("chip-data").click();
  await expect(page.getByTestId("candle-gap")).toHaveText("! Candle gap 25 min · 18/12 10:35–11:00 BRT");
});

test("phone: the strip wraps with no horizontal scroll, the charts under it", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime(NEGATIVE)] });
  await page.goto("/");
  await expect(page.getByTestId("chip-gamma-text")).toContainText("▼ Negative");
  await expect(page.getByTestId("chip-pnl-btc")).toHaveText("−0.00610 BTC");
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
  const bar = await page.getByTestId("status-strip").boundingBox();
  const chart = await page.getByTestId("chart-5m").boundingBox();
  expect(chart!.y).toBeGreaterThan(bar!.y + bar!.height - 1); // the charts are under the strip
  // every chip is a 44 px target
  const heights = await page
    .getByTestId("status-strip")
    .locator("button[aria-expanded]")
    .evaluateAll((buttons) => buttons.map((b) => b.getBoundingClientRect().height));
  for (const h of heights) expect(h).toBeGreaterThanOrEqual(44);
});
