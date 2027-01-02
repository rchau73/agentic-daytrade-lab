// #156: the Overview's panels move and resize, with the mouse and the keyboard, and the layout is
// remembered on the device; the phone keeps its stacked layout. #347: the Cockpit is the default
// layout (the owner, 2026-12-28: every panel stays movable and resizable). Against the mocked API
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
  expect(await place(page, "chart5m")).toMatchObject({ x: 0, y: 0, w: 7, h: 33 });

  // Then the chart redraws at the new size and keeps its levels and markers
  await expect.poll(async () => (await drawn(page, "5m"))!.size.height).toBeGreaterThan(before.size.height + 100); // 6 rows taller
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
  // nothing was in its way: the others stay (a gap is allowed)
  expect(await place(page, "chart30s")).toMatchObject({ x: 9, y: 0 });
  // wider again, over the 30 s chart: that one goes down under it, the Flow card under that
  // (its corner is under the fold now: the keyboard, three columns)
  await page.getByTestId("resize-chart5m").focus();
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowRight");
  expect((await place(page, "chart5m")).w).toBe(10);
  expect((await place(page, "chart30s")).y).toBe(33);
  expect((await place(page, "flow")).y).toBe(33 + 17);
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
  expect(await place(page, "dom")).toMatchObject({ x: 16, y: 0, w: 4 }); // #390: 4 columns
  expect(await place(page, "chart5m")).toMatchObject({ x: 0, y: 0 });
  await page.reload();
  expect(await place(page, "dom")).toMatchObject({ x: 16, y: 0 });
});

test("keyboard: the arrow keys move and resize a panel, one cell a press, announced", async ({ page }) => {
  await open(page);
  const before = (await drawn(page, "30s"))!;
  // resize: the corner, ← → for the width and ↑ ↓ for the height
  const resize = page.getByRole("button", { name: "Resize the 30 s chart" });
  await resize.focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowDown");
  // (#390: the 30 s chart is 7 columns by default, the DOM beside it 4; from column 10 since 2027-01-01)
  expect(await place(page, "chart30s")).toMatchObject({ x: 9, y: 0, w: 6, h: 18 });
  await expect(page.getByTestId("layout-status")).toHaveText("30 s chart resized: column 10, row 1, 6 columns by 18 rows.");
  await expect.poll(async () => (await drawn(page, "30s"))!.size.width).toBeLessThan(before.size.width - 20);
  // the Flow card under it moved down a row; the DOM beside it did not
  expect((await place(page, "flow")).y).toBe(18);
  expect((await place(page, "dom")).y).toBe(0);

  // move: the handle in the chart's header
  const move = page.getByRole("button", { name: "Move the 30 s chart" });
  await move.focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowRight");
  expect(await place(page, "chart30s")).toMatchObject({ x: 10, y: 2, w: 6, h: 18 });
  await expect(page.getByTestId("layout-status")).toHaveText("30 s chart moved: column 11, row 3, 6 columns by 18 rows.");
  await expect(move).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp");
  expect(await place(page, "chart30s")).toMatchObject({ x: 9, y: 0 });

  // saved like a drag, and kept while another page shows (#154: the Overview stays mounted)
  await page.evaluate(() => Object.assign(window.__adlCharts!["30s"]!, { kept: true }));
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("overview")).toBeHidden();
  await expect(page.getByRole("button", { name: "Reset layout" })).toHaveCount(0); // the Overview's only
  await page.getByTestId("nav-overview").click();
  await expect(page.getByTestId("overview")).toBeVisible();
  expect(await place(page, "chart30s")).toMatchObject({ w: 6, h: 18 });
  expect(await page.evaluate(() => (window.__adlCharts!["30s"] as unknown as { kept?: boolean }).kept)).toBe(true);
  await page.reload();
  expect(await place(page, "chart30s")).toMatchObject({ x: 9, y: 0, w: 6, h: 18 });
});

test("a bad saved layout falls back to the default", async ({ page }) => {
  await page.addInitScript(() =>
    window.localStorage.setItem("adl.monitor.layout.v1", JSON.stringify({ version: 2, layouts: { "3xl": [{ id: "dom" }] } })),
  );
  await open(page);
  expect(await place(page, "dom")).toMatchObject({ x: 16, y: 0, w: 4, h: 27 });
});

