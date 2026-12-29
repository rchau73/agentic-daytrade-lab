// #399: scrolling the DOM's ladder to other levels (wheel, drag, keys), the "↕ scrolled · back in
// Ns" chip, the return to the price after the "Back after" delay (3 s by default) with
// auto-center on, and staying put with it off until ⟳ Center. Against the fake server
// (e2e/fixtures.ts): 5 USD rows centred on the last price 98,620 (the issue's 48,500).
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { BookData, VolumeBinData, VolumeProfileData } from "../src/schema";
import { fakeServer, MID, NOW } from "./fixtures";

const iso = (ms: number) => new Date(ms).toISOString();
const T = NOW * 1000;

function bookAt(data: Partial<BookData>, at: number): string {
  const body: BookData = { snapshot: false, tick_size: 0.5, bids: [], asks: [], added: [], pulled: [], ...data };
  return JSON.stringify({ v: 1, type: "book", asset: "BTC", ts: iso(at), data: body });
}

async function open(page: Page, width = 1600): Promise<WebSocketRoute[]> {
  await page.setViewportSize({ width, height: 1000 });
  const flow: WebSocketRoute[] = [];
  await fakeServer(page, flow);
  // a swing profile with a bin 30 rows above the price, so the scrolled-to rows have a profile and a delta
  const bin = (low: number, buy: number, sell: number): VolumeBinData => ({ low, high: low + 5, buy, sell, delta: buy - sell });
  const profile: VolumeProfileData = {
    asset: "BTC", as_of: iso(T), found: true, anchor_time: iso(T - 3_600_000), anchor_price: 98_900, anchor_kind: "swing high",
    ranges_crossed: 1, close: MID, bin: 5, poc: 98_772.5, va_low: 98_760, va_high: 98_785, node_low: null, node_high: null,
    position: null, bins: [bin(98_760, 20, 10), bin(98_770, 40, 10), bin(98_780, 5, 25), bin(98_620, 3, 3)],
  };
  await page.route("**/api/volume-profile", (route) => route.fulfill({ json: profile }));
  return flow;
}

const row = (page: Page, price: number) => page.locator(`[data-testid="ladder-row"][data-price="${price}"]`);
const top = (page: Page) => page.getByTestId("ladder-row").first().getAttribute("data-price").then(Number);
const middle = async (page: Page) => {
  const rows = Number(await page.getByTestId("ladder").getAttribute("data-rows"));
  return Number(await page.getByTestId("ladder-row").nth(Math.floor(rows / 2)).getAttribute("data-price"));
};

async function ready(page: Page, flow: WebSocketRoute[]) {
  await page.goto("/");
  await expect(row(page, MID)).toHaveAttribute("data-last", "true");
  // a bid 30 rows above the price: a level the opening window does not show
  flow.at(-1)!.send(bookAt({ asks: [[98_770, 12.5]] }, T + 500));
}

async function wheelRows(page: Page, rows: number) {
  const box = (await page.getByTestId("ladder").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, -18 * rows); // up the screen: higher prices
}

test("Scenario: look at other levels, then come back", async ({ page }) => {
  const flow = await open(page);
  await ready(page, flow);
  // Given auto-center is on and the price is 98,620
  await expect(page.getByTestId("ladder-auto")).toHaveAttribute("aria-pressed", "true");
  expect(await middle(page)).toBe(MID);
  // When I scroll the ladder 30 rows up
  await wheelRows(page, 30);
  // Then I see the levels around 98,770 with their sizes, profile and delta
  await expect.poll(() => middle(page)).toBe(MID + 30 * 5);
  await expect(row(page, 98_770).getByTestId("ladder-ask")).toHaveText("12.5");
  await expect(row(page, 98_770).getByTestId("ladder-vp")).toHaveAttribute("data-marks", "POC");
  // its delta +30 is the profile's largest |delta|, so it fills the default 30 % Δ bar width
  // (#421 scaled it to the busiest volume, 50: 18 %)
  await expect(row(page, 98_770).getByTestId("ladder-vp")).toHaveAttribute("data-delta", "+30");
  // and the 98,780 row's −20 is in proportion: 30 × 20 / 30 = 20 %
  await expect(row(page, 98_780).getByTestId("ladder-vp")).toHaveAttribute("data-delta", "−20");
  // a level with no data is empty, never invented
  await expect(row(page, 98_800).getByTestId("ladder-bid")).toHaveText("");
  await expect(row(page, 98_800).getByTestId("ladder-ask")).toHaveText("");
  await expect(page.getByTestId("ladder-scrolled")).toHaveText(/↕ scrolled · back in [23]s/);
  // a trade at the price does not pull it back while scrolled
  await page.waitForTimeout(1000);
  expect(await middle(page)).toBe(MID + 150);
  // And 3 s after my last scroll the ladder is centered on the price again
  await expect.poll(() => middle(page), { timeout: 5000 }).toBe(MID);
  await expect(page.getByTestId("ladder-scrolled")).toHaveCount(0);
  await expect(row(page, MID)).toHaveAttribute("data-last", "true");
});

test("Scenario: keep scrolling", async ({ page }) => {
  const flow = await open(page);
  await ready(page, flow);
  await wheelRows(page, 10);
  await expect.poll(() => middle(page)).toBe(MID + 50);
  await page.waitForTimeout(2000);
  // When I scroll again within the 3 s
  await wheelRows(page, 2);
  await expect.poll(() => middle(page)).toBe(MID + 60);
  // Then the countdown restarts: 3 s after the first scroll it is still away
  await expect(page.getByTestId("ladder-scrolled")).toHaveText(/back in [23]s/);
  await page.waitForTimeout(1500);
  expect(await middle(page)).toBe(MID + 60);
  // and it comes back 3 s after the second
  await expect.poll(() => middle(page), { timeout: 4000 }).toBe(MID);
});

