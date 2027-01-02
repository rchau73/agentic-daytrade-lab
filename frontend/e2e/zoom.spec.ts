// #218: each chart's zoom and the panel sizes survive a reload (and so a deploy), and "Reset
// layout" puts both back. Against the mocked API (e2e/fixtures.ts); the zoom is read from the
// chart's test hook (`window.__adlCharts[tf].view()`).
import { expect, test, type Page } from "@playwright/test";
import { bar, envelope, fakeServer, NOW } from "./fixtures";

async function open(page: Page) {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  return sockets;
}

const view = (page: Page, tf: string) => page.evaluate((name) => window.__adlCharts?.[name]?.view() ?? null, tf);
const saved = (page: Page) => page.evaluate(() => window.localStorage.getItem("adl.monitor.zoom.v1"));
const bars = (page: Page) =>
  page.evaluate(() => {
    const v = window.__adlCharts?.["5m"]?.view();
    const w = window.__adlCharts?.["5m"]?.paneWidth();
    return v && w ? w / v.barSpacing : null;
  });

/** The 5 min chart's drawing area, and the width of its price pane (left of the price axis). */
async function area(page: Page) {
  const box = (await page.getByTestId("chart-5m").getByRole("img", { name: /^5 min chart/ }).boundingBox())!;
  const pane = await page.evaluate(() => window.__adlCharts?.["5m"]?.paneWidth() ?? 0);
  return { ...box, pane };
}

/** The mouse wheel over the 5 min chart's candles, at the right edge so the last bar stays in
 * sight: up zooms in. Then a pause past the save's 300 ms. */
async function wheel(page: Page, dy: number) {
  const box = await area(page);
  await page.mouse.move(box.x + box.pane - 4, box.y + box.height / 4);
  await page.mouse.wheel(0, dy);
  await page.waitForTimeout(400);
}

const domSize = async (page: Page) => {
  const panel = page.getByTestId("panel-dom");
  return { w: Number(await panel.getAttribute("data-w")), h: Number(await panel.getAttribute("data-h")) };
};

test("Scenario: the zoom and a panel's size are back after a reload", async ({ page }) => {
  await open(page);
  await expect.poll(async () => (await view(page, "5m"))?.follow).toBe(true);
  const opening = (await view(page, "5m"))!;
  // Given I zoomed the 5 min chart in to about 40 bars
  for (let i = 0; i < 6 && ((await bars(page)) ?? 0) > 45; i++) await wheel(page, -120);
  const zoomed = (await view(page, "5m"))!;
  expect(zoomed.barSpacing).toBeGreaterThan(opening.barSpacing * 1.3);
  expect(zoomed.follow).toBe(true);
  // and made the DOM panel taller
  await page.getByRole("button", { name: "Resize the DOM" }).focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  expect(await domSize(page)).toEqual({ w: 4, h: 29 }); // #390: the DOM's default is 4 columns
  // saved once things are quiet
  await expect.poll(() => saved(page)).not.toBeNull();
  await expect
    .poll(() => page.evaluate(() => window.localStorage.getItem("adl.monitor.layout.v1") ?? ""))
    .toContain('"id":"dom","x":16,"y":0,"w":4,"h":29');

  // When I reload the page
  await page.reload();
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");

  // Then the same zoom and size are back
  await expect.poll(async () => (await view(page, "5m"))?.barSpacing ?? 0).toBeCloseTo(zoomed.barSpacing, 1);
  expect((await view(page, "5m"))!.follow).toBe(true);
  expect(await domSize(page)).toEqual({ w: 4, h: 29 });
  // the charts never zoomed open as before
  expect((await view(page, "30s"))!.follow).toBe(true);
});

test("Scenario: a chart following the live edge after a reload still follows a new candle, at its zoom", async ({ page }) => {
  const sockets = await open(page); // the market sockets, newest last, across reloads
  await expect.poll(async () => (await view(page, "5m"))?.follow).toBe(true);
  await wheel(page, -240);
  const zoomed = (await view(page, "5m"))!;
  await expect.poll(() => saved(page)).not.toBeNull();
  await page.reload();
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect.poll(async () => (await view(page, "5m"))?.barSpacing ?? 0).toBeCloseTo(zoomed.barSpacing, 1);
  const before = (await view(page, "5m"))!;

  // When a new 5 min candle arrives
  const next = Math.floor(NOW / 300) * 300 + 300;
  sockets.at(-1)!.send(envelope("candle", bar("5m", next, 98_700.5, false).candle));
  await expect(page.getByTestId("close-5m")).toHaveText("98,700.5");

  // Then the chart moved on with it: still following, same zoom, same room on the right
  const after = (await view(page, "5m"))!;
  expect(after.follow).toBe(true);
  expect(after.barSpacing).toBeCloseTo(before.barSpacing, 1);
  expect(after.rightOffset).toBeCloseTo(before.rightOffset, 1);
});

test("a chart parked on the past comes back on the same times", async ({ page }) => {
  await open(page);
  await expect.poll(async () => (await view(page, "5m"))?.follow).toBe(true);
  // drag the candles to the right: back in time, the last bar out of sight
  const box = await area(page);
  const y = box.y + box.height / 4;
  await page.mouse.move(box.x + box.pane * 0.1, y);
  await page.mouse.down();
  await page.mouse.move(box.x + box.pane * 0.9, y, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => (await view(page, "5m"))?.follow).toBe(false);
  const parked = (await view(page, "5m"))!;
  await expect.poll(async () => JSON.parse((await saved(page)) ?? "{}").charts?.["5m"]?.follow).toBe(false);

  await page.reload();
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  // the same times, to a bar
  await expect.poll(async () => Math.abs(((await view(page, "5m"))?.from ?? 0) - parked.from!)).toBeLessThanOrEqual(300);
  const back = (await view(page, "5m"))!;
  expect(back.follow).toBe(false);
  expect(Math.abs(back.to! - parked.to!)).toBeLessThanOrEqual(300);
});

test("Reset layout also resets every chart's zoom", async ({ page }) => {
  await open(page);
  await expect.poll(async () => (await view(page, "5m"))?.follow).toBe(true);
  const opening = (await view(page, "5m"))!;
  for (let i = 0; i < 4; i++) await wheel(page, -240); // about 10 % a step
  await expect.poll(() => saved(page)).not.toBeNull();
  expect((await view(page, "5m"))!.barSpacing).toBeGreaterThan(opening.barSpacing * 1.2);

  await page.getByRole("button", { name: "Reset layout" }).click();
  await expect.poll(async () => (await view(page, "5m"))?.barSpacing ?? 0).toBeCloseTo(opening.barSpacing, 1);
  expect(await saved(page)).toBeNull();
  await page.reload();
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect.poll(async () => (await view(page, "5m"))?.barSpacing ?? 0).toBeCloseTo(opening.barSpacing, 1);
});