test("a layout saved before the Cockpit opens the Cockpit (#347), and the page works", async ({ page }) => {
  // what the release before #347 saved: its own panel set, the DOM on the left
  await page.addInitScript(() =>
    window.localStorage.setItem(
      "adl.monitor.layout.v1",
      JSON.stringify({
        version: 1,
        layouts: {
          "3xl": [
            { id: "dom", x: 0, y: 0, w: 5, h: 56 },
            { id: "chart5m", x: 5, y: 0, w: 7, h: 19 },
            { id: "chart30s", x: 12, y: 0, w: 7, h: 19 },
            { id: "chart15m", x: 5, y: 19, w: 7, h: 11 },
            { id: "chart1h", x: 12, y: 19, w: 7, h: 11 },
            { id: "range", x: 19, y: 0, w: 5, h: 10 },
            { id: "aggression", x: 19, y: 10, w: 5, h: 5 },
            { id: "big", x: 19, y: 15, w: 5, h: 15 },
            { id: "small", x: 19, y: 30, w: 5, h: 26 },
            { id: "manual", x: 5, y: 30, w: 14, h: 12 },
          ],
        },
      }),
    ),
  );
  await open(page);
  // 2027-01-01 (owner): the tapes 4 columns, for the time with its hour; the 5 min chart gave it
  expect(await place(page, "chart5m")).toEqual({ x: 0, y: 0, w: 9, h: 27 });
  // #390 (owner, 2026-12-28): the DOM 4 columns, the 30 s chart beside it giving the width
  expect(await place(page, "chart30s")).toEqual({ x: 9, y: 0, w: 7, h: 17 });
  expect(await place(page, "flow")).toEqual({ x: 9, y: 17, w: 7, h: 10 });
  expect(await place(page, "dom")).toEqual({ x: 16, y: 0, w: 4, h: 27 });
  expect(await place(page, "big")).toEqual({ x: 20, y: 0, w: 4, h: 12 });
  expect(await place(page, "small")).toEqual({ x: 20, y: 12, w: 4, h: 15 });
  await expect(page.getByTestId("flow-card")).toBeVisible();
  await expect(page.getByTestId("ladder-row").first()).toBeVisible();
});

test("the DOM with the Shadow lane stays inside its column; at 2 columns the lane shows glyphs", async ({ page }) => {
  await open(page);
  await expect(page.getByTestId("lane-head")).toBeVisible(); // the Shadow switch is on by default
  const fits = () =>
    page.evaluate(() => {
      const panel = document.querySelector<HTMLElement>('[data-testid="panel-dom"]')!;
      const ladder = document.querySelector<HTMLElement>('[data-testid="ladder"]')!;
      const tape = document.querySelector<HTMLElement>('[data-testid="panel-big"]')!;
      const p = panel.getBoundingClientRect();
      return {
        width: p.width,
        overflow: panel.scrollWidth - panel.clientWidth,
        ladder: ladder.getBoundingClientRect().right - p.right,
        gap: tape.getBoundingClientRect().left - p.right,
      };
    });
  // the default: #390 (owner, 2026-12-28), 4 columns (about 256 px at 1600 px), the lane's words truncated
  const at = await fits();
  expect(at.width).toBeGreaterThan(245);
  expect(at.width).toBeLessThan(265);
  expect(at.overflow).toBeLessThanOrEqual(0);
  expect(at.ladder).toBeLessThanOrEqual(0);
  expect(Math.round(at.gap)).toBe(8); // the grid's gap: the DOM never runs under the tapes
  await expect(page.getByTestId("lane-head")).toContainText("Shadow");
  // resized to 2 columns: glyphs only, still inside
  const resize = page.getByRole("button", { name: "Resize the DOM" });
  await resize.focus();
  await page.keyboard.press("ArrowLeft");
  expect((await place(page, "dom")).w).toBe(3);
  await expect(page.getByTestId("lane-head")).toContainText("Shadow"); // 3 columns: still words
  await page.keyboard.press("ArrowLeft");
  expect((await place(page, "dom")).w).toBe(2);
  await expect(page.getByTestId("lane-head")).toHaveText("S");
  const narrow = await fits();
  expect(narrow.overflow).toBeLessThanOrEqual(0);
  expect(narrow.ladder).toBeLessThanOrEqual(0);
  // wider: the owner sizes it, not the layout
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowRight");
  expect((await place(page, "dom")).w).toBe(5);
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
