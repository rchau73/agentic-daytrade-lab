// #247, #257: the anchored volume profile on the 5 min and 30 s charts (never the 15 min or 1 h),
// its one "Volume profile" switch (remembered on the device, #218's storage), against the mocked API (e2e/fixtures.ts) and `GET
// /api/volume-profile`. What a chart drew is read from its test hook.
import { expect, test, type Page } from "@playwright/test";
import type { VolumeProfileData } from "../src/schema";
import { fakeServer, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

const PROFILE: VolumeProfileData = {
  asset: "BTC",
  as_of: iso(NOW),
  found: true,
  anchor_time: iso(NOW - 3 * 3600),
  anchor_price: 99_200,
  anchor_kind: "swing high",
  ranges_crossed: 1,
  close: 98_561,
  bin: 20,
  poc: 98_550,
  va_low: 98_520,
  va_high: 98_580,
  node_low: 98_520,
  node_high: 98_600,
  position: "inside",
  bins: [98_480, 98_500, 98_520, 98_540, 98_560, 98_580, 98_600].map((low, i) => {
    const volume = [1, 2, 6, 10, 7, 3, 1][i]!;
    return { low, high: low + 20, buy: volume * 0.6, sell: volume * 0.4, delta: volume * 0.2 };
  }),
};

async function drawn(page: Page, chart = "5m") {
  return page.evaluate((name) => window.__adlCharts?.[name]?.volumeProfile() ?? null, chart);
}

async function anchor(page: Page, chart: string) {
  return page.evaluate((name) => window.__adlCharts?.[name]?.volumeProfileAnchor() ?? null, chart);
}

test("Scenario: the 5 min and 30 s charts draw the anchored volume profile, one switch, remembered", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/volume-profile", (route) => route.fulfill({ json: PROFILE }));
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");

  // the histogram at the right edge, the POC line and the node band, on the 5 min chart only
  await expect.poll(async () => (await drawn(page))?.bars.length).toBe(7);
  const model = (await drawn(page))!;
  expect(model.poc).toBe(98_550);
  expect(model.node).toEqual({ low: 98_520, high: 98_600 });
  expect(model.bars.map((b) => b.share)).toEqual([0.1, 0.2, 0.6, 1, 0.7, 0.3, 0.1]);
  expect(model.tooltip).toContain("Volume profile from the swing high 99,200.0");
  await expect(page.getByTestId("vpvr-5m")).toHaveText("VPVR · POC 98,550.0 · node 98,520.0–98,600.0 · inside");

  // #257: the same profile on the 30 s chart; not on the 15 min or 1 h charts
  await expect.poll(async () => (await drawn(page, "30s"))?.bars.length).toBe(7);
  expect(await drawn(page, "30s")).toEqual(model);
  await expect(page.getByTestId("vpvr-30s")).toHaveText("VPVR · POC 98,550.0 · node 98,520.0–98,600.0 · inside");
  for (const tf of ["15m", "1h"]) {
    expect((await drawn(page, tf))?.bars ?? []).toEqual([]);
    await expect(page.getByTestId(`vpvr-${tf}`)).toHaveCount(0);
  }
  // the anchor (3 h back): a dotted line on the 5 min chart (opens on 6 h); off the 30 s chart's
  // left edge (it opens on 1 h), so a tag there instead of a line at a wrong time
  await expect.poll(async () => typeof (await anchor(page, "5m"))).toBe("object");
  expect((await anchor(page, "5m")) as { x: number }).toHaveProperty("x");
  await expect.poll(() => anchor(page, "30s")).toBe("left");

  // the switch hides it, and the choice is remembered across a reload
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  const toggle = page.getByRole("button", { name: "Volume profile" });
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await toggle.click();
  await expect.poll(async () => (await drawn(page))?.bars.length).toBe(0);
  await expect.poll(async () => (await drawn(page, "30s"))?.bars.length).toBe(0);
  await expect(page.getByTestId("vpvr-5m")).toHaveCount(0);
  await expect(page.getByTestId("vpvr-30s")).toHaveCount(0);
  expect(await anchor(page, "30s")).toBeNull();
  await page.reload();
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect(page.getByTestId("close-30s")).not.toHaveText("–");
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await expect(page.getByRole("button", { name: "Volume profile" })).toHaveAttribute("aria-pressed", "false");
  expect((await drawn(page))?.bars).toEqual([]);
  expect((await drawn(page, "30s"))?.bars).toEqual([]);
  await expect(page.getByTestId("vpvr-30s")).toHaveCount(0);
});
