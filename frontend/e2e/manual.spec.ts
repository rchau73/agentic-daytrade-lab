// #270: manual trading on the 5 min and 30 s charts, against the mocked API (e2e/fixtures.ts):
// the `manual_state` messages come from the test, and every POST is answered here. No order
// leaves the test. What the charts drew is read from their test hook.
import { expect, test, type Page, type Request, type WebSocketRoute } from "@playwright/test";
import { envelope, fakeServer, freshness, NO_WALLS, NOW } from "./fixtures";

const LAST = 47_000;
const TOKEN = "tok-270";
const LAST_30S = Math.floor(NOW / 30) * 30; // the 30 s chart's last bar

function order(over: object = {}) {
  return {
    label: "adl-r1-m1-1",
    role: "entry",
    slice: 1,
    side: "buy",
    type: "stop_limit",
    price: 47_030,
    trigger_price: 47_030,
    amount: 200,
    filled: 0,
    status: "resting",
    entry_label: "adl-r1-m1-1",
    pinned: false,
    levels: [],
    reason: null,
    ...over,
  };
}

function state(over: object = {}) {
  return envelope("manual_state", {
    asset: "BTC",
    as_of: new Date(NOW * 1000).toISOString(),
    run: "r1",
    stale: false,
    enabled: true,
    disabled_reason: null,
    bot_trade_open: false,
    last_price: LAST,
    slice_usd: 200,
    max_slices: 5,
    trade: null,
    orders: [],
    book: { day_pnl_btc: 0, week_pnl_btc: 0, daily_drawdown_btc: -0.0002, weekly_drawdown_btc: -0.0006, blocked: false, reason: null, goal_btc: null, goal_progress: null },
    auto: { on: true, switch: "trading", since: null, by: null },
    ...over,
  });
}

const result = (kind: string) => ({ id: "c1", kind, status: "done", ok: true, reason: null, label: "adl-r1-m1-1", at: new Date(NOW * 1000).toISOString() });

/** The page with the manual routes recorded: each POST's path, token header and body. */
async function open(page: Page): Promise<{ ws: WebSocketRoute; posts: { path: string; token: string | null; body: unknown }[] }> {
  await page.setViewportSize({ width: 1600, height: 1000 });
  // no walls or σ around 98,600: the price scale stays on the candles at 47,000, so lines 20 USD
  // apart are pixels apart
  const sockets = await fakeServer(page, [], { walls: [NO_WALLS], sigma: null }, LAST);
  const posts: { path: string; token: string | null; body: unknown }[] = [];
  await page.route("**/api/manual/session", (route) => route.fulfill({ json: { token: TOKEN } }));
  const record = (kind: string) => (route: { request: () => Request; fulfill: (o: object) => Promise<void> }) => {
    const request = route.request();
    posts.push({ path: new URL(request.url()).pathname, token: request.headers()["x-adl-token"] ?? null, body: request.postDataJSON() });
    return route.fulfill({ json: result(kind) });
  };
  for (const kind of ["order", "move", "cancel", "flatten"]) await page.route(`**/api/manual/${kind}`, record(kind));
  await page.route("**/api/bot/auto", record("auto"));
  await page.goto("/?test");
  await expect(page.getByTestId("close-30s")).not.toHaveText("–");
  const ws = sockets.at(-1)!;
  keepAlive = setInterval(() => ws.send(freshness()), 1000);
  ws.send(state());
  await expect(page.getByTestId("manual-reason")).toHaveCount(0);
  return { ws, posts };
}

/** The 30 s chart's box and the y of a price on it, in page pixels. */
async function at30s(page: Page, price: number): Promise<{ x: number; y: number }> {
  const box = (await page.getByRole("img", { name: /^30 s chart/ }).boundingBox())!;
  const point = await page.evaluate(([t, p]) => window.__adlCharts?.["30s"]?.point(t!, p!) ?? null, [LAST_30S - 600, price]);
  expect(point).not.toBeNull();
  return { x: box.x + point!.x, y: box.y + point!.y };
}

// The page reconnects after 5 s of silence: the fake server speaks every second, as the real one.
let keepAlive: ReturnType<typeof setInterval> | undefined;
test.afterEach(() => clearInterval(keepAlive));

const manual = (page: Page, tf: "30s" | "5m" = "30s") => page.evaluate((name) => window.__adlCharts?.[name]?.manual() ?? null, tf);

