// #371: the stamp bar on the Cockpit. L arms it, 1–7 stamp the second with a snapshot, U undoes,
// N adds a reason; "I'd enter" also makes a ★ case (server side); the coverage chip counts per
// session. Against the mocked API (e2e/fixtures.ts): the labels' endpoint is a tiny fake here,
// and every request is watched so that no order route is ever called.
import { expect, test, type Request } from "@playwright/test";
import { fakeServer, freshness, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

test("Scenario: stamp a shake-out, an I'd enter long, undo and a reason", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const market = await fakeServer(page);
  const posts: Record<string, unknown>[] = [];
  const deletes: string[] = [];
  const orders: string[] = [];
  page.on("request", (request: Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET" && (path.startsWith("/api/manual/") || path.startsWith("/api/bot/") || path.startsWith("/api/cases"))) {
      orders.push(`${request.method()} ${path}`);
    }
  });
  await page.route("**/api/manual/session", (route) => route.fulfill({ json: { token: "tok-1" } }));
  let count = 0;
  await page.route(/\/api\/flow-labels(\/[0-9a-f-]+)?$/, async (route) => {
    const request = route.request();
    expect(request.headers()["x-adl-token"]).toBe("tok-1");
    if (request.method() === "DELETE") {
      deletes.push(new URL(request.url()).pathname);
      return route.fulfill({ status: 204, body: "" });
    }
    const body = request.postDataJSON() as Record<string, unknown>;
    posts.push(body);
    count += 1;
    const enter = body.label === "would_enter_long";
    const id = (body.id as string | null) ?? `20261218-00000000000${count}`;
    return route.fulfill({ json: { ...body, id, created_at: iso(NOW), updated_at: iso(NOW), case: enter ? "c-20261218-140000-a1b2" : null } });
  });

  await page.goto("/");
  const bar = page.getByTestId("stamp-bar");
  await expect(bar).toBeVisible();
  await expect(page.getByTestId("stamp-coverage-text")).toHaveText("Asia 0 · Europe 0 · US 0 · Late US 0 · of ~30");
  await page.getByTestId("stamp-coverage-open").click();
  await expect(page.getByTestId("coverage-late_us")).toHaveText("0 / 30");
  await page.getByTestId("stamp-coverage-open").click();
  await expect(page.getByTestId("coverage")).toHaveCount(0);
  await expect(page.getByTestId("tape-big")).toContainText("7.50"); // the flow's welcome arrived
  market.at(-1)!.send(freshness()); // the flow 0.3 s old: live

  // When I press L, then "7"
  await page.getByTestId("stamp-time").click(); // the page's keys
  await page.keyboard.press("l");
  await expect(page.getByTestId("stamp-panel")).toBeVisible();
  await expect(page.getByTestId("stamp-turn_up")).toHaveAttribute("title", /hold 5 minutes/);
  await page.keyboard.press("7");
  // Then a label "shakeout_trap" is saved with the snapshot, and no order route is called
  await expect(page.getByTestId("stamp-toast-text")).toContainText("Shake-out / trap saved");
  expect(posts[0]).toMatchObject({ label: "shakeout_trap", source: "live", judged: "live", trade: null, direction: null, stale: false });
  const snapshot = posts[0]?.snapshot as Record<string, unknown>;
  expect(snapshot.price).not.toBeNull();
  expect(snapshot.gate_min_ratio).toBe(1.2);

  // N adds a one-line reason (keys typed in it stamp nothing)
  await page.keyboard.press("n");
  await page.getByTestId("stamp-reason-input").pressSequentially("trap 1 below");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("stamp-toast-text")).toContainText("“trap 1 below”");
  expect(posts).toHaveLength(2);
  expect(posts[1]).toMatchObject({ id: "20261218-000000000001", note: "trap 1 below", label: "shakeout_trap" });

  // When I press "4": a flow label "would_enter_long" and its ★ case, linked by id
  await page.getByTestId("stamp-time").click();
  await page.keyboard.press("4");
  await expect(page.getByTestId("stamp-toast-text")).toContainText("I'd enter long saved");
  await expect(page.getByTestId("stamp-toast-text")).toContainText("★ case");
  expect(posts[2]).toMatchObject({ label: "would_enter_long", source: "live" });
  // U undoes it within 10 s (the server deletes its case with it)
  await page.keyboard.press("u");
  await expect(page.getByTestId("stamp-toast")).toHaveCount(0);
  expect(deletes).toEqual(["/api/flow-labels/20261218-000000000003"]);

  // modifiers are left alone
  await page.keyboard.press("Control+3");
  expect(posts).toHaveLength(3);
  await page.screenshot({ path: "test-results/stamp-bar.png" });
  expect(orders).toEqual([]);
});

test("Scenario: a lost flow saves nothing", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  const market = await fakeServer(page);
  const posts: unknown[] = [];
  await page.route("**/api/manual/session", (route) => route.fulfill({ json: { token: "tok-1" } }));
  await page.route(/\/api\/flow-labels$/, (route) => {
    posts.push(route.request().postDataJSON());
    return route.fulfill({ status: 500, body: "" });
  });
  await page.goto("/");
  await expect(page.getByTestId("stamp-bar")).toBeVisible();
  market.at(-1)!.send(freshness("reconnecting"));
  await page.getByTestId("stamp-arm").click();
  await expect(page.getByTestId("stamp-lost")).toBeVisible();
  await expect(page.getByTestId("stamp-noise")).toBeDisabled();
  await page.getByTestId("stamp-time").click();
  await page.keyboard.press("3");
  expect(posts).toEqual([]);
});
