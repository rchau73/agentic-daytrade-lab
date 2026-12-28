// #410: the candle countdown badge at the bottom-right of every price chart, against the fake
// server (e2e/fixtures.ts). The server's time is fixed by a `freshness` message and the page's
// clock is Playwright's, paused and moved by hand, so every second is exact. The device's own
// clock is set hours away from the server's: the badge must count on the server's.
import { expect, test, type Locator, type Page, type WebSocketRoute } from "@playwright/test";
import type { Timeframe } from "../src/schema";
import { fakeServer, freshness, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
/** This device's clock: 07:33:07 UTC, far from the server's 13:02:19. */
const DEVICE_MS = Date.parse("2026-12-18T07:33:07.000Z");
const WHITE = "rgb(230, 232, 235)"; // the `text` token
const AMBER = "rgb(255, 159, 67)"; // the `warn` token
const MUTED = "rgb(154, 164, 178)"; // the `muted` token

/** A `freshness` message sent by the server at `at` (an ISO time), stream live. */
function freshnessAt(at: string, stream = "live"): string {
  const message = JSON.parse(freshness(stream)) as { ts: string };
  return JSON.stringify({ ...message, ts: at });
}

/** The fake server's clock: the page's paused clock moves by `run(ms)`, and the server sends a
 * `freshness` every second, as the real one does (a silent stream is lost after 5 s). */
interface Server {
  socket: WebSocketRoute;
  run(ms: number): Promise<void>;
}

/** The Overview with the device clock paused; the server's time then set to `serverAt`. */
async function overview(page: Page, serverAt: string, width = 1600): Promise<Server> {
  await page.setViewportSize({ width, height: 1000 });
  await page.clock.install({ time: DEVICE_MS });
  const sockets = await fakeServer(page);
  await page.goto("/?test");
  await expect(page.getByTestId("countdown-5m")).toBeVisible();
  await expect.poll(() => sockets.length).toBeGreaterThan(0);
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 3_000); // ahead of the running clock
  const socket = sockets[0]!;
  let server = Date.parse(serverAt);
  socket.send(freshnessAt(new Date(server).toISOString()));
  const run = async (ms: number) => {
    for (let left = ms; left > 0; left -= 1000) {
      const step = Math.min(1000, left);
      await page.clock.runFor(step);
      server += step;
      socket.send(freshnessAt(new Date(server).toISOString()));
    }
  };
  await run(100);
  return { socket, run };
}

const badge = (page: Page, tf: Timeframe) => page.getByTestId(`countdown-${tf}`);
const digits = (page: Page, tf: Timeframe) => page.getByTestId(`countdown-${tf}-time`);
const color = (locator: Locator) => locator.evaluate((el) => getComputedStyle(el).color);

