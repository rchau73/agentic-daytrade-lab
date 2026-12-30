// #179: the defended levels and shadow trades on the charts, the "Shadow" switch, and the Detail
// page's live vs shadow filter, against the mocked API (e2e/fixtures.ts) and `GET /api/shadow`
// (src/lib/shadow.fixture.ts). What a chart drew is read from its test hook.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { account, fakeServer, LEVELS, regime } from "./fixtures";
import { directionDecision, SHADOW_DAY, shadowTrade } from "../src/lib/shadow.fixture";

const journal: unknown = JSON.parse(readFileSync(new URL("../src/lib/journal.fixture.json", import.meta.url), "utf8"));

// The books' day: −0.0061023 BTC (−278.88 USD at the index). A shadow trade never changes it.
const DAY = {
  connected: true,
  status: null,
  environment: "testnet",
  balance: 22_700.12,
  balance_coin: 0.2298,
  b: 74_366,
  day_pnl: -278.88,
  week_pnl: -278.88,
  day_pnl_pct: -0.37501,
  week_pnl_pct: -0.37501,
  b_btc: 1.62726477,
  index_usd: 45_700,
  day_pnl_btc: -0.0061023,
  week_pnl_btc: -0.0061023,
  missing: [],
  as_of: "2026-12-18T14:00:00.000Z",
};

async function shadow(page: Page, chart = "5m") {
  return page.evaluate((name) => window.__adlCharts?.[name]?.shadow() ?? null, chart);
}

test("Scenario: defended levels and a shadow trade, the Shadow switch, never in the P&L", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime()] });
  const asked: string[] = [];
  await page.route("**/api/shadow?*", (route) => {
    asked.push(new URL(route.request().url()).searchParams.get("date") ?? "");
    return route.fulfill({ json: SHADOW_DAY });
  });
  await page.route("**/api/journal?*", (route) => route.fulfill({ json: journal as object }));
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  expect(asked[0]).toBe(new Date().toISOString().slice(0, 10)); // today (UTC)

  // Then every chart draws the levels with their score badges
  await expect.poll(async () => (await shadow(page))?.levels.map((l) => l.badge)).toEqual([
    "S 98,560 · 74 · entered",
    "R 98,640 · 55 · skipped",
    "S 98,580 · 61 · new",
  ]);
  expect((await shadow(page, "1h"))?.levels).toHaveLength(3);
  // and the 5 min and 30 s charts the shadow trade, at its exact prices, labelled Shadow
  const drawn = (await shadow(page))!;
  expect(drawn.marks.map((m) => [m.text, m.price, m.shape])).toEqual([
    ["Shadow E", 98_575, "arrowUp"],
    ["Shadow partial", 98_625, "arrowDown"],
    ["Shadow break-even", 98_600, "arrowDown"],
  ]);
  expect(drawn.stops.map((s) => s.text)).toEqual(["Shadow stop", "Shadow stop (moved)"]);
  expect((await shadow(page, "15m"))?.marks).toEqual([]);
  // hovering a level shows its reason
  const tip = await page.evaluate(() => window.__adlCharts?.["5m"]?.tooltip("level-s-1") ?? null);
  expect(tip).toContain("absorption 41 BTC sold into it");
  // and so does focusing its chip (the keyboard's way to it)
  // (#347: the defended levels are a layer of "Layers ▾", listed under it)
  await page.getByTestId("layers").click();
  const chip = page.getByTestId("shadow-level-s-3");
  await expect(chip).toHaveText("S 98,580 · 61 · new");
  await chip.focus();
  await expect(page.locator("#shadow-reason-s-3")).toBeVisible();
  await expect(page.getByRole("img", { name: /the defended levels with their scores/ }).first()).toBeAttached();

  // And the P&L tiles are the books' alone
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("−0.00610 BTC");
  await expect(page.getByTestId("week-pnl-btc")).toHaveText("−0.00610 BTC");

  // When the owner turns "Shadow" off, the levels, the trade and the chips go
  const toggle = page.getByRole("button", { name: "Defended levels · shadow", exact: true });
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect.poll(async () => (await shadow(page))?.levels.length).toBe(0);
  expect((await shadow(page))?.marks).toEqual([]);
  await expect(page.getByTestId("shadow-levels")).toHaveCount(0);
  await expect(page.getByTestId("day-pnl-btc")).toHaveText("−0.00610 BTC");

  // The Detail page lists the shadow trade with its R and BTC, behind a live vs shadow filter
  await page.goto("/detail?date=2026-12-18&source=shadow");
  const row = page.getByTestId("shadow-trade-s-1");
  await expect(row).toContainText("Shadow ▲ Long");
  await expect(row.getByTestId("shadow-r")).toHaveText("+1.50 R");
  await expect(row.getByTestId("shadow-btc")).toHaveText("+0.000012 BTC");
  await expect(page.getByTestId("journal-table")).toHaveCount(0);
  await page.getByTestId("detail-source-live").click();
  await expect(page.getByTestId("journal-table")).toBeVisible();
  await expect(page.getByTestId("shadow-section")).toHaveCount(0);
  await expect(page.getByTestId("detail-source-live")).toHaveAttribute("aria-pressed", "true");
});

test("Scenario: the direction shadows beside the live decision on the Detail page (PRD v3.48)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(DAY), regime()] });
  const trade = shadowTrade({
    id: "SD-5992000",
    setup: "sigma defence",
    regime: "negative",
    sigma_level: "-1σ",
    sigma_band: "under 0.5 width",
    result_r: -1,
    result_btc: -0.000005,
  });
  const aside = directionDecision({ setup: "phase A", side: null, verdict: "stand aside", opens: null });
  const day = { ...SHADOW_DAY, trades: [trade], decisions: [directionDecision(), aside] };
  await page.route("**/api/shadow?*", (route) => route.fulfill({ json: day }));
  await page.route("**/api/journal?*", (route) => route.fulfill({ json: journal as object }));
  await page.goto("/detail?date=2026-12-18&source=shadow");

  // The shadow trade, labelled shadow, with the split the review reads
  const row = page.getByTestId("shadow-trade-SD-5992000");
  await expect(row).toContainText("Shadow ▲ Long · σ defence (under 0.5 width, negative gamma)");
  await expect(row.getByTestId("shadow-btc")).toHaveText("−0.000005 BTC");
  // Both shadows' decisions beside the live one, at the same close
  const close = page.getByTestId("direction-2026-12-18T13:20:00.000Z");
  await expect(page.getByTestId("direction-shadows")).toContainText("places no order");
  await expect(close).toContainText("nothing");
  await expect(close.getByTestId("direction-sigma")).toHaveText("▲ buy · enter SD-5992000");
  await expect(close.getByTestId("direction-phase-a")).toHaveText("stand aside");
  await expect(close.getByTestId("direction-sigma-distance")).toHaveText("−1σ · 0.20 width · 4.6 bp");
});
