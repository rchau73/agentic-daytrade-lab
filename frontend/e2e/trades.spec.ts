// #109: the bot's trades on the charts (signal ■, E1–E5 ▲, X1–X5 ▼ and the stop lines) and the
// open-trade card; #153: each arrow points at its fill price, with the order in its tooltip; from `trade_event` and `open_trade` on /ws/market (the bot's journal), against
// the mocked API (e2e/fixtures.ts). What the chart drew is read from its test hook.
import { expect, test, type Page } from "@playwright/test";
import { envelope, fakeServer, history, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
const T = NOW - 3600; // 13:00 UTC: the decision
const BREAK_EVEN = 98_620;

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

const stops = (at: number, prices: number[]) =>
  event("stop", at, "Stop", { price: prices[0] ?? null, stops: prices.map((price) => ({ price, amount: 200 })) });

function card(over: object = {}) {
  return envelope("open_trade", {
    trade_id: "5941000",
    status: "building",
    side: "buy",
    decided_at: iso(T),
    range_low: 98_480,
    range_high: 98_640,
    average_entry: 98_560,
    slices: 2,
    max_slices: 5,
    filled: 400,
    open: 400,
    stops: [{ price: 98_500, amount: 400 }],
    exits: [],
    exit_steps: [],
    as_of: iso(T + 100),
    ...over,
  });
}

async function trades(page: Page) {
  return page.evaluate(() => window.__adlCharts?.["5m"]?.trades() ?? null);
}

test("Scenario: trade markers and the stop line", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect(page.getByTestId("open-trade")).toContainText("No open trade");
  const ws = sockets.at(-1)!;

  // Given a look-to-buy at the put range, two slices filled with their stop
  ws.send(event("signal", T, "Look to buy", { trade_id: null, amount: null }));
  ws.send(event("entry", T + 40, "E1"));
  ws.send(stops(T + 41, [98_500]));
  ws.send(event("entry", T + 100, "E2"));
  ws.send(card());
  // Then the signal square, E1 and E2 under the bars, and one stop line
  await expect.poll(async () => (await trades(page))?.markers.map((m) => m.text)).toEqual(["Look to buy", "E1", "E2"]);
  const first = (await trades(page))!;
  expect(first.markers.map((m) => [m.shape, m.position, m.price])).toEqual([
    ["square", "atPriceBottom", 98_560],
    ["arrowUp", "atPriceBottom", 98_560],
    ["arrowUp", "atPriceBottom", 98_560],
  ]);
  expect(first.markers[1]?.tooltip).toBe("E1 · buy 200 USD (0.0020 BTC) at 98,560.0");
  expect(first.stops).toHaveLength(1);
  expect(first.stops[0]?.[0]).toEqual({ time: T, price: 98_500 });
  // #347: the open trade is in the strip's "Bot trade" chip and its popover
  await expect(page.getByTestId("chip-trade-text")).toContainText("Long 2/5 · avg 98,560.0");
  await page.getByTestId("chip-trade").click();
  const tradeCard = page.getByTestId("open-trade");
  await expect(tradeCard).toBeVisible();
  await expect(tradeCard.getByTestId("open-trade-side")).toContainText("Long");
  // #191: what is open now first, apart from what was built
  await expect(tradeCard.getByTestId("open-trade-open")).toHaveText("400 USD · 100 % of 400 (2 slices)");
  await expect(tradeCard.getByTestId("open-trade-built")).toHaveText("2 of 5 slices · average 98,560.0");
  await expect(tradeCard.getByTestId("open-trade-stops")).toHaveText("98,500.0 (400 USD)");

  // When exit 1 is taken, two slices' stops move to break-even: two separate stops are shown
  ws.send(event("exit", T + 1800, "X1", { price: 98_640 }));
  ws.send(stops(T + 1801, [98_500, BREAK_EVEN]));
  ws.send(
    card({
      status: "open",
      open: 340,
      exits: [1],
      exit_steps: [
        { step: 1, taken: 60, taken_price: 98_640, resting: 0, resting_price: null },
        { step: 2, taken: 0, taken_price: null, resting: 80, resting_price: 98_700 },
      ],
      stops: [
        { price: 98_500, amount: 140 },
        { price: BREAK_EVEN, amount: 200 },
      ],
    }),
  );
  await expect.poll(async () => (await trades(page))?.stops.length).toBe(2);
  let drawn = (await trades(page))!;
  expect(drawn.markers.at(-1)).toMatchObject({
    text: "X1",
    shape: "arrowDown",
    position: "atPriceTop",
    price: 98_640,
    tooltip: "X1 · sell 200 USD (0.0020 BTC) at 98,640.0",
  });
  expect(drawn.stops[1]?.[0]).toEqual({ time: T + 1800, price: BREAK_EVEN });
  await expect(tradeCard.getByTestId("open-trade-stops")).toHaveText("98,500.0 (140 USD)98,620.0 (200 USD)");
  await expect(tradeCard.getByTestId("open-trade-open")).toHaveText("340 USD · 85 % of 400 (≈1.7 slices)");
  await expect(tradeCard.getByTestId("open-trade-exits")).toHaveText("Exit 1 ✓ 15 % at 98,640.0Exit 2 resting 20 % at 98,700.0");

  // When exit 2 moves every stop to break-even, the lines join at break-even
  ws.send(stops(T + 2400, [BREAK_EVEN]));
  await expect
    .poll(async () => (await trades(page))?.stops[0]?.some((p) => p.time === T + 2400 && p.price === BREAK_EVEN))
    .toBe(true);
  drawn = (await trades(page))!;
  expect(drawn.stops[1]?.some((p) => p.time === T + 2400)).toBe(false); // the second line ends

  // When the trade is flat, the lines end and the card empties
  ws.send(event("exit", T + 3000, "Stop", { price: BREAK_EVEN }));
  ws.send(stops(T + 3001, []));
  ws.send(envelope("open_trade", null));
  await expect(tradeCard).toContainText("No open trade");
  await expect.poll(async () => (await trades(page))?.markers.at(-1)?.text).toBe("Stop");
  drawn = (await trades(page))!;
  expect(drawn.markers.at(-1)).toMatchObject({ shape: "arrowDown", position: "atPriceTop", price: BREAK_EVEN });
  expect(drawn.markers.at(-1)?.color.toUpperCase()).toBe("#FF5C5C");
  expect(drawn.stops.every((line) => line.every((p) => p.time <= T + 2400))).toBe(true);

  // The "Trades" switch hides the entries and exits, the "Look-to signals" switch the signal
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "Trades", exact: true }).click();
  await expect.poll(async () => (await trades(page))?.markers.map((m) => m.text)).toEqual(["Look to buy"]);
  await page.getByRole("button", { name: "Look-to signals" }).click();
  await expect.poll(async () => (await trades(page))?.markers.length).toBe(0);
});

