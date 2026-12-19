// #156: the Overview's panels move and resize, with the mouse and the keyboard, and the layout is
// remembered on the device; the phone keeps its stacked layout. Against the mocked API
// (e2e/fixtures.ts); what a chart drew is read from its test hook (`window.__adlCharts`).
import { expect, test, type Locator, type Page } from "@playwright/test";
import { envelope, fakeServer, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
const T = NOW - 3600;

function event(kind: string, at: number, label: string, over: object = {}) {
  return envelope("trade_event", {
    kind,
    time: iso(at),
    price: 98_560,
    side: "buy",
    label,
    trade_id: "5941000",
    amount: 200,
    stops: [],
    reason: null,
    ...over,
  });
}

async function open(page: Page, width = 1600, height = 1000) {
  await page.setViewportSize({ width, height });
  const sockets = await fakeServer(page);
  await page.goto("/?test"); // ?test: the chart's test hook
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  return sockets;
}

/** The chart's size, levels and markers as drawn. */
async function drawn(page: Page, tf: string) {
  return page.evaluate((name) => {
    const chart = window.__adlCharts?.[name];
    return chart ? { size: chart.size(), levels: chart.levels(), markers: chart.trades().markers } : null;
  }, tf);
}

/** Press the mouse on a handle and move it by (dx, dy) px in steps, then release. */
async function drag(page: Page, handle: Locator, dx: number, dy: number) {
  const box = (await handle.boundingBox())!;
  const x = box.x + box.width / 2;
  const y = box.y + box.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx / 2, y + dy / 2, { steps: 4 });
  await page.mouse.move(x + dx, y + dy, { steps: 4 });
  await page.mouse.up();
}

const place = async (page: Page, id: string) => {
  const panel = page.getByTestId(`panel-${id}`);
  return {
    x: Number(await panel.getAttribute("data-x")),
    y: Number(await panel.getAttribute("data-y")),
    w: Number(await panel.getAttribute("data-w")),
    h: Number(await panel.getAttribute("data-h")),
  };
};

test("Scenario: resize a chart", async ({ page }) => {
  const sockets = await open(page);
  const ws = sockets.at(-1)!;
  ws.send(event("signal", T, "Look to buy", { trade_id: null, amount: null }));
  ws.send(event("entry", T + 40, "E1"));
  await expect.poll(async () => (await drawn(page, "5m"))?.markers.map((m) => m.text)).toEqual(["Look to buy", "E1"]);
  await expect.poll(async () => (await drawn(page, "5m"))?.levels.segments.length ?? 0).toBeGreaterThan(0);
  const before = (await drawn(page, "5m"))!;
  const fill = () => page.evaluate((t) => window.__adlCharts?.["5m"]?.point(t, 98_560) ?? null, T + 40);
  const at = (await fill())!;

  // When the owner drags the 5 min chart's corner (narrower and taller)
  await drag(page, page.getByTestId("resize-chart5m"), -140, 170);
  expect(await place(page, "chart5m")).toMatchObject({ x: 0, y: 0, w: 5, h: 25 });

  // Then the chart redraws at the new size and keeps its levels and markers
  await expect.poll(async () => (await drawn(page, "5m"))!.size.height).toBeGreaterThan(before.size.height + 100); // 6 rows taller, less the header's wrap
  const after = (await drawn(page, "5m"))!;
  expect(after.size.width).toBeLessThan(before.size.width - 120);
  expect(after.levels).toEqual(before.levels);
  expect(after.markers).toEqual(before.markers);
  // redrawn on the new scale: E1's fill has a new place, inside the new size
  const moved = (await fill())!;
  expect(moved).not.toEqual(at);
  expect(moved.y).toBeGreaterThan(0);
  expect(moved.y).toBeLessThan(after.size.height);
  expect(moved.x).toBeLessThan(after.size.width);
  // the panels it now covers moved down under it
  expect((await place(page, "chart15m")).y).toBe(25);
});

