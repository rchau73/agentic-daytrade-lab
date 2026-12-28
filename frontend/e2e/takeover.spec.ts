// Taking over a bot trade (PRD E9, decision 2026-12-28), against the mocked API (e2e/fixtures.ts):
// the `manual_state`, `open_trade` and `bot_orders` messages come from the test, every POST is
// answered here. No order leaves the test. What the charts drew is read from their test hook.
import { expect, test, type Page, type Request, type WebSocketRoute } from "@playwright/test";
import { envelope, fakeServer, freshness, NO_WALLS, NOW } from "./fixtures";

const LAST = 47_000;
const TOKEN = "tok-e9";
const LAST_30S = Math.floor(NOW / 30) * 30;
const TRADE = "5941000";
const AT = new Date(NOW * 1000).toISOString();

const book = { day_pnl_btc: 0, week_pnl_btc: 0, daily_drawdown_btc: -0.0002, weekly_drawdown_btc: -0.0006, blocked: false, reason: null, goal_btc: null, goal_progress: null };
const paused = { on: false, switch: "pause", since: AT, by: "monitor" };

function state(over: object = {}) {
  return envelope("manual_state", {
    asset: "BTC",
    as_of: AT,
    run: "r1",
    stale: false,
    enabled: false,
    disabled_reason: "the bot has a trade open",
    bot_trade_open: true,
    last_price: LAST,
    slice_usd: 200,
    max_slices: 5,
    trade: null,
    orders: [],
    book,
    auto: paused,
    bot_orders: null,
    taken_over: null,
    take_over_ready: true,
    take_over_refusal: null,
    ...over,
  });
}

const openTrade = envelope("open_trade", {
  trade_id: TRADE, status: "open", side: "buy", decided_at: AT, range_low: 46_900, range_high: 47_100,
  average_entry: 47_000, slices: 2, max_slices: 5, filled: 400, open: 400, stops: [{ price: 46_960, amount: 400 }],
  exits: [], exit_steps: [], as_of: AT, mode: "counted",
}); // prettier-ignore

function botOrder(over: object) {
  return { label: "", trade_id: TRADE, role: "stop", kind: "stop", name: "E1", slice: 1, step: null, side: "sell", type: "stop_market", price: 46_960, trigger_price: 46_960, amount: 200, status: "resting", levels: [], reason: "the trade's stop", ...over };
}

const botOrders = envelope("bot_orders", {
  run: "r1",
  trade_id: TRADE,
  side: "buy",
  stale: false,
  orders: [
    botOrder({ label: `adl-r1-${TRADE}-1-stop` }),
    botOrder({ label: `adl-r1-${TRADE}-2-stop`, slice: 2, name: "E2" }),
    botOrder({ label: `adl-r1-${TRADE}-x1`, role: "target", kind: "exit", name: "X1", slice: null, step: 1, type: "limit", price: 47_040, trigger_price: null, levels: ["X1"], reason: "EMA 9" }),
  ],
});

function owners(stop: number) {
  return {
    taken_over: { trade_id: TRADE, at: AT, price: LAST, reason: "stop too far", note: "40 points is too far", by: "monitor" },
    take_over_ready: false,
    trade: { trade_id: TRADE, side: "buy", opened_at: AT, slices: 2, filled: 400, open: 400, average_entry: 47_000, unrealized_pnl_btc: 0, unrealized_pnl_usd: 0 },
    orders: [
      { label: `adl-r1-${TRADE}-1-stop`, role: "stop", slice: 1, side: "sell", type: "stop_market", price: stop, trigger_price: stop, amount: 400, filled: 0, status: "resting", entry_label: `adl-r1-${TRADE}-1`, pinned: false, levels: [], reason: "the bot's stop for 2 of its slices: they move together" },
      { label: `adl-r1-${TRADE}-x1`, role: "target", slice: 1, side: "sell", type: "limit", price: 47_040, trigger_price: null, amount: 200, filled: 0, status: "resting", entry_label: `adl-r1-${TRADE}-x1`, pinned: false, levels: ["X1"], reason: "EMA 9" },
    ],
  };
}

const result = (kind: string) => ({ id: "c1", kind, status: "done", ok: true, reason: null, label: null, at: AT });

async function open(page: Page): Promise<{ ws: WebSocketRoute; posts: { path: string; token: string | null; body: unknown }[] }> {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page, [], { walls: [NO_WALLS], sigma: null }, LAST);
  const posts: { path: string; token: string | null; body: unknown }[] = [];
  await page.route("**/api/manual/session", (route) => route.fulfill({ json: { token: TOKEN } }));
  const record = (kind: string) => (route: { request: () => Request; fulfill: (o: object) => Promise<void> }) => {
    const request = route.request();
    posts.push({ path: new URL(request.url()).pathname, token: request.headers()["x-adl-token"] ?? null, body: request.postDataJSON() });
    return route.fulfill({ json: result(kind) });
  };
  for (const kind of ["move", "cancel", "flatten"]) await page.route(`**/api/manual/${kind}`, record(kind));
  await page.route("**/api/bot/take-over", record("takeover"));
  await page.route("**/api/bot/take-over/reason", record("reason"));
  await page.goto("/?test");
  await expect(page.getByTestId("close-30s")).not.toHaveText("–");
  const ws = sockets.at(-1)!;
  keepAlive = setInterval(() => ws.send(freshness()), 1000);
  ws.send(openTrade);
  ws.send(botOrders);
  ws.send(state());
  return { ws, posts };
}

