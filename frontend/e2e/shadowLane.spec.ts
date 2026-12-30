// #182: what the shadow sees on the DOM and the tape (handoff "what the shadow sees on the DOM
// and the tape"): the Shadow lane, the tapes' S column, the event strip and its selection, the
// pause, the "Shadow" switch and the phone, against the fake server (e2e/fixtures.ts) and a
// `GET /api/shadow` day routed here. The 30 s chart's selection is read from its test hook.
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { ShadowDay, ShadowLiveData, ShadowLiveMark } from "../src/schema";
import { shadowSignal } from "../src/lib/shadow.fixture";
import { book, envelope, fakeServer, MID, NOW, print } from "./fixtures";

const at = (hms: string) => `2026-12-18T${hms}.000Z`;

// A support at 98,614 tested twice, score 80, new, with absorption and a delta turn, its
// rejection candle 13:59:00–13:59:30 UTC (10:59 BRT), read at 14:00:00; and a resistance at
// 98,900, above the ladder.
const SUPPORT = shadowSignal({
  id: "d1",
  time: at("13:59:30"),
  status: "new",
  level: 98_614,
  level_names: ["open -1.5 %"],
  tests: 2,
  test_times: [at("13:50:00"), at("13:55:00")],
  score: 80,
  signs: [
    { name: "absorption", text: "absorption: 1.21M USD sold into 98,614.0 (2.1x the 30 s average), 540k absorbed, no new low", points: 25 },
    { name: "delta turning", text: "delta turning: sellers 96k USD, then buyers 41k USD in the last 10 s", points: 15 },
  ],
  rejection_start: at("13:59:00"),
  trigger: 98_640.5,
  stop: 98_600,
  target: 98_700,
});
const RESISTANCE = shadowSignal({
  id: "d2",
  time: at("13:58:00"),
  status: "new",
  side: "sell",
  kind: "resistance",
  level: 98_900,
  score: 66,
  signs: [],
  trigger: null,
  stop: null,
  target: null,
});

function day(signals = [RESISTANCE, SUPPORT]): ShadowDay {
  return {
    asset: "BTC",
    day: "2026-12-18",
    journal_found: true,
    signals,
    trades: [],
    as_of: at("14:00:00"),
    touch_pct: 0.03,
    delta_turn_seconds: 10,
    absorption_volume_ratio: 1.5,
    decisions: [],
  };
}

async function open(page: Page, width: number, height: number, read: () => ShadowDay): Promise<WebSocketRoute[]> {
  await page.setViewportSize({ width, height });
  const flow: WebSocketRoute[] = [];
  await fakeServer(page, flow);
  await page.route("**/api/shadow?*", (route) => route.fulfill({ json: read() }));
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  return flow;
}

const row = (page: Page, price: number) => page.locator(`[data-testid="ladder-row"][data-price="${price}"]`);
const group10 = (page: Page) =>
  page.getByRole("group", { name: "Group by (USD)" }).getByRole("button", { name: "10", exact: true }).click();
const selection = (page: Page) => page.evaluate(() => window.__adlCharts?.["30s"]?.shadowSelection() ?? null);

