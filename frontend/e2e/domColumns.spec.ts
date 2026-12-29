// #390: the DOM's new columns, against the fake server (e2e/fixtures.ts): the left column (the
// anchored VPVR in gray with its POC, VAH and VAL, the day's delta in green or red), Right 1 and
// Right 2 (BTC added − pulled in the last 5 minutes, below and above the price), no depth bars,
// and the columns resized by their edges. The ladder starts at 5 USD rows centred on the last
// price (98,620): the issue's 48,5xx prices are 98,6xx here.
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { BookData, VolumeBinData, VolumeProfileData } from "../src/schema";
import { fakeServer, MID, NOW, print } from "./fixtures";

const iso = (ms: number) => new Date(ms).toISOString();
const T = NOW * 1000; // 14:00:00 UTC, 11:00:00 BRT

function profile(bins: VolumeBinData[], over: Partial<VolumeProfileData> = {}): VolumeProfileData {
  return {
    asset: "BTC", as_of: iso(T), found: true, anchor_time: iso(T - 3_600_000), anchor_price: 98_800, anchor_kind: "swing high",
    ranges_crossed: 1, close: MID, bin: 10, poc: null, va_low: null, va_high: null, node_low: null, node_high: null,
    position: null, bins, ...over,
  };
}
const bin = (low: number, buy: number, sell: number): VolumeBinData => ({ low, high: low + 10, buy, sell, delta: buy - sell });

/** A book message at the server's time `at` (ms). */
function bookAt(data: Partial<BookData>, at: number): string {
  const body: BookData = { snapshot: false, tick_size: 0.5, bids: [], asks: [], added: [], pulled: [], ...data };
  return JSON.stringify({ v: 1, type: "book", asset: "BTC", ts: iso(at), data: body });
}

async function open(page: Page, width = 1600, height = 1000): Promise<WebSocketRoute[]> {
  await page.setViewportSize({ width, height });
  const flow: WebSocketRoute[] = [];
  await fakeServer(page, flow);
  return flow;
}

const row = (page: Page, price: number) => page.locator(`[data-testid="ladder-row"][data-price="${price}"]`);

test("Scenario: the left column", async ({ page }) => {
  await open(page);
  // Given the anchored VPVR has its POC at 98,600 (the issue's 48,500) ...
  // (10 USD bins from 98,567.5: the POC bin 98,597.5–98,607.5 puts half its volume on the 98,600 row)
  const anchored = profile(
    [bin(98_567.5, 10, 10), bin(98_577.5, 15, 15), bin(98_587.5, 25, 25), bin(98_597.5, 60, 40), bin(98_607.5, 20, 20), bin(98_617.5, 8, 8)],
    { poc: 98_602.5, va_low: 98_577.5, va_high: 98_627.5 },
  );
  // ... and buyers dominated 98,550–98,570 today (sellers 98,640)
  const day = profile([bin(98_550, 40, 10), bin(98_560, 30, 10), bin(98_570, 20, 15), bin(98_640, 5, 30)], { anchor_kind: "day open" });
  await page.route("**/api/volume-profile", (route) => route.fulfill({ json: anchored }));
  await page.route("**/api/volume-profile/day", (route) => route.fulfill({ json: day }));
  await page.goto("/");
  // #396: the column starts on Swing: the anchored profile's gray bars, lines and delta
  await expect(page.getByTestId("head-vp")).toHaveAttribute("data-span", "swing");
  await expect(page.getByTestId("vp-span-swing")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("vp-head-text")).toHaveText(/^(VP · Δ Swing|Swing|S|)$/);
  await expect(page.getByTestId("head-vp")).toHaveAttribute("title", /volume profile since the swing where the move started/);
  // Then the 98,600 row shows the widest gray bar, marked POC
  const poc = row(page, 98_600).getByTestId("ladder-vp");
  await expect(poc).toHaveAttribute("data-vp", "100");
  await expect(poc).toHaveAttribute("data-marks", "POC");
  for (const other of [98_595, 98_605, 98_590]) {
    expect(Number(await row(page, other).getByTestId("ladder-vp").getAttribute("data-vp"))).toBeLessThan(100);
  }
  await expect(row(page, 98_625).getByTestId("ladder-vp")).toHaveAttribute("data-marks", "VAH");
  await expect(row(page, 98_575).getByTestId("ladder-vp")).toHaveAttribute("data-marks", "VAL");
  // the delta follows the span: the swing's own buy − sell (the POC row's +10, half of the
  // 98,597.5 bin's +20), against the swing's largest |delta| (that same +10): it fills the
  // default Δ bar width, 30 % (#421's volume scale drew 30 × 10 / 50 = 6 %)
  await expect(poc).toHaveAttribute("data-delta", "+30");
  await expect(row(page, 98_550).getByTestId("delta-bar")).toHaveCount(0);
  // #396: on Day the same column draws the day's profile and delta
  await page.getByTestId("vp-span-day").click();
  await expect(page.getByTestId("head-vp")).toHaveAttribute("data-span", "day");
  await expect(page.getByTestId("vp-head-text")).toHaveText(/^(VP · Δ Day|Day|D|)$/);
  await expect(page.getByTestId("head-vp")).toHaveAttribute("title", /since 00:00 UTC \(21:00 BRT\)/);
  // And the 98,550–98,570 rows a green delta bar over the gray
  for (const price of [98_550, 98_555, 98_560, 98_565, 98_570]) {
    const bar = row(page, price).getByTestId("delta-bar");
    await expect(bar).toBeVisible();
    await expect(bar).toHaveCSS("background-color", "rgb(38, 166, 154)");
  }
  await expect(row(page, 98_640).getByTestId("delta-bar")).toHaveCSS("background-color", "rgb(239, 83, 80)");
  // (half of the 98,640–98,650 bin: −12.5 of its −25)
  // (half of the 98,640–98,650 bin's −25)
  await expect(row(page, 98_640).getByTestId("ladder-vp")).toHaveAttribute("title", /Δ day −12\.5 USD \(sellers\)/);
  // a price no bin covers has no bar at all
  await expect(row(page, 98_700).getByTestId("vp-bar")).toHaveCount(0);
  await expect(row(page, 98_700).getByTestId("delta-bar")).toHaveCount(0);
});