async function tradesOn(page: Page, tf: "30s" | "5m" | "15m" | "1h") {
  return page.evaluate((name) => window.__adlCharts?.[name]?.trades() ?? null, tf);
}

test("Scenario: no signals on the higher timeframes", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/?test");
  for (const tf of ["5m", "30s", "15m", "1h"]) await expect(page.getByTestId(`close-${tf}`)).not.toHaveText("–");
  const ws = sockets.at(-1)!;
  // Given a signal and two entries today, with their stop
  ws.send(event("signal", T, "Look to buy", { trade_id: null, amount: null }));
  ws.send(event("entry", T + 40, "E1"));
  ws.send(stops(T + 41, [98_500]));
  ws.send(event("entry", T + 100, "E2"));
  // Then they show on the 5 min and 30 s charts
  for (const tf of ["5m", "30s"] as const) {
    await expect.poll(async () => (await tradesOn(page, tf))?.markers.map((m) => m.text)).toEqual(["Look to buy", "E1", "E2"]);
    expect((await tradesOn(page, tf))?.stops).toHaveLength(1);
  }
  // and not on the 15 min or 1 h charts, which keep their candles
  for (const tf of ["15m", "1h"] as const) {
    const drawn = await tradesOn(page, tf);
    expect(drawn?.markers).toEqual([]);
    expect(drawn?.stops).toEqual([]);
    await page.getByTestId(`tab-${tf}`).click(); // #347: the 5 min chart's tabs
    await expect(page.getByTestId(`chart-${tf}`).getByRole("img", { name: /chart, time in/ })).not.toHaveAccessibleName(/signals/);
  }
  await page.getByTestId("tab-5m").click();
  // The switches affect only the charts that draw them
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "Look-to signals" }).click();
  await expect.poll(async () => (await tradesOn(page, "5m"))?.markers.map((m) => m.text)).toEqual(["E1", "E2"]);
  expect((await tradesOn(page, "5m"))?.stops).toHaveLength(1); // the stop stays with the trades
  await page.getByRole("button", { name: "Trades", exact: true }).click();
  await expect.poll(async () => (await tradesOn(page, "5m"))?.markers.length).toBe(0);
  expect((await tradesOn(page, "15m"))?.markers).toEqual([]);
});

const ENTRY_BLUE = [0x4d, 0xa3, 0xff];
const near = (rgba: number[], rgb: number[]) => rgb.every((c, i) => Math.abs((rgba[i] ?? -99) - c) <= 12);

test("Scenario: an entry points at its fill price (#153)", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const sockets = await fakeServer(page);
  await page.goto("/?test");
  for (const tf of ["5m", "30s"]) await expect(page.getByTestId(`close-${tf}`)).not.toHaveText("–");
  const ws = sockets.at(-1)!;
  // Given E1 filled inside a 5-minute candle, well above its low
  const candle = history("5m").candles.find((c) => Date.parse(c.start) / 1000 === T)!;
  const fill = candle.low + 0.6 * (candle.high - candle.low);
  ws.send(event("entry", T + 40, "E1", { price: fill, amount: 14_870 }));
  // Then the 5 min and 30 s charts draw E1's arrow at the fill, not at the candle's low
  for (const tf of ["5m", "30s"] as const) {
    await expect.poll(async () => (await tradesOn(page, tf))?.markers.map((m) => m.text)).toEqual(["E1"]);
    const [e1] = (await tradesOn(page, tf))!.markers;
    expect(e1).toMatchObject({ shape: "arrowUp", position: "atPriceBottom", price: fill });
    expect(e1?.price).not.toBe(candle.low);
    expect(e1?.tooltip).toMatch(new RegExp(`^E1 · buy 14,870 USD \\(\\d\\.\\d{4} BTC\\) at 98,`));
  }
  // and on the 5 min chart the blue arrow's tip sits on the fill price: blue just under it
  const tip = await page.evaluate(([t, p]) => window.__adlCharts?.["5m"]?.point(t, p) ?? null, [T, fill] as const);
  expect(tip).not.toBeNull();
  const column = await page.evaluate(
    ([x, y]) => Array.from({ length: 12 }, (_, i) => window.__adlCharts?.["5m"]?.pixel(x, y + 1 + i) ?? []),
    [tip!.x, tip!.y] as const,
  );
  expect(column.some((px) => near(px, ENTRY_BLUE))).toBe(true);
});