test("Scenario: a defended support on the DOM, absorption and the delta turn on the tape", async ({ page }) => {
  const flow = await open(page, 1600, 1000, () => day());
  await group10(page);
  await expect(page.getByTestId("lane-head")).toContainText("Shadow · waiting for the detector's first check");
  // Then the DOM's Shadow lane shows the level on the 98,610 row at group 10
  await expect(row(page, 98_610).getByTestId("lane-mark")).toContainText("┃ S 98,614 · 2 tests · 80 · new");
  // And its tolerance (98,614 ± 0.03 %: 98,584.4–98,643.6) carries the ┃ bracket: 98,580 to 98,640
  const zone = page.locator('[data-testid="lane"][data-zone]');
  await expect(zone).toHaveCount(7);
  await expect(row(page, 98_580).getByTestId("lane")).toHaveAttribute("data-zone", "true");
  await expect(row(page, 98_640).getByTestId("lane")).toHaveAttribute("data-zone", "true");
  // with its evidence near it, and the shadow trade's prices
  await expect(page.getByTestId("lane-mark").filter({ hasText: "▣ 1.21M sold in · 540k absorbed" })).toHaveCount(1);
  await expect(page.getByTestId("lane-mark").filter({ hasText: "↺ delta turned · buyers +41k" })).toHaveCount(1);
  await expect(row(page, 98_640).getByTestId("lane-mark")).toHaveText("▲ trigger 98,640.5");
  await expect(row(page, 98_600).getByTestId("lane-mark")).toHaveText("✕ stop 98,600.0");
  await expect(row(page, 98_610).getByTestId("lane")).toHaveAttribute(
    "aria-label",
    "Support defended at 98,614.0: 2 tests, score 80, new",
  );
  // And the strip's newest entries are the support, its absorption and its delta turn
  await expect(page.getByTestId("strip-list").getByTestId("strip-title")).toHaveText([
    "Support defended",
    "Absorbed",
    "Delta turned",
    "Resistance defended",
  ]);
  await expect(page.getByTestId("strip-d1:level")).toContainText(
    "open −1.5 % · 2 rejected tests (10:50:00, 10:55:00) · score 80 · new · trigger 98,640.5 · stop 98,600.0",
  );
  await expect(page.getByTestId("strip-read")).toHaveText("read 11:00:00 BRT");
  await expect(page.getByTestId("shadow-legend")).toHaveAttribute("open", "");

  // Absorption on the tape: the sells of the rejection candle within the tolerance show ▣
  flow.at(-1)!.send(
    envelope("trade", {
      trades: [
        print("t25", 0.5, "buy", 98_630, Date.parse(at("13:59:25"))),
        print("t15", 0.6, "sell", 98_612, Date.parse(at("13:59:15"))),
        print("t10", 0.7, "sell", 98_700, Date.parse(at("13:59:10"))),
      ],
    }),
  );
  const tape = page.getByTestId("tape-small");
  await expect(tape.locator("thead th").first()).toHaveText("S");
  await expect(tape.locator("tr:has([data-absorbed])")).toHaveCount(1);
  await expect(tape.locator("tr:has([data-absorbed])")).toContainText("98,612.0");
  // and the delta turn is a line between the prints at 13:59:30 − 10 s (#349: the flow tape
  // holds the orders of 0.1 to 1 BTC, the welcome's 0.4 on top)
  const rows = tape.locator("tbody tr");
  await expect(rows.nth(2)).toHaveAttribute("data-testid", "tape-turn");
  await expect(rows.nth(2)).toHaveText("↺ Delta turned at 10:59:20: sellers 96k USD, then buyers 41k USD in the last 10 s");
  await expect(rows.nth(1)).toContainText("98,630.0");
  await expect(rows.nth(3)).toContainText("98,612.0");
});

test("Scenario: find a detection, and one off the ladder", async ({ page }) => {
  await open(page, 1600, 1000, () => day());
  await group10(page);
  // When the owner clicks "Support defended · 98,614" in the strip
  const support = page.getByTestId("strip-d1:level");
  await support.click();
  await expect(support).toHaveAttribute("aria-pressed", "true");
  // Then the 98,610 row is outlined and the 30 s chart shows a band at 98,614 and a line at 13:59:30
  await expect(row(page, 98_610)).toHaveAttribute("data-selected", "true");
  await expect.poll(() => selection(page)).toEqual({
    price: 98_614,
    time: Date.parse(at("13:59:30")) / 1000,
    text: "Support defended · 98,614 · 10:59:30",
  });
  await expect(page.getByTestId("selected-30s")).toHaveText("Selected: Support defended 98,614 · Esc clears");
  // And Escape clears both
  await page.keyboard.press("Escape");
  await expect.poll(() => selection(page)).toBeNull();
  await expect(page.locator('[data-testid="ladder-row"][data-selected]')).toHaveCount(0);
  await expect(support).toHaveAttribute("aria-pressed", "false");

  // A resistance at 98,900, above the ladder (98,820 to 98,430): a pill centres on it
  await page.getByTestId("strip-d2:level").click();
  const pill = page.getByTestId("ladder-off");
  await expect(pill).toHaveText("↑ 98,900 is above the ladder · Center on it");
  await pill.click();
  await expect(row(page, 98_900)).toHaveAttribute("data-selected", "true");
  await expect(page.getByTestId("ladder-auto")).toHaveAttribute("aria-pressed", "false");
  await expect(pill).toHaveCount(0);
});