test("Scenario: holding Shift previews the order, only the click sends it, and the entry is drawn on both charts", async ({ page }) => {
  const { ws, posts } = await open(page);
  // When the owner holds Shift and moves the mouse above the last price
  const above = await at30s(page, 47_030);
  await page.mouse.move(above.x, above.y);
  await page.keyboard.down("Shift");
  await page.mouse.move(above.x + 5, above.y);
  await expect.poll(async () => (await manual(page))?.preview?.title).toMatch(/^buy-stop 47,0[23]\d(\.5)? · 1 slice$/);
  // below it, a buy limit
  const below = await at30s(page, 46_970);
  await page.mouse.move(below.x, below.y);
  await expect.poll(async () => (await manual(page))?.preview?.title).toMatch(/^buy limit 46,9[67]\d(\.5)? · 1 slice$/);
  // released without a click: the line goes, nothing is sent
  await page.keyboard.up("Shift");
  await expect.poll(async () => (await manual(page))?.preview ?? null).toBeNull();
  expect(posts).toEqual([]);

  // Alt previews a short (below the price: a sell-stop)
  await page.keyboard.down("Alt");
  await page.mouse.move(below.x + 5, below.y);
  await expect.poll(async () => (await manual(page))?.preview?.title).toMatch(/^sell-stop 46,9/);
  await page.keyboard.up("Alt");

  // Scenario: Shift + click above the price on the 30 s chart
  await page.keyboard.down("Shift");
  await page.mouse.click(above.x, above.y);
  await page.keyboard.up("Shift");
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0]).toMatchObject({ path: "/api/manual/order", token: TOKEN, body: { side: "buy", market: false } });
  const sent = (posts[0]!.body as { price: number }).price;
  expect(Math.abs(sent - 47_030)).toBeLessThan(2);
  await expect(page.getByTestId("manual-toast").first()).toContainText(/Buy-stop 47,0\d\d(\.5)? · 1 slice: done/);
  // no candle was picked by that click
  await expect(page.getByTestId("picked-30s")).toHaveCount(0);

  // Then a dashed line with an X appears on both charts
  ws.send(state({ orders: [order({ price: sent }), order({ label: "adl-r1-m1-1-stop", role: "stop", side: "sell", type: "stop_market", price: sent - 50, status: "planned" })] }));
  for (const tf of ["30s", "5m"] as const) {
    await expect.poll(async () => (await manual(page, tf))?.lines.map((l) => [l.role, l.cancellable])).toEqual([
      ["entry", true],
      ["stop", false],
    ]);
  }
  // #347: the toolbar is behind "Manual ▾" on the 30 s chart
  await page.getByTestId("manual-menu").click();
  await expect(page.getByTestId("manual-flatten-summary")).toBeVisible();
  await expect(page.getByTestId("manual-flatten-summary")).toHaveText("Flatten: cancel 2 orders");
  // the manual position and its open orders are on the Performance page
  await page.getByTestId("nav-performance").click();
  await expect(page.getByTestId("manual-order")).toHaveCount(2);
});

