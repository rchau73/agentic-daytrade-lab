// #203: "I'd take this" against the mocked API (e2e/fixtures.ts): the owner picks a 30 s candle
// with a click, tags it as a long with a note, and the case is saved, drawn as a ★ on the 30 s and
// 5 min charts (read from each chart's test hook), hidden by "My cases", and listed on the
// Research page.
import { expect, test } from "@playwright/test";
import type { CaseData, CaseInput } from "../src/schema";
import { fakeServer, NOW, SESSION_TOKEN } from "./fixtures";

const PICKED = NOW - 5 * 60; // 13:55:00 UTC, 10:55:00 BRT: a closed 30 s candle in view

test("Scenario: the owner tags a candle and sees it saved, drawn and listed", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  const cases: CaseData[] = [];
  const sent: CaseInput[] = [];
  const tokens: (string | undefined)[] = [];
  await page.route("**/api/cases", async (route) => {
    if (route.request().method() === "POST") {
      const input = route.request().postDataJSON() as CaseInput;
      sent.push(input);
      tokens.push(route.request().headers()["x-adl-token"]); // #370: behind the write guard
      const saved: CaseData = {
        ...input,
        id: "c-20261218-140000-ab12",
        created_at: "2026-12-18T14:00:00.000Z",
        updated_at: "2026-12-18T14:00:00.000Z",
      };
      cases.push(saved);
      return route.fulfill({ status: 201, json: saved });
    }
    return route.fulfill({ json: { asset: "BTC", cases, writable: true, problem: null } });
  });
  await page.route("**/api/analyst/reports", (route) => route.fulfill({ json: { reports: [], found: false, unreadable: [] } }));
  await page.goto("/?test");
  await expect(page.getByTestId("close-30s")).not.toHaveText("–");

  // Given the owner clicks a candle on the 30 s chart
  const chart = page.getByRole("img", { name: /^30 s chart/ });
  const box = (await chart.boundingBox())!;
  const at = await page.evaluate((t) => window.__adlCharts?.["30s"]?.point(t, 98_600) ?? null, PICKED);
  expect(at).not.toBeNull();
  await page.mouse.click(box.x + at!.x, box.y + box.height / 3);
  await expect(page.getByTestId("picked-30s")).toContainText("Candle 18/12 10:55:00 BRT");

  // When they choose "I'd take this", the form opens on that candle with the plan prefilled
  await page.getByTestId("take-30s").click();
  const dialog = page.getByRole("dialog", { name: "I'd take this" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("case-candle")).toContainText("the 30 s candle of 18/12 10:55:00 BRT");
  await expect(dialog.getByTestId("case-side-long")).toBeFocused();
  await expect(dialog.getByTestId("case-side-long")).toHaveAttribute("aria-pressed", "true");
  const entry = await dialog.getByTestId("case-entry").inputValue();
  expect(Number(entry)).toBeGreaterThan(98_000);
  await expect(dialog.getByTestId("case-stop")).not.toHaveValue("");
  await dialog.getByTestId("case-note").fill("sweep of the low, reclaimed at once");
  await dialog.getByTestId("case-save").click();

  // Then the case is saved
  await expect(dialog).toBeHidden();
  expect(sent).toEqual([
    expect.objectContaining({ tf: "30s", candle: "2026-12-18T13:55:00.000Z", side: "long", note: "sweep of the low, reclaimed at once" }),
  ]);
  expect(tokens).toEqual([SESSION_TOKEN]);
  // and drawn as a ★ on the 30 s and the 5 min charts (and the 1 h one), under the candle
  const drawn = (name: string) => page.evaluate((n) => window.__adlCharts?.[n]?.cases() ?? [], name);
  await expect.poll(async () => (await drawn("30s")).map((m) => [m.time, m.text, m.position])).toEqual([
    [PICKED, "★", "belowBar"],
  ]);
  expect((await drawn("5m")).map((m) => [m.time, m.text])).toEqual([[PICKED, "★"]]);
  expect((await drawn("1h")).map((m) => m.time)).toEqual([NOW - 3600]);
  expect((await drawn("5m"))[0]?.tooltip).toContain("My case · ▲ Long · the 30 s candle of 18/12 10:55:00 BRT");

  // "My cases" off hides them on every chart
  await page.getByTestId("layers").click(); // #347: the switches are in "Layers ▾"
  await page.getByRole("button", { name: "My cases" }).click();
  await expect.poll(async () => (await drawn("30s")).length).toBe(0);
  expect(await drawn("5m")).toEqual([]);
  await page.getByRole("button", { name: "My cases" }).click();
  await expect.poll(async () => (await drawn("30s")).length).toBe(1);

  // and listed on the Research page, to edit or delete
  await page.getByTestId("nav-research").click();
  const row = page.getByTestId("case-row-c-20261218-140000-ab12");
  await expect(row).toContainText("18/12 10:55:00");
  await expect(row).toContainText("▲ Long");
  await expect(row).toContainText("sweep of the low, reclaimed at once");
  await expect(row.getByRole("button", { name: "Edit the case of 18/12 10:55:00 BRT" })).toBeEnabled();
});
