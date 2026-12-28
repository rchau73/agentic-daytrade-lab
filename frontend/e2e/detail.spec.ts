// #154: the menu bar and the Detail page, against the mocked API (e2e/fixtures.ts). The journal
// is the server's own answer for trade 5992083 of 2026-12-18 (src/lib/journal.fixture.json,
// checked against the server by tests/test_monitor_journal.py).
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { fakeServer } from "./fixtures";

const journal: unknown = JSON.parse(
  readFileSync(new URL("../src/lib/journal.fixture.json", import.meta.url), "utf8"),
);

async function fakeJournal(page: Page) {
  const asked: string[] = [];
  await page.route("**/api/journal?*", (route) => {
    asked.push(new URL(route.request().url()).searchParams.get("date") ?? "");
    return route.fulfill({ json: journal as object });
  });
  return asked;
}

test("Scenario: the decision's evidence", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  const asked = await fakeJournal(page);
  await page.goto("/detail?date=2026-12-18");
  await expect(page.getByTestId("nav-detail")).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("detail-date")).toHaveValue("2026-12-18");
  expect(asked).toContain("2026-12-18");

  // the trade is a group that expands
  const toggle = page.getByTestId("trade-5992083-toggle");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(toggle).toContainText("avg entry 45,595.8");
  await expect(toggle).toContainText("−57.73 USD"); // net of fees (#215)
  await expect(page.getByTestId("trade-pnl")).toHaveAttribute("title", /^Net of fees: gross −43.06 USD, fees −14.67 USD/);
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");

  // the "Look to buy" row's evidence
  await page.getByTestId("row-Look to buy").getByRole("button").click();
  const evidence = page.getByTestId("evidence-Look to buy");
  for (const text of [
    "45,621.5 · 17:15 BRT",
    "Put 45,363.5–45,636.5",
    "▲ Positive gamma",
    "✓ go",
    "EMA 9",
    "45,650.2",
    "SMA 20",
    "45,702.8",
    "RSI 14",
    "38.6",
    "45,462.0 · swing low 16:50 BRT",
  ]) {
    await expect(evidence).toContainText(text);
  }

  // E1: buy 7,910 USD (its BTC) at 45,626.5 with its stop
  const e1 = page.getByTestId("row-E1");
  await expect(e1).toContainText("17:15:30");
  for (const text of ["▲ Buy", "45,626.5", "7,910", "0.1734", "45,462.0"]) {
    await expect(e1).toContainText(text);
  }
  // nothing on the page can send an order: no form, no POST
  await expect(page.locator("form")).toHaveCount(0);
});

test("Scenario: navigation", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await fakeJournal(page);
  let candleRequests = 0;
  page.on("request", (r) => {
    if (r.url().includes("/api/candles")) candleRequests += 1;
  });
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect(page.getByTestId("nav-overview")).toHaveAttribute("aria-current", "page");
  // the owner's view of the 5 min chart: a switch turned off, and the chart object itself
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "Swings" }).click();
  await page.evaluate(() => Object.assign(window.__adlCharts!["5m"]!, { kept: true }));
  const before = candleRequests;

  await page.getByTestId("nav-detail").click();
  await expect(page).toHaveURL(/\/detail$/);
  await expect(page.getByTestId("nav-detail")).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("overview")).toBeHidden();
  await expect(page.getByTestId("trade-5992083-toggle")).toBeVisible();

  // back from the keyboard: Overview keeps its charts and their state
  await page.getByTestId("nav-overview").focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId("overview")).toBeVisible();
  expect(await page.evaluate(() => (window.__adlCharts!["5m"] as unknown as { kept?: boolean }).kept)).toBe(true);
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await expect(page.getByRole("button", { name: "Swings" })).toHaveAttribute("aria-pressed", "false");
  expect(candleRequests).toBe(before);

  // Back and Forward move between the pages
  await page.goBack();
  await expect(page).toHaveURL(/\/detail$/);
  await page.route("**/api/performance?*", (route) => route.fulfill({ status: 503 }));
  await page.getByTestId("nav-performance").click();
  await expect(page.getByTestId("performance-page")).toContainText("Performance");
});