test("Scenario: drag a stop, then the X cancels", async ({ page }) => {
  const { ws, posts } = await open(page);
  const trade = { trade_id: "m1", side: "buy", opened_at: new Date(NOW * 1000).toISOString(), slices: 1, filled: 200, open: 200, average_entry: 47_010, unrealized_pnl_btc: 0, unrealized_pnl_usd: -0.4 };
  const stop = (price: number) => order({ label: "adl-r1-m1-1-stop", role: "stop", side: "sell", type: "stop_market", price, entry_label: "adl-r1-m1-1" });
  const entry2 = order({ label: "adl-r1-m1-2", slice: 2, price: 47_040, entry_label: "adl-r1-m1-2" });
  ws.send(state({ trade, orders: [stop(46_960), entry2] }));
  await expect(page.getByTestId("manual-menu-badge")).toBeVisible(); // #347: on "Manual ▾"
  await expect.poll(async () => (await manual(page))?.lines.length).toBe(2);

  // When the owner drags the stop line to 46,980 and releases the click
  const from = await at30s(page, 46_960);
  const to = await at30s(page, 46_980);
  const chartBox = (await page.getByRole("img", { name: /^30 s chart/ }).boundingBox())!;
  const width = await page.evaluate(() => window.__adlCharts?.["30s"]?.paneWidth() ?? 0);
  const x = chartBox.x + width * 0.75; // on the line, away from its label
  await page.mouse.move(x, from.y);
  await page.mouse.down();
  await page.mouse.move(x, (from.y + to.y) / 2, { steps: 3 });
  await page.mouse.move(x, to.y, { steps: 3 });
  await expect.poll(async () => (await manual(page))?.dragging).toBe("adl-r1-m1-1-stop");
  await page.mouse.up();
  // Then a move is sent, and the line stays there once it is confirmed
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0]).toMatchObject({ path: "/api/manual/move", token: TOKEN, body: { order: "adl-r1-m1-1-stop" } });
  const moved = (posts[0]!.body as { price: number }).price;
  expect(Math.abs(moved - 46_980)).toBeLessThan(2);
  ws.send(state({ trade, orders: [stop(moved), entry2] }));
  await expect.poll(async () => (await manual(page))?.lines.find((l) => l.role === "stop")?.price).toBe(moved);

  // Scenario: the X cancels a pending entry, its line, stop and target disappear
  const hit = (await manual(page))!.hits.find((h) => h.part === "x" && h.label === "adl-r1-m1-2")!;
  const box = (await page.getByRole("img", { name: /^30 s chart/ }).boundingBox())!;
  await page.mouse.click(box.x + (hit.x0 + hit.x1) / 2, box.y + (hit.y0 + hit.y1) / 2);
  await expect.poll(() => posts.length).toBe(2);
  expect(posts[1]).toMatchObject({ path: "/api/manual/cancel", body: { order: "adl-r1-m1-2" } });
  await expect.poll(async () => (await manual(page))?.lines.map((l) => l.label)).toEqual(["adl-r1-m1-1-stop"]);
  // the manual position, on the Performance page (#347)
  await page.getByTestId("nav-performance").click();
  await expect(page.getByTestId("manual-position-slices")).toHaveText("1 of 5");
});

test("Scenario: disabled while the bot trades; the Auto switch", async ({ page }) => {
  const { ws, posts } = await open(page);
  // #347: the Auto switch is in the strip's "Auto · mode" popover
  await expect(page.getByTestId("chip-auto-text")).toContainText("Auto on");
  await page.getByTestId("chip-auto").click();
  await expect(page.getByTestId("auto-label")).toHaveText("Auto: on");
  await expect(page.getByTestId("auto-toggle")).toHaveAttribute(
    "title",
    "The bot takes no new trades; a trade already open finishes with its stops and exits.",
  );
  // Turning it off is immediate
  await page.getByTestId("auto-toggle").click();
  await expect.poll(() => posts.at(-1)).toMatchObject({ path: "/api/bot/auto", token: TOKEN, body: { on: false } });

  // Given the bot has a trade open (auto paused, finishing it)
  ws.send(envelope("open_trade", { trade_id: "5941000", status: "open", side: "buy", decided_at: new Date(NOW * 1000).toISOString(), range_low: 46_900, range_high: 47_100, average_entry: 47_000, slices: 1, max_slices: 5, filled: 200, open: 200, stops: [], exits: [], exit_steps: [], as_of: new Date(NOW * 1000).toISOString(), mode: "counted" }));
  ws.send(state({ enabled: false, bot_trade_open: true, disabled_reason: "the bot has a trade open", auto: { on: false, switch: "pause", since: new Date(NOW * 1000).toISOString(), by: "monitor" } }));
  // Then the toolbar is disabled and says "the bot has a trade open"
  await expect(page.getByTestId("manual-reason")).toHaveText("Manual orders disabled: the bot has a trade open");
  for (const id of ["manual-buy", "manual-sell", "manual-buy-market", "manual-sell-market"]) {
    await expect(page.getByTestId(id)).toBeDisabled();
  }
  await expect(page.getByTestId("auto-label")).toHaveText("Auto: paused, finishing trade 5941000…");
  // "Manual ▾" is greyed out with its reason beside it
  await expect(page.getByTestId("manual-menu")).toBeDisabled();
  await expect(page.getByTestId("manual-menu-reason")).toHaveText("Manual off: the bot has a trade open");
  // and the bot trade chip says what is open
  await expect(page.getByTestId("chip-trade-text")).toContainText("Long 1/5 · avg 47,000.0");
  // and Shift + click sends nothing
  const before = posts.length;
  const p = await at30s(page, 47_030);
  await page.keyboard.down("Shift");
  await page.mouse.click(p.x, p.y);
  await page.keyboard.up("Shift");
  await page.waitForTimeout(200);
  expect(posts.length).toBe(before);
});
