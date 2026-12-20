// #180: the Research page against the mocked API (e2e/fixtures.ts). The answers are the server's
// own (src/lib/research.fixture.json, checked against the server by tests/test_analyst.py).
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { fakeServer } from "./fixtures";

const answers = JSON.parse(readFileSync(new URL("../src/lib/research.fixture.json", import.meta.url), "utf8")) as Record<
  "list" | "week" | "day",
  unknown
>;

test("Scenario: the owner opens a report from the list", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/analyst/reports", (route) => route.fulfill({ json: answers.list }));
  await page.route("**/api/analyst/reports/2026-12-20-week", (route) => route.fulfill({ json: answers.week }));

  await page.goto("/");
  await page.getByTestId("nav-research").click();
  await expect(page).toHaveURL(/\/research$/);
  await expect(page.getByTestId("nav-research")).toHaveAttribute("aria-current", "page");
  const list = page.getByTestId("research-list");
  await expect(list).toContainText("Week · 2026-12-14 to 2026-12-20");
  await expect(page.getByTestId("research-row-2026-12-17")).toContainText("✗ Check failed");

  await page.getByRole("link", { name: "Week · 2026-12-14 to 2026-12-20" }).click();
  await expect(page).toHaveURL(/\/research\?report=2026-12-20-week$/);
  await expect(page.getByTestId("research-check")).toContainText("✓ Check passed");
  await expect(page.getByTestId("research-proposal")).toContainText("proposal — needs the owner's approval");
  await expect(page.getByTestId("research-table-live")).toContainText("+0.227");
  await expect(page.getByTestId("research-table-shadow")).toContainText("defended level");

  await page.getByTestId("research-back").click();
  await expect(page).toHaveURL(/\/research$/);
  await expect(list).toBeVisible();
});

test("Scenario: the Research page shows BTC and markets (#217)", async ({ page }) => {
  const markets = JSON.parse(readFileSync(new URL("../src/lib/markets.fixture.json", import.meta.url), "utf8")) as {
    markets: unknown;
  };
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/analyst/reports", (route) => route.fulfill({ json: answers.list }));
  await page.route("**/api/research/markets", (route) => route.fulfill({ json: markets.markets }));

  await page.goto("/research");
  const section = page.getByTestId("markets");
  await expect(section).toContainText("As of the US close of 2026-12-18");
  await expect(page.getByTestId("markets-regime")).toContainText("Decoupled since 2026-12-18");
  await expect(page.getByTestId("markets-row-NASDAQ100")).toContainText("+0.49");
  await expect(page.getByTestId("markets-chart-NASDAQ100").locator("canvas").first()).toBeVisible();
  await expect(page.getByTestId("markets-multiples").getByRole("img")).toHaveCount(6);
});