test("Scenario: the layout is remembered", async ({ page }) => {
  await open(page);
  const grid = (await page.getByTestId("panel-grid").boundingBox())!;
  const dom = (await page.getByTestId("panel-dom").boundingBox())!;
  // Given the DOM moved to the left
  await drag(page, page.getByTestId("move-dom"), grid.x - dom.x - 40, 0);
  expect(await place(page, "dom")).toMatchObject({ x: 0, y: 0 });
  // When the page reloads
  await page.reload();
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  // Then the DOM is still on the left
  expect(await place(page, "dom")).toMatchObject({ x: 0, y: 0 });
  const moved = (await page.getByTestId("dom").boundingBox())!;
  expect(Math.abs(moved.x - grid.x)).toBeLessThan(2);
  expect(moved.x).toBeLessThan((await page.getByTestId("chart-30s").boundingBox())!.x);

  // "Reset layout" restores the default
  await page.getByRole("button", { name: "Reset layout" }).click();
  expect(await place(page, "dom")).toMatchObject({ x: 19, y: 0, w: 5 });
  expect(await place(page, "chart5m")).toMatchObject({ x: 0, y: 0 });
  await page.reload();
  expect(await place(page, "dom")).toMatchObject({ x: 19, y: 0 });
});

test("keyboard: the arrow keys move and resize a panel, one cell a press, announced", async ({ page }) => {
  await open(page);
  const before = (await drawn(page, "30s"))!;
  // resize: the corner, ← → for the width and ↑ ↓ for the height
  const resize = page.getByRole("button", { name: "Resize the 30 s chart" });
  await resize.focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowDown");
  expect(await place(page, "chart30s")).toMatchObject({ x: 7, y: 0, w: 6, h: 20 });
  await expect(page.getByTestId("layout-status")).toHaveText("30 s chart resized: column 8, row 1, 6 columns by 20 rows.");
  await expect.poll(async () => (await drawn(page, "30s"))!.size.width).toBeLessThan(before.size.width - 20);
  // the 1 h chart under it moved down a row; the 15 min chart beside it did not
  expect((await place(page, "chart1h")).y).toBe(20);
  expect((await place(page, "chart15m")).y).toBe(19);

  // move: the handle in the chart's header
  const move = page.getByRole("button", { name: "Move the 30 s chart" });
  await move.focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowRight");
  expect(await place(page, "chart30s")).toMatchObject({ x: 8, y: 2, w: 6, h: 20 });
  await expect(page.getByTestId("layout-status")).toHaveText("30 s chart moved: column 9, row 3, 6 columns by 20 rows.");
  await expect(move).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp");
  expect(await place(page, "chart30s")).toMatchObject({ x: 7, y: 0 });

  // saved like a drag, and kept while another page shows (#154: the Overview stays mounted)
  await page.evaluate(() => Object.assign(window.__adlCharts!["30s"]!, { kept: true }));
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("overview")).toBeHidden();
  await expect(page.getByRole("button", { name: "Reset layout" })).toHaveCount(0); // the Overview's only
  await page.getByTestId("nav-overview").click();
  await expect(page.getByTestId("overview")).toBeVisible();
  expect(await place(page, "chart30s")).toMatchObject({ w: 6, h: 20 });
  expect(await page.evaluate(() => (window.__adlCharts!["30s"] as unknown as { kept?: boolean }).kept)).toBe(true);
  await page.reload();
  expect(await place(page, "chart30s")).toMatchObject({ x: 7, y: 0, w: 6, h: 20 });
});

test("a bad saved layout falls back to the default", async ({ page }) => {
  await page.addInitScript(() =>
    window.localStorage.setItem("adl.monitor.layout.v1", JSON.stringify({ version: 1, layouts: { "3xl": [{ id: "dom" }] } })),
  );
  await open(page);
  expect(await place(page, "dom")).toMatchObject({ x: 19, y: 0, w: 5, h: 56 });
});

test("phone: the stacked layout, with no handles and no Reset layout", async ({ page }) => {
  await open(page, 390, 844);
  await expect(page.getByTestId("panel-grid")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Move the / })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Resize the / })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reset layout" })).toHaveCount(0);
  const five = (await page.getByTestId("chart-5m").boundingBox())!;
  const thirty = (await page.getByTestId("chart-30s").boundingBox())!;
  const aggression = (await page.getByTestId("aggression").boundingBox())!;
  expect(thirty.y).toBeGreaterThanOrEqual(five.y + five.height);
  expect(aggression.y).toBeGreaterThanOrEqual(thirty.y + thirty.height);
  expect(five.width).toBeLessThanOrEqual(390);
  await expect(page.getByRole("tab", { name: "15 m and 1 h" })).toBeVisible();
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
});
