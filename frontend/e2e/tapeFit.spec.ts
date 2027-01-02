// #397 (owner, 2026-12-28): the T&T tapes fill their panel when it is resized: a taller panel
// shows more rows of the same height, a wider one stretches the columns, the price and the size
// never cut; the box is never re-mounted (its scroll and its rows stay). In the browser's own font
// and in a wide one (Verdana, about CI's DejaVu Sans: #392).
import { expect, test, type Locator, type Page } from "@playwright/test";
import { envelope, fakeServer, print } from "./fixtures";

const ROW_PX = 20;
const WIDE_FONT = 'html body { font-family: Verdana, "DejaVu Sans", sans-serif !important; }';

/** The Cockpit at 1600 px with the tapes moved left, so they can grow to the right. */
async function open(page: Page, font: string) {
  if (font) {
    await page.addInitScript((css) => document.addEventListener("DOMContentLoaded", () => {
      const style = document.createElement("style");
      style.textContent = css;
      document.head.appendChild(style);
    }), font);
  }
  await page.addInitScript(() => {
    const layout = [
      { id: "chart5m", x: 0, y: 0, w: 8, h: 27 }, { id: "chart30s", x: 8, y: 0, w: 6, h: 17 },
      { id: "flow", x: 8, y: 17, w: 6, h: 10 }, { id: "dom", x: 14, y: 0, w: 4, h: 27 },
      { id: "big", x: 18, y: 0, w: 4, h: 12 }, { id: "small", x: 18, y: 12, w: 4, h: 15 }, { id: "macro", x: 0, y: 27, w: 10, h: 22 },
    ];
    window.localStorage.setItem("adl.monitor.layout.v1", JSON.stringify({ version: 2, layouts: { "3xl": layout } }));
  });
  await page.setViewportSize({ width: 1600, height: 1200 });
  const flow: Parameters<typeof fakeServer>[1] = [];
  await fakeServer(page, flow);
  await page.goto("/");
  await expect(page.getByTestId("tape-big")).toContainText("7.50");
  // more prints than any box holds: 80 big players' and 80 in the flow band, both sides
  const trades = Array.from({ length: 160 }, (_, i) => print(`p${i}`, i % 2 ? 0.25 + (i % 7) / 10 : 1.5 + (i % 9), i % 3 ? "buy" : "sell"));
  flow.at(-1)!.send(envelope("trade", { trades }));
  await expect(page.getByTestId("tape-small").locator("tbody tr")).toHaveCount(60);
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

/** What the tests read of a tape: its box, its rows and its panel. */
async function measure(page: Page, tape: string, panel: string) {
  return page.evaluate(([tape, panel]) => {
    const box = document.querySelector<HTMLElement>(`[data-testid="${tape}-box"]`)!;
    const table = box.querySelector<HTMLElement>('[data-testid="tape-table"]')!;
    const section = document.querySelector<HTMLElement>(`[data-testid="${tape}"]`)!;
    const p = document.querySelector<HTMLElement>(`[data-testid="panel-${panel}"]`)!.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    const rows = [...box.querySelectorAll<HTMLElement>("tbody tr")];
    const cells = (id: string) => [...box.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`)];
    const cut = (id: string) => cells(id).filter((td) => td.scrollWidth > td.clientWidth).map((td) => td.textContent);
    return {
      visible: Number(box.dataset.rows),
      drawn: rows.length,
      rowHeight: rows[0]!.getBoundingClientRect().height,
      // the drawn rows reach the box's bottom (scrolled to the top): no empty band under them
      rowsBottom: rows.at(-1)!.getBoundingClientRect().bottom - b.top + box.scrollTop,
      // the box's own (fractional) height, as its ResizeObserver sees it; clientHeight rounds
      boxHeight: b.height,
      boxWidth: box.clientWidth,
      tableWidth: table.getBoundingClientRect().width,
      // the panel never scrolls: the box takes what the header, the summary and the legend leave
      sectionScrolls: section.scrollHeight - section.clientHeight,
      panelWidth: p.width,
      panelHeight: p.height,
      cutAny: [...cut("tape-price"), ...cut("tape-btc"), ...cut("tape-time"), ...cut("tape-arrow"), ...cut("tape-s")],
      time: table.dataset.time,
      font: Number(table.dataset.font),
      times: cells("tape-time").slice(0, 3).map((td) => td.textContent),
    };
  }, [tape, panel] as const);
}

const TAPES = [
  ["tape-big", "big"],
  ["tape-small", "small"],
] as const;

for (const font of ["", WIDE_FONT]) {
  const suffix = font ? ", in a wide font" : "";

  test(`Scenario: taller panel, more rows${suffix}`, async ({ page }) => {
    await open(page, font);
    for (const [tape, panel] of TAPES) {
      const box = page.getByTestId(`${tape}-box`);
      // Given the tape shows N rows, filling its box
      const before = await measure(page, tape, panel);
      expect(before.rowHeight).toBeCloseTo(ROW_PX, 0);
      expect(before.visible).toBeGreaterThanOrEqual(3);
      expect(before.visible).toBe(Math.floor(before.boxHeight / ROW_PX) - 1);
      expect(before.rowsBottom).toBeGreaterThanOrEqual(before.boxHeight);
      expect(before.sectionScrolls).toBeLessThanOrEqual(0);
      // the box scrolled a little, and marked, to see it is the same box after
      await box.evaluate((el) => {
        el.scrollTop = 3 * 20;
        el.dataset.probe = "same box";
        el.querySelector<HTMLElement>("tbody tr")!.dataset.probe = "same row";
      });
      // When I drag its panel 200 px taller
      await drag(page, page.getByTestId(`resize-${panel}`), 0, 200);
      await expect.poll(async () => (await measure(page, tape, panel)).panelHeight).toBeGreaterThan(before.panelHeight + 150);
      const after = await measure(page, tape, panel);
      // Then it shows about N + 200/row-height rows (the grid's rows are 28 px: 7 of them, 196 px) ...
      expect(Math.abs(after.visible - (before.visible + 200 / ROW_PX))).toBeLessThanOrEqual(1);
      expect(after.visible - before.visible).toBe(Math.floor(after.boxHeight / ROW_PX) - Math.floor(before.boxHeight / ROW_PX));
      expect(after.rowHeight).toBe(before.rowHeight);
      // ... with no empty band under them, and the panel still does not scroll
      expect(after.boxHeight - before.boxHeight).toBeCloseTo(after.panelHeight - before.panelHeight, 0);
      expect(after.rowsBottom).toBeGreaterThanOrEqual(after.boxHeight);
      expect(after.sectionScrolls).toBeLessThanOrEqual(0);
      // And nothing was re-mounted: the same box, its scroll, the same rows
      await expect(box).toHaveAttribute("data-probe", "same box");
      expect(await box.evaluate((el) => el.scrollTop)).toBe(60);
      await expect(box.locator('tbody tr[data-probe="same row"]')).toHaveCount(1);
    }
  });

  test(`Scenario: wider panel, wider columns${suffix}`, async ({ page }) => {
    await open(page, font);
    for (const [tape, panel] of TAPES) {
      const before = await measure(page, tape, panel);
      // the default tape (Shadow lane on; 4 columns at 1600 since 2027-01-01): the table is the
      // box's width and nothing is cut, the full time (hh:mm:ss.s) included, in a smaller text if
      // it must (to 10 px)
      expect(before.tableWidth).toBeCloseTo(before.boxWidth, 0);
      expect(before.cutAny).toEqual([]);
      expect(before.time).toBe("full");
      for (const t of before.times) expect(t).toMatch(/^\d\d:\d\d:\d\d\.\d$/);
      expect(before.font).toBeGreaterThanOrEqual(10);
      await page.getByTestId(`${tape}-box`).evaluate((el) => (el.dataset.probe = "same box"));
      // When I drag the panel 100 px wider (one grid column: about 67 px at 1600)
      await drag(page, page.getByTestId(`resize-${panel}`), 100, 0);
      await expect.poll(async () => (await measure(page, tape, panel)).panelWidth).toBeGreaterThan(before.panelWidth + 50);
      const after = await measure(page, tape, panel);
      // Then the table fills the new width (no empty space at the right) ...
      expect(after.boxWidth - before.boxWidth).toBeCloseTo(after.panelWidth - before.panelWidth, 0);
      expect(after.tableWidth).toBeCloseTo(after.boxWidth, 0);
      // ... and with the room, nothing is cut, at 12 px
      expect(after.cutAny).toEqual([]);
      expect(after.time).toBe("full");
      expect(after.font).toBe(12);
      for (const t of after.times) expect(t).toMatch(/^\d\d:\d\d:\d\d\.\d$/);
      await expect(page.getByTestId(`${tape}-box`)).toHaveAttribute("data-probe", "same box");
    }
  });
}

test("the numbers are right-aligned in tabular figures, the columns past their measured minimums", async ({ page }) => {
  await open(page, "");
  await drag(page, page.getByTestId("resize-small"), 200, 0);
  const table = page.getByTestId("tape-small").getByTestId("tape-table");
  await expect(table).toHaveCSS("font-variant-numeric", "tabular-nums");
  await expect(table.getByTestId("tape-price").first()).toHaveCSS("text-align", "right");
  await expect(table.getByTestId("tape-btc").first()).toHaveCSS("text-align", "right");
  const mins = (await table.getAttribute("data-mins"))!.split(",").map(Number);
  const widths = await table.locator("col").evaluateAll((cols) => cols.map((c) => c.getBoundingClientRect().width));
  expect(widths).toHaveLength(mins.length);
  widths.forEach((w, i) => expect(w).toBeGreaterThanOrEqual(mins[i]! - 0.5));
});