test("Scenario: pause", async ({ page }) => {
  let current = day();
  const flow = await open(page, 1600, 1000, () => current);
  const tape = page.getByTestId("tape-big");
  await expect(tape.locator("tbody tr").first()).toContainText("7.50");
  const mid = await page.getByTestId("book-mid").textContent();
  // Given the DOM is paused
  await page.getByTestId("ladder-pause").click();
  await expect(page.getByTestId("ladder-pause")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("ladder-pause")).toHaveText("▶ Resume");
  const banner = page.getByTestId("paused-banner");
  await expect(banner).toContainText("DOM and tape paused at 11:00:00 BRT");
  await expect(banner).toHaveAttribute("role", "status");
  // Then no ladder or tape row changes while trades come
  flow.at(-1)!.send(envelope("trade", { trades: [print("p1", 12.34, "buy", MID + 30, NOW * 1000)] }));
  flow.at(-1)!.send(envelope("book", book(20, { bids: [[MID - 0.5, 77]] })));
  await page.waitForTimeout(500);
  await expect(tape.locator("tbody tr").first()).toContainText("7.50");
  await expect(page.getByTestId("book-mid")).toHaveText(mid ?? "");
  // And a new detection enters the strip marked "new while paused" and the banner counts it
  // (a new read: turning the Shadow switch back on reads at once, not at the next 30 s close)
  current = day([RESISTANCE, SUPPORT, shadowSignal({ id: "d3", time: at("14:00:00"), status: "new", level: 98_560, signs: [] })]);
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  const toggle = page.getByRole("button", { name: "Defended levels · shadow", exact: true });
  await toggle.click();
  await toggle.click();
  const fresh = page.getByTestId("strip-d3:level");
  await expect(fresh).toContainText("new while paused");
  await expect(fresh).toHaveAttribute("data-queued", "true");
  await expect(page.getByTestId("paused-queued")).toHaveText("1 new");
  await expect(tape.locator("tbody tr").first()).toContainText("7.50");
  // When the owner resumes, the ladder and the tapes jump to the live state
  await page.getByTestId("paused-resume").click();
  await expect(banner).toHaveCount(0);
  await expect(tape.locator("tbody tr").first()).toContainText("12.34");
  await expect(page.getByTestId("book-mid")).toContainText("Last 98,650.0");
  await expect(page.locator("[data-queued]")).toHaveCount(0);
});

test("Scenario: the Shadow switch, and quiet", async ({ page }) => {
  const flow = await open(page, 1600, 1000, () => day([]));
  // Given no shadow signal today, the lane is empty and the strip says so with the last read
  await expect(page.getByTestId("lane-head")).toBeVisible();
  await expect(page.getByTestId("lane-mark")).toHaveCount(0);
  await expect(page.getByTestId("strip-empty")).toContainText("Nothing seen today.");
  await expect(page.getByTestId("strip-empty")).toContainText("Last read 11:00:00 BRT: nothing new.");
  // When the owner turns "Shadow" off
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "Defended levels · shadow", exact: true }).click();
  // Then the lane, the tapes' S column, the legend and the strip are gone
  await expect(page.getByTestId("lane-head")).toHaveCount(0);
  await expect(page.getByTestId("lane")).toHaveCount(0);
  await expect(page.getByTestId("tape-s")).toHaveCount(0);
  await expect(page.getByTestId("tape-small").locator("thead th").first()).toHaveText("Side");
  await expect(page.getByTestId("shadow-legend")).toHaveCount(0);
  await expect(page.getByTestId("shadow-strip")).toHaveCount(0);
  // and the ⚑ flags are back on the ladder: #390, in Right 2 on the price's row (the last trade a buy)
  flow.at(-1)!.send(envelope("book", { ...book(0), snapshot: false, asks: [[MID, 0]], pulled: [[MID, 50]] }));
  await expect(row(page, MID).getByTestId("ladder-r2").getByTestId("book-flag")).toHaveText("⚑ pulled");
  await expect(row(page, MID).getByTestId("ladder-r2")).toHaveText("⚑ pulled −50.0");
  await expect(row(page, MID).getByTestId("ladder-price").getByTestId("book-flag")).toHaveCount(0);
});