test("Scenario: an iceberg below the price", async ({ page }) => {
  const flow = await open(page);
  await page.goto("/");
  await expect(row(page, MID)).toHaveAttribute("data-last", "true");
  await expect(page.getByTestId("head-net")).toHaveText("+/− 5m");
  await expect(page.getByTestId("head-net")).toHaveAttribute("title", /empty after a page load, it fills over 5 minutes/);
  // Given price 98,620 and, in the last 5 minutes, 30 BTC added and 4 BTC pulled at 98,600 while sells hit it
  const ws = flow.at(-1)!;
  ws.send(bookAt({ bids: [[98_600, 60]], added: [[98_600, 30]] }, T + 1000));
  ws.send(JSON.stringify({ v: 1, type: "trade", asset: "BTC", ts: iso(T + 2000), data: { trades: [print("s1", 3, "sell", 98_600, T + 2000), print("s2", 2, "sell", 98_600, T + 2001)] } }));
  ws.send(bookAt({ bids: [[98_600, 51]], pulled: [[98_600, 4]] }, T + 3000));
  ws.send(JSON.stringify({ v: 1, type: "trade", asset: "BTC", ts: iso(T + 4000), data: { trades: [print("b1", 0.5, "buy", MID, T + 4000)] } }));
  // Then the 98,600 row shows +26.0 in green in Right 1, and Right 2 is empty on that row
  const r1 = row(page, 98_600).getByTestId("ladder-r1");
  await expect(r1).toHaveText("+26.0");
  await expect(r1.getByTestId("net-btc")).toHaveCSS("color", "rgb(76, 201, 176)");
  await expect(row(page, 98_600).getByTestId("ladder-r2")).toHaveText("");
  // a pull above the price: red, in Right 2
  ws.send(bookAt({ pulled: [[98_650, 8.1]] }, T + 5000));
  await expect(row(page, 98_650).getByTestId("ladder-r2")).toHaveText("−8.1");
  await expect(row(page, 98_650).getByTestId("ladder-r2").getByTestId("net-btc")).toHaveCSS("color", "rgb(255, 122, 118)");
  await expect(row(page, 98_650).getByTestId("ladder-r1")).toHaveText("");
  // past the 10 rows on a side: no number (98,700 is 16 rows above)
  ws.send(bookAt({ added: [[98_700, 9]] }, T + 6000));
  await expect(row(page, 98_650).getByTestId("ladder-r2")).toHaveText("−8.1");
  await expect(row(page, 98_700).getByTestId("ladder-r2")).toHaveText("");
});

test("Scenario: the window", async ({ page }) => {
  const flow = await open(page);
  await page.goto("/");
  await expect(row(page, MID)).toHaveAttribute("data-last", "true");
  const ws = flow.at(-1)!;
  const cell = row(page, 98_640).getByTestId("ladder-r2");
  // Given an add of 10 BTC at 98,640 at 11:00:00 BRT (the issue's 10:00:00 at 48,540)
  ws.send(bookAt({ added: [[98_640, 10]] }, T));
  await expect(cell).toHaveText("+10.0");
  // Then it counts in Right 2 until 11:05:00 BRT ...
  ws.send(bookAt({}, T + 4 * 60_000 + 59_999));
  await expect(cell).toHaveText("+10.0");
  ws.send(bookAt({}, T + 5 * 60_000));
  await expect(cell).toHaveText("+10.0");
  // ... and is gone after
  ws.send(bookAt({}, T + 5 * 60_000 + 1));
  await expect(cell).toHaveText("");
});

