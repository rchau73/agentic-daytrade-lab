// #109: the bot's trades on the charts (signal ■, E1–E5 ▲, X1–X5 ▼ and the stop lines) and the
// open-trade card, from `trade_event` and `open_trade` on /ws/market (the bot's journal), against
// the mocked API (e2e/fixtures.ts). What the chart drew is read from its test hook.
import { expect, test, type Page } from "@playwright/test";
import { envelope, fakeServer, NOW } from "./fixtures";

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
  expect(first.markers.map((m) => [m.shape, m.position])).toEqual([
    ["square", "belowBar"],
    ["arrowUp", "belowBar"],
    ["arrowUp", "belowBar"],
  ]);
  expect(first.stops).toHaveLength(1);
  expect(first.stops[0]?.[0]).toEqual({ time: T, price: 98_500 });
  const tradeCard = page.getByTestId("open-trade");
  await expect(tradeCard.getByTestId("open-trade-side")).toContainText("Long");
  await expect(tradeCard.getByTestId("open-trade-slices")).toHaveText("2 of 5 · 400 USD filled, 400 USD open");
  await expect(tradeCard.getByTestId("open-trade-stops")).toHaveText("98,500.0 (400 USD)");

  // When exit 1 is taken, two slices' stops move to break-even: two separate stops are shown
  ws.send(event("exit", T + 1800, "X1", { price: 98_640 }));
  ws.send(stops(T + 1801, [98_500, BREAK_EVEN]));
  ws.send(
    card({
      status: "open",
      open: 340,
      exits: [1],
      stops: [
        { price: 98_500, amount: 140 },
        { price: BREAK_EVEN, amount: 200 },
      ],
    }),
  );
  await expect.poll(async () => (await trades(page))?.stops.length).toBe(2);
  let drawn = (await trades(page))!;
  expect(drawn.markers.at(-1)).toMatchObject({ text: "X1", shape: "arrowDown", position: "aboveBar" });
  expect(drawn.stops[1]?.[0]).toEqual({ time: T + 1800, price: BREAK_EVEN });
  await expect(tradeCard.getByTestId("open-trade-stops")).toHaveText("98,500.0 (140 USD) · 98,620.0 (200 USD)");
  await expect(tradeCard.getByTestId("open-trade-exits")).toHaveText("X1");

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
  expect(drawn.stops.every((line) => line.every((p) => p.time <= T + 2400))).toBe(true);

  // The "Signals & trades" switch hides them all
  await page.getByRole("button", { name: "Signals & trades" }).click();
  await expect.poll(async () => (await trades(page))?.markers.length).toBe(0);
});