test("Scenario: counting down", async ({ page }) => {
  // Given the server time is 10:02:19 BRT
  const server = await overview(page, "2026-12-18T13:02:19.000Z");
  // Then the 5-minute chart's badge shows 02:41 and the 30-second chart's shows 0:11, in white
  await expect(digits(page, "5m")).toHaveText("02:41");
  await expect(digits(page, "30s")).toHaveText("0:11");
  for (const tf of ["5m", "30s"] as const) {
    await expect(badge(page, tf)).toHaveAttribute("data-warn", "false");
    expect(await color(badge(page, tf))).toBe(WHITE);
    await expect(badge(page, tf)).toHaveCSS("font-size", "15px");
    await expect(badge(page, tf)).toHaveCSS("font-weight", "600");
    await expect(badge(page, tf)).toContainText(tf);
  }
  // the 15 min and 1 h charts too, h:mm:ss from 1 h
  await expect(digits(page, "15m")).toHaveText("12:41");
  await expect(digits(page, "1h")).toHaveText("0:57:41");
  // the ticking digits are hidden from screen readers; a label says it in words
  await expect(digits(page, "5m")).toHaveAttribute("aria-hidden", "true");
  await expect(badge(page, "5m").locator(".sr-only")).toHaveText("next 5-minute candle in 2 minutes 41 seconds");
  await expect(badge(page, "5m")).toHaveAttribute("title", /server's clock/);
  // a second later on the server's clock, one second less; the label waits (at most every 10 s)
  await server.run(1000);
  await expect(digits(page, "5m")).toHaveText("02:40");
  await expect(badge(page, "5m").locator(".sr-only")).toHaveText("next 5-minute candle in 2 minutes 41 seconds");
  await server.run(10_000);
  await expect(digits(page, "5m")).toHaveText("02:30");
  await expect(badge(page, "5m").locator(".sr-only")).toHaveText(/^next 5-minute candle in 2 minutes 3[01] seconds$/);
  await page.screenshot({ path: "test-results/countdown-live.png" });
});

for (const reduced of [false, true]) {
  test(`Scenario: the last 5 seconds${reduced ? " (reduced motion: no flash)" : ""}`, async ({ page }) => {
    if (reduced) await page.emulateMedia({ reducedMotion: "reduce" });
    // Given 0:04 is left on the 30-second candle
    const server = await overview(page, "2026-12-18T13:02:26.000Z");
    await expect(digits(page, "30s")).toHaveText("0:04");
    // Then the badge is amber (and bold)
    await expect(badge(page, "30s")).toHaveAttribute("data-warn", "true");
    expect(await color(badge(page, "30s"))).toBe(AMBER);
    await expect(badge(page, "30s")).toHaveCSS("font-weight", "700");
    await expect(badge(page, "30s")).toHaveAttribute("data-flash", "false");
    // and at 0:00 it flashes once and shows 0:30
    await server.run(3_850); // 13:02:29.95: the last second
    await expect(digits(page, "30s")).toHaveText("0:01");
    await server.run(100); // past 13:02:30
    await expect(digits(page, "30s")).toHaveText("0:30");
    await expect(badge(page, "30s")).toHaveAttribute("data-warn", "false");
    expect(await color(badge(page, "30s"))).toBe(WHITE);
    await expect(badge(page, "30s")).toHaveAttribute("data-flash", reduced ? "false" : "true");
    await server.run(300);
    await expect(badge(page, "30s")).toHaveAttribute("data-flash", "false");
    // the 5 min candle does not turn: no flash there
    await expect(badge(page, "5m")).toHaveAttribute("data-flash", "false");
  });
}

test("Scenario: stale", async ({ page }) => {
  const { socket } = await overview(page, "2026-12-18T13:02:19.000Z");
  await expect(digits(page, "5m")).toHaveText("02:41");
  // Given the 5-minute stream is stale
  socket.send(freshnessAt("2026-12-18T13:02:20.000Z", "reconnecting")); // the server lost Deribit
  await page.clock.runFor(100);
  // Then its badge shows "— —", dimmed, and its title says why
  await expect(digits(page, "5m")).toHaveText("— —");
  await expect(badge(page, "5m")).toHaveAttribute("data-stale", "true");
  await expect(badge(page, "5m")).toHaveAttribute("data-warn", "false");
  expect(await color(badge(page, "5m"))).toBe(MUTED);
  await expect(badge(page, "5m")).toHaveAttribute("title", "No countdown: the stream is lost (stale data).");
  await expect(badge(page, "5m").locator(".sr-only")).toHaveText(
    "5-minute candle countdown unavailable: the stream is lost (stale data)",
  );
  // and it counts again when the stream is back
  socket.send(freshnessAt("2026-12-18T13:02:30.000Z"));
  await page.clock.runFor(100);
  await expect(digits(page, "5m")).toHaveText("02:30");
  await expect(badge(page, "5m")).toHaveAttribute("data-stale", "false");
});

// --- Trade playback -----------------------------------------------------------------------------

const T = NOW - 3600; // 13:00 UTC, 10:00 BRT: the decision (the mocked candles end at NOW)

function mark(kind: string, at: number, label: string, price: number | null, over: object = {}) {
  return { kind, time: iso(at), price, side: "buy", label, trade_id: "5992083", amount: 200, stops: [], reason: null, mode: "counted", ...over };
}

/** The review of e2e/review.spec.ts, with a stop moved at 10:14:50 BRT (an event to jump to). */
const REVIEW = {
  asset: "BTC",
  trade_id: "5992083",
  found: true,
  side: "buy",
  mode: "counted",
  rule: "close inside",
  reason: "close inside the put range, positive gamma",
  decided_at: iso(T),
  first_fill: iso(T + 40),
  last_fill: iso(T + 1200),
  closed_at: iso(T + 1201),
  events: [
    mark("signal", T, "Look to buy", 98_560, { amount: null, reason: "close inside the put range" }),
    mark("entry", T + 40, "E1", 98_570),
    mark("stop", T + 41, "Stop", 98_500, { stops: [{ price: 98_500, amount: 200 }] }),
    mark("exit", T + 600, "X1", 98_640, { amount: 100, reason: "exit step 1" }),
    mark("stop", T + 601, "Stop", 98_570, { stops: [{ price: 98_570, amount: 100 }] }),
    mark("stop", T + 890, "Stop", 98_580, { stops: [{ price: 98_580, amount: 100 }] }),
    mark("exit", T + 1200, "Stop", 98_580, { amount: 100, reason: "a protective stop fired" }),
    mark("stop", T + 1200, "Stop", null, { stops: [] }),
  ],
  targets: [],
  days_read: ["2026-12-18"],
  as_of: iso(NOW),
};

test("Scenario: playback", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.clock.install({ time: DEVICE_MS });
  await fakeServer(page);
  await page.route("**/api/trade-review?*", (route) => route.fulfill({ json: REVIEW }));
  await page.goto("/?trade=5992083&date=2026-12-18&test");
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  // Given a review at 10:14:50 BRT
  for (const at of ["10:20:00", "10:14:50"]) {
    await page.getByTestId("playback-prev-event").click();
    await expect(page.getByTestId("playback-time")).toHaveText(`${at} BRT`);
  }
  // Then the 5-minute badge shows 00:10 (and the 30-second one 0:10), on the playback time
  await expect(digits(page, "5m")).toHaveText("00:10");
  await expect(digits(page, "30s")).toHaveText("0:10");
  await expect(badge(page, "5m")).toHaveAttribute("title", /playback time/);
  // the live 15 min chart stays on the server's clock (11:00:00 BRT: a full 15 min)
  await expect(digits(page, "15m")).toHaveText(/^\d\d:\d\d$/);
  // When it plays at 20×, it counts at playback speed: 300 ms are 6 s
  await page.getByTestId("playback-speed-20").click();
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 3_000); // ahead of the running clock
  await page.getByTestId("playback-play").click();
  await page.clock.runFor(300);
  const left = async () => {
    const [m, s] = (await digits(page, "5m").innerText()).split(":").map(Number);
    return (m ?? 0) * 60 + (s ?? 0);
  };
  expect(await left()).toBeGreaterThanOrEqual(3);
  expect(await left()).toBeLessThanOrEqual(5);
  await expect(badge(page, "5m")).toHaveAttribute("data-warn", "true");
  // and a new 5 min candle at 10:15:00: the full five minutes again, white
  await page.clock.runFor(500);
  expect(await left()).toBeGreaterThan(280);
  expect(await left()).toBeLessThanOrEqual(300);
  await expect(badge(page, "5m")).toHaveAttribute("data-warn", "false");
  await page.getByTestId("playback-play").click(); // pause
});