test("Scenario: phone, glyphs only in the lane", async ({ page }) => {
  await open(page, 390, 844, () => day());
  await page.getByRole("tab", { name: "Book" }).click();
  // the scenario's 1 USD rows (#348: 5 USD is the default)
  await page.getByRole("group", { name: "Group by (USD)" }).getByRole("button", { name: "1", exact: true }).click();
  await expect(page.getByTestId("ladder-row")).toHaveCount(28);
  await expect(page.getByTestId("lane-head")).toHaveText("S");
  // the level's row: the glyph, its words in the label and the strip
  const level = row(page, 98_614);
  await expect(level.getByTestId("lane-mark")).toHaveText("┃S");
  await expect(level.getByTestId("lane")).toHaveAttribute("aria-label", /^Support defended at 98,614\.0/);
  await expect(page.getByTestId("shadow-legend")).not.toHaveAttribute("open", "");
  await expect(page.getByTestId("strip-d1:level")).toContainText("Support defended");
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
});

// --- #201: the detector's live marks, on the flow socket's `shadow` message ---------------------

const iso = (secondsFromNow: number) => new Date((NOW + secondsFromNow) * 1000).toISOString();

function liveMark(over: Partial<ShadowLiveMark>): ShadowLiveMark {
  return {
    id: "x",
    mark: "iceberg",
    time: iso(0),
    since: iso(-10),
    kind: "resistance",
    price: 98_650,
    low: 98_650,
    high: 98_650,
    direction: null,
    refills: null,
    tests: null,
    sizes: [],
    volume: null,
    absorbed: null,
    ratio: null,
    level_names: [],
    text: "",
    ...over,
  };
}

const ICEBERG = liveMark({
  id: "I-a-1",
  refills: 3,
  sizes: [182_000, 64_000, 171_000],
  text: "iceberg? asks at 98,650.0 hit and refilled 3 times: 182k -> 64k -> 171k USD",
});
const TESTED = liveMark({
  id: "L-support-1",
  mark: "level test",
  kind: "support",
  price: 98_560,
  low: 98_530.4,
  high: 98_589.6,
  tests: 1,
  text: "support 98,560.0 (open -1.5 %): 1 rejected test (13:59:30); 2 and a flow sign make a defended level",
});
const AREA = liveMark({
  id: "B-L-support-1",
  mark: "breakout area",
  kind: "support",
  price: 98_700,
  low: 98_700,
  high: 98_720,
  direction: "up",
  volume: 120_000,
  ratio: 0.32,
  text: "breakout area 98,700.0-98,720.0 up (support 98,560.0 tested, 1 rejected; estimated): a 30 s candle reaching 98,700.0 with a range of 20 USD (1.5x the average 13), 380k USD volume (1.5x) and buyers ahead confirms it; this candle so far 120k USD, delta +40,000 USD on its side",
});
const ABSORBED = liveMark({
  id: "A-b-1",
  mark: "absorption",
  kind: "support",
  price: 98_580,
  low: 98_550.4,
  high: 98_609.6,
  since: iso(-5),
  volume: 1_210_000,
  absorbed: 540_000,
  ratio: 2.1,
  text: "absorption: 1.21M USD sold into 98,580.0 in 5 s (2.1x the average), 540k absorbed; the bids held (lowest 98,575.5)",
});

/** A `shadow` message as the monitor sends it, `at` seconds after NOW (its time and its check). */
function shadowMessage(at: number, marks: ShadowLiveMark[], over: Partial<ShadowLiveData> = {}): string {
  const data: ShadowLiveData = { checked_at: iso(at), second: iso(at - 1), flow_age: 0.3, enabled: true, marks, ...over };
  return JSON.stringify({ v: 1, type: "shadow", asset: "BTC", ts: iso(at), data });
}

