import { expect, test } from "@playwright/test";
import { fakeServer, SESSION_TOKEN } from "./fixtures";

// #227 (PRD C12): the owner switches the bot to test mode from the top bar; the page asks first,
// saying what changes, and then shows TEST · NOT COUNTED in words on every page (#372: the words).
test("switching to test asks first, states the consequence, then shows the TEST · NOT COUNTED banner", async ({ page }) => {
  await fakeServer(page);
  const posted: unknown[] = [];
  const tokens: (string | undefined)[] = [];
  await page.route("**/api/settings/trading-mode", async (route) => {
    const request = route.request();
    if (request.method() === "POST") {
      posted.push(request.postDataJSON());
      tokens.push(request.headers()["x-adl-token"]); // #370: behind the monitor's write guard
      return route.fulfill({
        json: { mode: "test", source: "file", changed_at: "2026-12-18T14:00:00+00:00", by: "monitor top bar", problem: null, writable: true },
      });
    }
    return route.fulfill({ json: { mode: "counted", source: "default", changed_at: null, by: null, problem: null, writable: true } });
  });
  await page.goto("/");
  // #347: the switch is in the strip's "Auto · mode" popover
  await expect(page.getByTestId("chip-auto-text")).toContainText("Counted");
  await page.getByTestId("chip-auto").click();
  await expect(page.getByTestId("trading-mode-label")).toHaveText("Counted mode");
  await expect(page.getByTestId("test-mode-banner")).toHaveCount(0);
  await expect(page.getByTestId("day-pnl")).toHaveAttribute("aria-label", "Day P&L · counted only");

  await expect(page.getByTestId("trading-mode-toggle")).toHaveText("Switch to test (not counted)…");
  await page.getByTestId("trading-mode-toggle").click();
  const ask = page.getByRole("alertdialog");
  await expect(ask).toContainText("New trades will not count in your metrics; the open trade keeps its mode.");
  expect(posted).toEqual([]); // nothing written before the owner confirms
  await page.getByTestId("trading-mode-yes").click();

  await expect(page.getByTestId("trading-mode-label")).toHaveText("Test · not counted");
  await expect(page.getByTestId("test-mode-banner")).toContainText("TEST · NOT COUNTED");
  await expect(page.getByTestId("test-mode-banner")).toContainText("— real testnet orders that count in no book or limit");
  await expect(page.getByTestId("chip-auto-text")).toContainText("Test · not counted");
  await expect(page.getByTestId("trading-mode-toggle")).toHaveText("Switch to counted…");
  expect(posted).toEqual([{ mode: "test" }]);
  expect(tokens).toEqual([SESSION_TOKEN]);
});
