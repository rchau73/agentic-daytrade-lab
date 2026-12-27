// #326: label a moment of a trade's playback (key L), see its flag on both charts and in the
// event log, and find it again after a reload. Against the mocked API (e2e/fixtures.ts): the
// labels' endpoint is a tiny in-memory fake here; what the charts drew is read from their hook.
import { expect, test } from "@playwright/test";
import { fakeServer, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
const T = NOW - 3600; // 10:00 BRT: the decision

const REVIEW = {
  asset: "BTC",
  trade_id: "5994544",
  found: true,
  side: "sell",
  mode: "counted",
  rule: "close inside",
  reason: "close inside the call range",
  decided_at: iso(T),
  first_fill: iso(T + 40),
  last_fill: iso(T + 1200),
  closed_at: iso(T + 1201),
  events: [
    { kind: "entry", time: iso(T + 40), price: 98_570, side: "sell", label: "E1", trade_id: "5994544", amount: 200, stops: [], reason: null, mode: "counted" },
    { kind: "exit", time: iso(T + 1200), price: 98_500, side: "sell", label: "X1", trade_id: "5994544", amount: 200, stops: [], reason: null, mode: "counted" },
  ],
  targets: [],
  days_read: ["2026-12-18"],
  as_of: iso(NOW),
};

test("Scenario: label a moment", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/trade-review?*", (route) => route.fulfill({ json: REVIEW }));
  // the monitor's labels, kept across the reload; the writes must carry the session's token
  let saved: Record<string, unknown>[] = [];
  const writes: { method: string; token: string | null }[] = [];
  await page.route("**/api/manual/session", (route) => route.fulfill({ json: { token: "tok-1" } }));
  await page.route("**/api/flow-labels**", async (route) => {
    const request = route.request();
    if (request.method() === "GET") {
      return route.fulfill({ json: { asset: "BTC", trade: "5994544", labels: saved, days_read: ["2026-12-18"], writable: true } });
    }
    writes.push({ method: request.method(), token: request.headers()["x-adl-token"] ?? null });
    if (request.method() === "DELETE") {
      saved = [];
      return route.fulfill({ status: 204, body: "" });
    }
    const body = request.postDataJSON() as Record<string, unknown>;
    const label = { ...body, id: body.id ?? "20261218-0123456789ab", created_at: iso(NOW), updated_at: iso(NOW) };
    saved = [label];
    return route.fulfill({ json: label });
  });

  // Given I play back trade 5994544 and pause at 10:15:00 BRT
  await page.goto("/?trade=5994544&date=2026-12-18&test");
  await expect(page.getByTestId("playback-time")).toHaveText("10:50:01 BRT");
  await page.getByTestId("playback-scrubber").fill(String(T + 900));
  await expect(page.getByTestId("playback-time")).toHaveText("10:15:00 BRT");
  await expect(page.getByTestId("flow-label-log-empty")).toHaveText("No flow label yet: press L to label the moment.");

  // When I press L and choose "absorption against" with a note
  await page.getByTestId("review-title").click(); // the page's keys, not the scrubber's
  await page.keyboard.press("l");
  await expect(page.getByTestId("flow-label-form")).toBeVisible();
  await page.getByTestId("flow-label-kind-absorption_against").check();
  await page.getByTestId("flow-label-note").fill("sellers hit, price up");
  await page.getByTestId("flow-label-save").click();

  // Then a flag appears at 10:15:00 on both charts, and the label in the event log
  await expect(page.getByTestId("flow-label-status")).toHaveText("Flow label saved.");
  expect(writes).toEqual([{ method: "POST", token: "tok-1" }]);
  expect(saved[0]).toMatchObject({ trade: "5994544", direction: "sell", t: iso(T + 900), label: "absorption_against", note: "sellers hit, price up" });
  const flags = (tf: string) => page.evaluate((name) => window.__adlCharts?.[name]?.flowFlags() ?? null, tf);
  for (const tf of ["5m", "30s"]) {
    await expect.poll(async () => (await flags(tf))?.map((f) => [f.time, f.text])).toEqual([[T + 900, "⚑ Absorb"]]);
    expect((await flags(tf))?.[0]?.x).not.toBeNull();
  }
  await expect(page.getByTestId("flow-label-item")).toContainText("10:15:00⚑ Absorption against: sellers hit, price up");
  await page.screenshot({ path: "test-results/flow-label.png" });

  // And reloading the review shows it again
  await page.reload();
  await expect(page.getByTestId("flow-label-item")).toContainText("Absorption against");
  await expect.poll(async () => (await flags("30s"))?.length).toBe(1);

  // It can be edited and deleted
  await page.getByTestId("flow-label-edit").click();
  await page.getByTestId("flow-label-kind-spike_hold").check();
  await page.getByTestId("flow-label-save").click();
  await expect(page.getByTestId("flow-label-item")).toContainText("Spike only: hold");
  await expect.poll(async () => (await flags("5m"))?.map((f) => f.text)).toEqual(["⚑ Spike"]);
  await page.getByTestId("flow-label-delete").click();
  await expect(page.getByTestId("flow-label-log-empty")).toBeVisible();
  await expect.poll(async () => (await flags("5m"))?.length).toBe(0);
  expect(writes.map((w) => [w.method, w.token])).toEqual([
    ["POST", "tok-1"],
    ["POST", "tok-1"],
    ["DELETE", "tok-1"],
  ]);
});