test("Scenario: the depth bars are back behind the Bid and Ask numbers (owner, 2026-12-28)", async ({ page }) => {
  const flow = await open(page);
  await page.goto("/");
  await expect(row(page, MID)).toHaveAttribute("data-last", "true");
  // a snapshot whose largest size on screen is the 98,600 bid's 40 BTC
  flow.at(-1)!.send(bookAt({ snapshot: true, bids: [[98_600, 40], [98_610, 10]], asks: [[98_630, 20]] }, T + 1000));
  const bid = row(page, 98_600).getByTestId("ladder-bid");
  await expect(bid).toHaveText("40.0");
  await expect(bid.getByTestId("depth-bar")).toHaveAttribute("data-pct", "100");
  await expect(bid.getByTestId("depth-bar")).toHaveCSS("background-color", /\/ 0\.25\)$|, 0\.25\)$/);
  await expect(row(page, 98_610).getByTestId("ladder-bid").getByTestId("depth-bar")).toHaveAttribute("data-pct", "25");
  const ask = row(page, 98_630).getByTestId("ladder-ask");
  await expect(ask).toHaveText("20.0");
  await expect(ask.getByTestId("depth-bar")).toHaveAttribute("data-pct", "50");
  await expect(ask.getByTestId("depth-bar")).toHaveCSS("background-color", /\/ 0\.25\)$|, 0\.25\)$/);
  // the bid's bar from the right edge, the ask's from the left; the number on top, whole
  const cellBox = (await bid.boundingBox())!;
  const barBox = (await row(page, 98_610).getByTestId("ladder-bid").getByTestId("depth-bar").boundingBox())!;
  expect(barBox.x + barBox.width).toBeCloseTo(cellBox.x + cellBox.width, 0);
  expect(barBox.width).toBeCloseTo(cellBox.width / 4, 0);
  const askCell = (await ask.boundingBox())!;
  expect((await ask.getByTestId("depth-bar").boundingBox())!.x).toBeCloseTo(askCell.x, 0);
  for (const cell of [bid, ask]) {
    expect(await cell.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
  // an empty side has no bar
  await expect(row(page, 98_700).getByTestId("depth-bar")).toHaveCount(0);
});

/** A Cockpit with a wide DOM (12 of 24 columns at 1920 px), every column well past its minimum. */
async function wideDom(page: Page) {
  await page.addInitScript(() => {
    const layout = [
      { id: "chart5m", x: 0, y: 0, w: 6, h: 27 }, { id: "dom", x: 6, y: 0, w: 12, h: 27 },
      { id: "chart30s", x: 18, y: 0, w: 6, h: 17 }, { id: "flow", x: 18, y: 17, w: 6, h: 10 },
      { id: "big", x: 0, y: 27, w: 4, h: 12 }, { id: "small", x: 4, y: 27, w: 4, h: 15 }, { id: "macro", x: 8, y: 27, w: 10, h: 22 },
    ];
    window.localStorage.setItem("adl.monitor.layout.v1", JSON.stringify({ version: 2, layouts: { "3xl": layout } }));
  });
}

const width = (page: Page, id: string) => page.getByTestId(`head-${id}`).evaluate((el) => el.getBoundingClientRect().width);

