// #114: every time on the screen in BRT (UTC−3), whatever the device's zone; the wire stays UTC.
import { expect, test } from "@playwright/test";
import { account, fakeServer, LEVELS, NOW, regime } from "./fixtures";

// The device is in Tokyo (UTC+9): nothing on the page may follow it.
test.use({ timezoneId: "Asia/Tokyo" });

const CANDLE = Date.UTC(2026, 11, 18, 0, 0) / 1000; // a 5-minute candle at 2026-12-18T00:00:00Z

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const walls = {
    regime: "positive" as const,
    flip: 98_000,
    spot: 98_620,
    distance: 620,
    distance_pct: 0.63,
    computed_at: new Date(NOW * 1000).toISOString(),
    expiry: "2026-12-19T08:00:00.000Z",
    reason: null,
  };
  await fakeServer(page, [], LEVELS, undefined, { welcome: [account(), regime(walls)] });
  await page.goto("/?test");
});

test("Scenario: a trade in BRT", async ({ page }) => {
  // Given a trade at 13:59:30 UTC (the fake server's welcome)
  const tape = page.getByTestId("tape-big");
  // Then the row shows its minute and second (#349: mm:ss.s, the same in BRT and UTC), and its
  // name and tooltip the BRT time, the tooltip the exact UTC time too
  await expect(tape.locator("thead th").nth(2)).toHaveText("mm:ss");
  await expect(tape.locator("thead th").nth(2)).toHaveAttribute("title", "Minutes and seconds, BRT");
  const row = tape.locator("tbody tr").first();
  await expect(row.getByTestId("tape-time")).toHaveText(/^59:30\.\d$/);
  await expect(row).toHaveAttribute("aria-label", /, 10:59:30\.\d{3} BRT$/);
  await expect(row).toHaveAttribute("title", /10:59:30\.\d{3} BRT \(2026-12-18 13:59:30\.\d{3} UTC\)$/);
});

test("Scenario: the chart axis in BRT", async ({ page }) => {
  await expect(page.getByTestId("zone-5m")).toHaveText("BRT");
  await expect(page.getByTestId("chart-5m").getByRole("img", { name: /^5 min chart/ })).toHaveAttribute("aria-label", /time in BRT/);
  // Given a 5-minute candle opening at 2026-12-18T00:00:00Z
  await page.waitForFunction(() => window.__adlCharts?.["5m"] && window.__adlCharts["30s"]);
  const labels = await page.evaluate((t) => window.__adlCharts!["5m"]!.timeLabels(t), CANDLE);
  // Then the time axis and crosshair show 17/12 21:00
  expect(labels).toEqual({ crosshair: "17/12 21:00 BRT", day: "17/12 21:00", time: "21:00" });
  const seconds = await page.evaluate((t) => window.__adlCharts!["30s"]!.timeLabels(t), CANDLE + 30);
  expect(seconds.crosshair).toBe("17/12 21:00:30 BRT");
});

test("Scenario: UTC rules shown in both", async ({ page }) => {
  // Then the books reset reads "21:00 BRT (00:00 UTC)", and the 0DTE expiry "05:00 BRT (08:00 UTC)"
  // (#347: the expiry in the Gamma chip's popover, the server's clock in the Data chip's)
  await page.getByTestId("chip-gamma").click();
  await expect(page.getByTestId("regime-expiry")).toHaveText("0DTE expiry 05:00 BRT (08:00 UTC)");
  // and the server's clock, from its last message, in BRT with the exact UTC in the tooltip
  await page.getByTestId("chip-data").click();
  await expect(page.getByTestId("server-clock")).toHaveText("11:00:00 BRT");
  await expect(page.getByTestId("server-clock")).toHaveAttribute("title", "Server time 2026-12-18 14:00:00.000 UTC");
  // the books reset, on the Performance page
  await page.getByTestId("nav-performance").click();
  await expect(page.getByTestId("books-reset")).toHaveText("Books reset 21:00 BRT (00:00 UTC)");
});