async function at30s(page: Page, price: number): Promise<{ x: number; y: number }> {
  const box = (await page.getByRole("img", { name: /^30 s chart/ }).boundingBox())!;
  const point = await page.evaluate(([t, p]) => window.__adlCharts?.["30s"]?.point(t!, p!) ?? null, [LAST_30S - 600, price]);
  expect(point).not.toBeNull();
  return { x: box.x + point!.x, y: box.y + point!.y };
}

let keepAlive: ReturnType<typeof setInterval> | undefined;
test.afterEach(() => clearInterval(keepAlive));

const manual = (page: Page) => page.evaluate(() => window.__adlCharts?.["30s"]?.manual() ?? null);
const bot = (page: Page) => page.evaluate(() => window.__adlCharts?.["30s"]?.bot() ?? null);

test("Scenario: the owner takes the bot's trade over with a reason, drags its stop and says why", async ({ page }) => {
  const { ws, posts } = await open(page);
  await expect.poll(async () => (await bot(page))?.lines.length ?? 0).toBeGreaterThan(0); // BOT lines, read only

  // Given Auto is off and the bot holds a trade: the Bot trade chip shows Take over
  await page.getByTestId("chip-trade").click();
  await page.getByTestId("take-over").click();
  // the tall confirmation may lie over the charts: no chart layer may take its clicks (CI's
  // layout put "Take over" on lightweight-charts' pane-separator handle, z-index 50)
  const above = await page.evaluate(() => {
    const panel = document.querySelector<HTMLElement>('[data-testid="chip-trade-panel"]')!;
    const z = (el: Element) => Number.parseInt(getComputedStyle(el).zIndex, 10) || 0;
    const grid = document.querySelector('[data-testid="below-top-bar"]')!;
    // the charts' own layers: every element of the grid but the other popovers ("Manual ▾")
    const layers = Array.from(grid.querySelectorAll("*")).filter((el) => !el.closest('[data-testid$="-panel"]'));
    return { panel: z(panel), charts: Math.max(0, ...layers.map(z)) };
  });
  expect(above.charts).toBeGreaterThanOrEqual(50); // the charts are drawn, their separators too
  expect(above.panel).toBeGreaterThan(above.charts);
  await expect(page.getByTestId("take-over-consequence")).toHaveText(
    `The bot stops managing trade #${TRADE}: no stop moves, exits, slices or re-entries. You manage it as a manual trade. It stays in the bot's book, marked taken over.`,
  );
  // the reason is asked: nothing goes before one is picked
  await expect(page.getByTestId("take-over-yes")).toBeDisabled();
  await page.getByTestId("take-over-reason").selectOption("stop too far");
  await page.getByTestId("take-over-note").fill("40 points is too far");
  await page.getByTestId("take-over-yes").click();
  await expect.poll(() => posts.at(-1)).toEqual({
    path: "/api/bot/take-over",
    token: TOKEN,
    body: { reason: "stop too far", note: "40 points is too far" },
  });

  // Then the bot's lines become the owner's: a stop line, a target with an X, no BOT line
  ws.send(state(owners(46_960)));
  await expect(page.getByTestId("taken-over-badge")).toContainText(/^Taken over at \d\d:\d\d BRT · stop too far · 40 points is too far$/);
  await expect(page.getByTestId("chip-trade")).toContainText("Bot trade · taken over");
  await page.keyboard.press("Escape");
  await expect.poll(async () => (await manual(page))?.lines.map((l) => [l.role, l.cancellable])).toEqual([
    ["stop", false],
    ["target", true],
  ]);
  await expect.poll(async () => (await bot(page))?.lines.length ?? 0).toBe(0);
  await expect(page.getByTestId("manual-menu-badge")).toHaveText("TAKEN OVER");

  // When the owner drags the stop up to 46,980
  const from = await at30s(page, 46_960);
  const to = await at30s(page, 46_980);
  const chartBox = (await page.getByRole("img", { name: /^30 s chart/ }).boundingBox())!;
  const width = await page.evaluate(() => window.__adlCharts?.["30s"]?.paneWidth() ?? 0);
  const x = chartBox.x + width * 0.75;
  await page.mouse.move(x, from.y);
  await page.mouse.down();
  await page.mouse.move(x, (from.y + to.y) / 2, { steps: 3 });
  await page.mouse.move(x, to.y, { steps: 3 });
  await page.mouse.up();
  await expect.poll(() => posts.length).toBe(2);
  expect(posts[1]).toMatchObject({ path: "/api/manual/move", token: TOKEN, body: { order: `adl-r1-${TRADE}-1-stop` } });

  // Then an optional reason is offered beside the Manual menu, and sent after the move
  await expect(page.getByTestId("change-reason")).toBeVisible();
  await page.getByTestId("change-reason-pick").selectOption("flow turned against");
  await page.getByTestId("change-reason-send").click();
  await expect.poll(() => posts.length).toBe(3);
  expect(posts[2]).toEqual({
    path: "/api/bot/take-over/reason",
    token: TOKEN,
    body: { change: "move", order: `adl-r1-${TRADE}-1-stop`, reason: "flow turned against", note: null },
  });
  await expect(page.getByTestId("change-reason")).toHaveCount(0);
});

test("Scenario: Auto on shows no Take over, the button waits for Auto off", async ({ page }) => {
  const { ws } = await open(page);
  ws.send(state({ auto: { on: true, switch: "trading", since: null, by: null }, take_over_ready: false, take_over_refusal: "refused: Auto is on: turn it off first (the bot manages its trade while on)" }));
  await page.getByTestId("chip-trade").click();
  await expect(page.getByTestId("open-trade")).toBeVisible();
  await expect(page.getByTestId("take-over")).toHaveCount(0);
});