test("Scenario: resize a column by its edge; the next one absorbs it; reload keeps it", async ({ page }) => {
  await open(page, 1920, 1000);
  await wideDom(page);
  await page.goto("/");
  const handle = page.getByRole("button", { name: "Resize VP · Δ" });
  await expect(handle).toBeVisible();
  const ladder = await page.getByTestId("ladder").evaluate((el) => el.getBoundingClientRect().width);
  const vp0 = await width(page, "vp");
  const bid0 = await width(page, "bid");
  // When the owner drags the Left column's edge 40 px right
  const box = (await handle.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 20, box.y + box.height / 2, { steps: 4 });
  await page.mouse.move(box.x + box.width / 2 + 40, box.y + box.height / 2, { steps: 4 });
  await page.mouse.up();
  // Then it widens by 40 px, Bid narrows by as much, and the ladder keeps its width
  await expect.poll(() => width(page, "vp")).toBeCloseTo(vp0 + 40, 0);
  expect(await width(page, "bid")).toBeCloseTo(bid0 - 40, 0);
  expect(await page.getByTestId("ladder").evaluate((el) => el.getBoundingClientRect().width)).toBeCloseTo(ladder, 0);
  // And a reload keeps it
  await page.reload();
  await expect.poll(() => width(page, "vp")).toBeCloseTo(vp0 + 40, 0);
  // the keyboard: focus the edge, → by 4 px
  await page.getByRole("button", { name: "Resize VP · Δ" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => width(page, "vp")).toBeCloseTo(vp0 + 44, 0);
  // Bid never goes under its minimum: a long drag stops there
  const bidHandle = page.getByRole("button", { name: "Resize Bid" });
  const b = (await page.getByRole("button", { name: "Resize VP · Δ" }).boundingBox())!;
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + 400, b.y + b.height / 2, { steps: 8 });
  await page.mouse.up();
  // its minimum, measured from the text in this browser's font (ladder-box's data-mins, column order)
  const bidMin = Number((await page.getByTestId("ladder-box").getAttribute("data-mins"))!.split(",")[1]);
  expect(bidMin).toBeGreaterThanOrEqual(30);
  await expect.poll(() => width(page, "bid")).toBeCloseTo(bidMin, 0);
  await expect(bidHandle).toBeVisible();
  // a double-click on the edge puts the column back; "Reset widths" puts back all
  await page.getByRole("button", { name: "Resize VP · Δ" }).dblclick();
  await expect.poll(() => width(page, "vp")).toBeCloseTo(vp0, 0);
  await page.getByTestId("reset-widths").click();
  await expect(page.getByTestId("reset-widths")).toHaveCount(0);
  await expect.poll(() => width(page, "bid")).toBeCloseTo(bid0, 0);
});

test("the narrow Cockpit DOM: every column, inside the panel, nothing saved before a resize", async ({ page }) => {
  await open(page);
  await page.goto("/");
  await expect(page.getByTestId("ladder")).toBeVisible();
  const fits = await page.evaluate(() => {
    const panel = document.querySelector<HTMLElement>('[data-testid="panel-dom"]')!.getBoundingClientRect();
    const ladder = document.querySelector<HTMLElement>('[data-testid="ladder"]')!.getBoundingClientRect();
    return ladder.right - panel.right;
  });
  expect(fits).toBeLessThanOrEqual(0);
  for (const id of ["vp", "bid", "price", "ask", "mark", "r1", "r2", "lane"]) {
    await expect(page.getByTestId(`col-${id}`)).toHaveCount(1);
  }
  expect(await page.evaluate(() => window.localStorage.getItem("adl.monitor.domWidths.v1"))).toBeNull();
});

/** The ladder's number cells whose text does not fit (scrollWidth past clientWidth). */
async function cut(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>('[data-testid="ladder-bid"], [data-testid="ladder-price"], [data-testid="ladder-ask"], [data-testid="ladder-r1"], [data-testid="ladder-r2"]')]
      .filter((td) => td.textContent !== "" && td.scrollWidth > td.clientWidth)
      .map((td) => `${td.dataset.testid}:${td.textContent}`),
  );
}

// The app ships no font: Inter if installed, else the system's, which differ by OS. Verdana has
// the metrics of Linux's DejaVu Sans (the CI runner's, about 10 % wider than macOS's), so the
// second run checks a wide font on any machine (on Linux without Verdana it is DejaVu Sans).
const WIDE_FONT = 'html body { font-family: Verdana, "DejaVu Sans", sans-serif !important; }';
for (const [width, font] of [[1600, ""], [1366, ""], [1600, WIDE_FONT], [1366, WIDE_FONT]] as const) {
  test(`the Cockpit's default DOM at ${width} px shows Bid, Price, Ask, Right 1 and Right 2 whole, the Shadow lane off${font ? ", in a wide font" : ""}`, async ({ page }) => {
    // #390 (owner, 2026-12-28): the DOM 4 columns from 1600 px, 5 at 1280–1599 px
    if (font) await page.addInitScript((css) => document.addEventListener("DOMContentLoaded", () => {
      const style = document.createElement("style");
      style.textContent = css;
      document.head.appendChild(style);
    }), font);
    const flow = await open(page, width, 1000);
    await page.goto("/");
    await page.getByTestId("layers").click();
    await page.getByRole("button", { name: "Defended levels · shadow", exact: true }).click();
    await expect(page.getByTestId("lane-head")).toHaveCount(0);
    await page.keyboard.press("Escape");
    // bold three-digit sizes (the fixture's 5 USD rows sum to 145.0–165.0) and six-character nets
    flow.at(-1)!.send(bookAt({ added: [[98_600, 123.4], [98_640, 12.4]], pulled: [[98_650, 88.1]] }, T + 1000));
    await expect(row(page, 98_600).getByTestId("ladder-r1")).toHaveText("⚑ added +123.4");
    await expect(row(page, 98_650).getByTestId("ladder-r2")).toHaveText("⚑ pulled −88.1");
    await expect(row(page, 98_615).getByTestId("ladder-bid")).toHaveText("145.0");
    expect(await cut(page)).toEqual([]);
  });
}