test("Scenario: live marks on their rows, and a mark whose id disappears fades", async ({ page }) => {
  const flow = await open(page, 1600, 1000, () => day([]));
  await group10(page);
  const socket = flow.at(-1)!;
  // Given a streamed iceberg ×3 at 98,650, a level being tested, the breakout area
  socket.send(shadowMessage(1, [TESTED, ICEBERG, AREA]));
  // Then within one message each shows on its row
  const iceberg = row(page, 98_650).getByTestId("lane-mark");
  await expect(iceberg).toHaveText("◇ iceberg? asks ×3 · 182k→64k→171k");
  await expect(row(page, 98_650).getByTestId("lane")).toHaveAttribute(
    "aria-label",
    "Iceberg? asks at 98,650.0 hit and refilled 3 times: 182k → 64k → 171k USD, at 98,650.0",
  );
  await expect(row(page, 98_560).getByTestId("lane-mark")).toHaveText("┆ S? 98,560 · 1 test");
  await expect(row(page, 98_700).getByTestId("lane-mark")).toHaveText("⇡ breakout area 98,700–98,720 · needs 380k · 120k so far");
  await expect(page.locator('[data-testid="lane"][data-area]')).toHaveCount(3);
  await expect(page.getByTestId("lane-head")).toHaveAttribute("data-state", "live");
  await expect(page.getByTestId("shadow-heartbeat")).toHaveText(/· live · last checked \d s ago/);
  // the strip lists them, the legend names them
  await expect(page.getByTestId("strip-live:I-a-1")).toContainText("Iceberg?");
  await expect(page.getByTestId("strip-live:L-support-1")).toContainText("Support tested");
  await expect(page.getByTestId("shadow-legend")).toContainText("at least 1.5× the average");
  // the buys that hit the iceberg show ◇ on the tape
  socket.send(envelope("trade", { trades: [print("ice", 1.5, "buy", 98_650, (NOW - 5) * 1000)] }));
  await expect(page.getByTestId("tape-big").locator("tr:has([data-iceberg])")).toContainText("98,650.0");

  // When its id is no longer in the set, it fades (5 s by the server's clock), then is gone
  socket.send(shadowMessage(2, [TESTED, AREA]));
  socket.send(shadowMessage(5, [TESTED, AREA]));
  await expect(iceberg).toHaveAttribute("data-opacity", "0.5");
  socket.send(shadowMessage(8, [TESTED, AREA]));
  await expect(iceberg).toHaveCount(0);
  await expect(page.getByTestId("strip-live:I-a-1")).toContainText("Iceberg?");
  await expect(row(page, 98_560).getByTestId("lane-mark")).toHaveAttribute("data-opacity", "1");

  // When the heartbeats stop, the lane shows stale within 5 s
  await expect(page.getByTestId("lane-head")).toHaveAttribute("data-state", "stale", { timeout: 7_000 });
  await expect(page.getByTestId("shadow-heartbeat")).toHaveText(/· stale · last checked \d s ago/);
  // and "detector off" when the detector is off (on the socket the page has now: 5 s of silence
  // made it reconnect, as with no message at all)
  // The reconnect races the stale check, so send on the newest socket until the page shows it
  await expect(async () => {
    flow.at(-1)!.send(shadowMessage(9, [], { enabled: false }));
    await expect(page.getByTestId("shadow-heartbeat")).toHaveText("· detector off", { timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
  await expect(page.getByTestId("strip-off")).toHaveText("The shadow detector is off: these are earlier detections.");
});

test("Scenario: pause queues live marks in the strip", async ({ page }) => {
  const flow = await open(page, 1600, 1000, () => day([]));
  await group10(page);
  const socket = flow.at(-1)!;
  socket.send(shadowMessage(1, [TESTED]));
  await expect(row(page, 98_560).getByTestId("lane-mark")).toHaveText("┆ S? 98,560 · 1 test");
  // Given the DOM is paused
  await page.getByTestId("ladder-pause").click();
  // When an absorption streams in
  socket.send(shadowMessage(2, [TESTED, ABSORBED]));
  // Then it queues in the strip, and the lane does not change
  const queued = page.getByTestId("strip-live:A-b-1");
  await expect(queued).toContainText("Absorbed");
  await expect(queued).toContainText("new while paused");
  await expect(page.getByTestId("paused-queued")).toHaveText("1 new");
  await expect(row(page, 98_580).getByTestId("lane-mark")).toHaveCount(0);
  // When the owner resumes, the lane shows it
  await page.getByTestId("paused-resume").click();
  await expect(row(page, 98_580).getByTestId("lane-mark")).toHaveText("▣ 1.21M sold in · 540k absorbed · 2.1×");
  await expect(page.locator("[data-queued]")).toHaveCount(0);
});