test("Scenario: auto-center off", async ({ page }) => {
  const flow = await open(page);
  await ready(page, flow);
  // Given auto-center is off
  await page.getByTestId("ladder-auto").click();
  await expect(page.getByTestId("ladder-auto")).toHaveAttribute("aria-pressed", "false");
  // When I scroll and stop
  await wheelRows(page, 8);
  await expect.poll(() => middle(page)).toBe(MID + 40);
  await expect(page.getByTestId("ladder-scrolled")).toHaveText("↕ scrolled · ⟳ Center to return");
  // Then the ladder stays until I press Center
  await page.waitForTimeout(4000);
  expect(await middle(page)).toBe(MID + 40);
  await page.getByTestId("ladder-center").click();
  await expect.poll(() => middle(page)).toBe(MID);
  await expect(page.getByTestId("ladder-scrolled")).toHaveCount(0);
});

test("the keys, a drag, the delay setting and ⟳ Center", async ({ page }) => {
  const flow = await open(page);
  await ready(page, flow);
  // the delay is the owner's: 1 to 10 s, saved with the DOM's settings
  await page.getByTestId("ladder-return").selectOption("6");
  expect(await page.evaluate(() => JSON.parse(window.localStorage.getItem("adl.monitor.flow.v1") ?? "{}").returnS)).toBe(6);
  const rows = Number(await page.getByTestId("ladder").getAttribute("data-rows"));
  // the keys on the focused ladder
  await page.getByTestId("ladder-box").focus();
  await page.keyboard.press("PageUp");
  await expect.poll(() => middle(page)).toBe(MID + (rows / 2) * 5);
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect.poll(() => middle(page)).toBe(MID + (rows / 2 - 2) * 5);
  await page.keyboard.press("PageDown");
  await expect.poll(() => middle(page)).toBe(MID - 10);
  await expect(page.getByTestId("ladder-scrolled")).toHaveText(/back in [56]s/);
  // ⟳ Center returns at once
  await page.getByTestId("ladder-center").click();
  await expect.poll(() => middle(page)).toBe(MID);
  // a drag: 5 rows down the screen shows 5 rows higher
  const cell = (await row(page, MID).getByTestId("ladder-price").boundingBox())!;
  const before = await top(page);
  await page.mouse.move(cell.x + 5, cell.y + 5);
  await page.mouse.down();
  await page.mouse.move(cell.x + 5, cell.y + 5 + 45, { steps: 5 });
  await page.mouse.move(cell.x + 5, cell.y + 5 + 90, { steps: 5 });
  await page.mouse.up();
  await expect.poll(() => top(page)).toBe(before + 25);
});

test("Right 1 / Right 2 keep their ±10 rows from the price while scrolled", async ({ page }) => {
  const flow = await open(page);
  await ready(page, flow);
  // 12 BTC added 8 rows above the price (Right 2) and 15 BTC 12 rows above it (beyond the 10)
  flow.at(-1)!.send(bookAt({ added: [[98_660, 12], [98_680, 15]] }, T + 1000));
  await expect(row(page, 98_660).getByTestId("ladder-r2")).toHaveText("+12.0");
  // scroll the price off the bottom of the ladder
  const rows = Number(await page.getByTestId("ladder").getAttribute("data-rows"));
  await wheelRows(page, rows / 2 + 3);
  await expect(row(page, MID)).toHaveCount(0);
  // counted from the price, not from the screen: 98,660 still shows, 98,680 still does not
  await expect(row(page, 98_660).getByTestId("ladder-r2")).toHaveText("+12.0");
  await expect(row(page, 98_680).getByTestId("ladder-r2")).toHaveText("");
});

for (const font of [null, "Verdana"]) {
  test(`the DOM's controls and the chip fit the panel${font ? ` (${font})` : ""}`, async ({ page }) => {
    if (font) {
      await page.addInitScript((f) => {
        document.addEventListener("DOMContentLoaded", () => {
          const style = document.createElement("style");
          style.textContent = `html, body, table, button, select { font-family: ${f} !important; }`;
          document.head.appendChild(style);
        });
      }, font);
    }
    const flow = await open(page);
    await ready(page, flow);
    await page.getByTestId("ladder-auto").click(); // the longer chip
    await wheelRows(page, 4);
    await expect(page.getByTestId("ladder-scrolled")).toBeVisible();
    const fits = await page.evaluate(() => {
      const dom = document.querySelector<HTMLElement>('[data-testid="dom"]')!;
      const chip = document.querySelector<HTMLElement>('[data-testid="ladder-scrolled"]')!;
      const select = document.querySelector<HTMLElement>('[data-testid="ladder-return"]')!;
      const right = dom.getBoundingClientRect().right;
      return {
        chip: chip.getBoundingClientRect().right <= right + 0.5 && chip.scrollWidth <= chip.clientWidth + 0.5,
        select: select.getBoundingClientRect().right <= right + 0.5,
        overflow: dom.scrollWidth <= dom.clientWidth + 0.5,
      };
    });
    expect(fits).toEqual({ chip: true, select: true, overflow: true });
  });
}
