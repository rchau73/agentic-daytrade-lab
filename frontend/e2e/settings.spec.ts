// #166: the Settings page, against a mocked API. The answers are the server's shapes
// (RangeSettingsView, RangesPreview); their numbers are checked against the server itself by
// tests/test_monitor_settings.py (put wall 46,000 at 0.15 % → 45,931–46,069).
import { expect, test, type Page } from "@playwright/test";
import type { PreviewRange, RangeSettingsView, RangesPreview, SideRangeWidths } from "../src/schema";
import { fakeServer } from "./fixtures";

const DEFAULT = { quiet: 0.1, normal: 0.2, high: 0.3 };
const BOTH: SideRangeWidths = { call: DEFAULT, put: DEFAULT };

function range(side: "call" | "put", rank: number, wall: number, low: number, high: number, recorded: [number, number]): PreviewRange {
  return { side, rank, wall, low, high, recorded_low: recorded[0], recorded_high: recorded[1], changed: low !== recorded[0] };
}

function preview(putQuiet: number | null, callOk = true): RangesPreview {
  const put =
    putQuiet === 0.15
      ? range("put", 1, 46_000, 45_931, 46_069, [45_954, 46_046])
      : range("put", 1, 46_000, 45_954, 46_046, [45_954, 46_046]);
  return {
    day: "2026-12-19",
    day_type: "quiet",
    call_pct: callOk ? 0.1 : null,
    put_pct: putQuiet,
    walls_at: "2026-12-19T13:59:00.000Z",
    ranges: [...(callOk ? [range("call", 1, 47_000, 46_953, 47_047, [46_953, 47_047])] : []), put],
    problems: callOk
      ? []
      : [{ side: "call", field: "normal", message: "call normal 3 % is not above 0 and at most 2 %" }],
  };
}

function view(active: SideRangeWidths, source: "file" | "env"): RangeSettingsView {
  return {
    asset: "BTC",
    active,
    source,
    changed_at: source === "file" ? "2026-12-19T14:00:00.000Z" : null,
    by: source === "file" ? "Settings page" : null,
    problem: null,
    defaults: BOTH,
    max_pct: 2,
    writable: true,
    preview: preview(active.put.quiet),
    history:
      source === "file"
        ? [{ at: "2026-12-19T14:00:00.000Z", by: "Settings page", old: BOTH, old_source: "env", new: active, new_source: "file" }]
        : [],
  };
}

async function fakeSettings(page: Page) {
  const puts: unknown[] = [];
  await page.route("**/api/settings/ranges/preview", (route) => {
    const sent = route.request().postDataJSON() as SideRangeWidths;
    return route.fulfill({ json: preview(sent.put.quiet, sent.call.normal <= 2) });
  });
  await page.route("**/api/settings/ranges", (route) => {
    if (route.request().method() === "PUT") {
      const sent = route.request().postDataJSON() as SideRangeWidths;
      puts.push(sent);
      return route.fulfill({ json: view(sent, "file") });
    }
    return route.fulfill({ json: view(BOTH, "env") });
  });
  return puts;
}

test("Scenario: change the put range width from the page, with the preview", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await fakeServer(page);
  const puts = await fakeSettings(page);
  await page.goto("/?test");
  await page.getByTestId("nav-settings").click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByTestId("nav-settings")).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("settings-source")).toContainText("env widths");
  await expect(page.getByTestId("preview-title")).toHaveText("Today 2026-12-19 (UTC) is a quiet day: call ± 0.10 %, put ± 0.10 %.");
  await expect(page.getByTestId("settings-save")).toBeDisabled(); // nothing changed yet

  // the preview, before saving
  await page.getByTestId("width-put-quiet").fill("0.15");
  await expect(page.getByTestId("preview-put-1")).toContainText("45,931.0–46,069.0");
  await expect(page.getByTestId("preview-put-1")).toContainText("changed");
  await expect(page.getByTestId("preview-call-1")).toContainText("46,953.0–47,047.0");
  await expect(page.getByTestId("preview-title")).toContainText("put ± 0.15 %");
  expect(puts).toEqual([]);

  // save: the consequence is said next to the button
  await expect(page.locator("#save-consequence")).toHaveText(
    "Applies from the next minute to new wall rows; ranges already recorded and open trades keep theirs.",
  );
  await page.getByTestId("settings-save").click();
  await expect(page.getByTestId("settings-saved")).toContainText("✓ Saved at");
  expect(puts).toEqual([{ call: DEFAULT, put: { ...DEFAULT, quiet: 0.15 } }]);
  await expect(page.getByTestId("width-call-quiet")).toHaveValue("0.10");
  await expect(page.getByTestId("width-put-quiet")).toHaveValue("0.15");
  await expect(page.getByTestId("settings-source")).toContainText("changed 19/12 11:00 BRT by Settings page");
  await expect(page.getByTestId("settings-history")).toContainText("put quiet 0.10 → 0.15 % (env → file)");
});

test("Scenario: a bad value is refused", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 1000 });
  await fakeServer(page);
  const puts = await fakeSettings(page);
  await page.goto("/settings");
  const input = page.getByTestId("width-call-normal");
  await input.fill("3");
  await expect(page.getByTestId("width-call-normal-error")).toContainText("at most 2 %");
  await expect(input).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("settings-save")).toBeDisabled();
  await input.fill("abc");
  await expect(page.getByTestId("width-call-normal-error")).toContainText("Enter a number");
  await input.press("Enter"); // submitting does nothing while refused
  expect(puts).toEqual([]);
});