// --- Layout: never over the last candle or the price axis --------------------------------------

// The app ships no font: Inter if installed, else the system's, which differ by OS. Verdana has
// the metrics of Linux's DejaVu Sans (the CI runner's, about 10 % wider than macOS's), so the
// second run checks a wide font on any machine (as e2e/domColumns.spec.ts does).
const WIDE_FONT = 'html body { font-family: Verdana, "DejaVu Sans", sans-serif !important; }';
for (const [width, font] of [[1600, ""], [1366, ""], [1600, WIDE_FONT], [1366, WIDE_FONT]] as const) {
  test(`the badges at ${width} px clear the last candle, the price axis and the time axis${font ? ", in a wide font" : ""}`, async ({ page }) => {
    if (font) {
      await page.addInitScript((css) => document.addEventListener("DOMContentLoaded", () => {
        const style = document.createElement("style");
        style.textContent = css;
        document.head.appendChild(style);
      }), font);
    }
    await page.setViewportSize({ width, height: 1000 });
    await fakeServer(page);
    await page.goto("/?test");
    let checked = 0;
    for (const tf of ["5m", "30s", "15m", "1h"] as const) {
      const box = await badge(page, tf).boundingBox();
      if (!box || box.width === 0) continue; // a chart this layout does not show
      const plot = page.getByTestId(`chart-${tf}`).locator('[role="img"]');
      await expect.poll(() => page.evaluate((name) => window.__adlCharts?.[name]?.drawn().last ?? null, tf)).not.toBeNull();
      // where the badge, the last candle (its whole width) and the axes are drawn
      const measure = async () => {
        const area = await plot.boundingBox();
        const at = await badge(page, tf).boundingBox();
        const g = await page.evaluate((name) => {
          const probe = window.__adlCharts?.[name];
          const last = probe?.drawn().last ?? null;
          if (!probe || last === null) return null;
          const step = { "30s": 30, "5m": 300, "15m": 900, "1h": 3600 }[name] ?? 300;
          const x = probe.point(last, 98_600)?.x ?? null;
          const before = probe.point(last - step, 98_600)?.x ?? null;
          return { x, spacing: x !== null && before !== null ? x - before : 0, ...probe.axes(), paneWidth: probe.paneWidth() };
        }, tf);
        if (!area || !at || !g || g.x === null) return null;
        return { area, at, g, candleRight: area.x + g.x + g.spacing / 2 };
      };
      // the badge has measured itself and the chart has made room for it (on its next frame)
      await expect.poll(async () => {
        const m = await measure();
        return m !== null && m.g.room >= m.at.width + 12 && m.at.x > m.candleRight;
      }, { message: `${tf}: the badge clears the last candle` }).toBe(true);
      const { area, at, g, candleRight } = (await measure())!;
      // right of the last candle, left of the price axis, above the time axis, inside the plot
      expect(at.x, `${tf}: clear of the last candle`).toBeGreaterThan(candleRight);
      expect(at.x + at.width, `${tf}: clear of the price axis`).toBeLessThanOrEqual(area.x + g.paneWidth);
      expect(at.y + at.height, `${tf}: above the time axis`).toBeLessThanOrEqual(area.y + area.height - g.axisHeight);
      expect(at.y).toBeGreaterThan(area.y);
      checked += 1;
    }
    expect(checked).toBeGreaterThanOrEqual(2);
    await page.screenshot({ path: `test-results/countdown-${width}${font ? "-wide" : ""}.png` });
  });
}
