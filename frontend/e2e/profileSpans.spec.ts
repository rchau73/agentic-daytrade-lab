// #396: the volume profile's two spans. On the DOM's VP column, Swing | Day (saved per DOM), the
// delta against the whole shown profile's largest |delta|, which fills the "Δ bar width" (saved per
// DOM; #396 scaled it to the biggest |delta| on screen, #421 to the largest volume), and the POC (red), VAH (pink) and VAL (orange)
// lines in that column only; on the 5 min and 30 s charts, Swing, Day or Both (saved per chart),
// each profile with its own lines, the day's dashed. Against the mocked API (e2e/fixtures.ts); the
// ladder starts at 5 USD rows centred on 98,620, so the issue's 48,5xx prices are 98,6xx here.
import { expect, test, type Page } from "@playwright/test";
import type { VolumeBinData, VolumeProfileData } from "../src/schema";
import { fakeServer, MID, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

function profile(bins: VolumeBinData[], over: Partial<VolumeProfileData> = {}): VolumeProfileData {
  return {
    asset: "BTC", as_of: iso(NOW), found: true, anchor_time: iso(NOW - 3 * 3600), anchor_price: 99_200, anchor_kind: "swing high",
    ranges_crossed: 1, close: MID, bin: 5, poc: null, va_low: null, va_high: null, node_low: null, node_high: null,
    position: null, bins, ...over,
  };
}
/** A 5 USD bin on one ladder row, its buyers and sellers. */
const bin = (low: number, buy: number, sell: number): VolumeBinData => ({ low, high: low + 5, buy, sell, delta: buy - sell });

const SWING = profile(
  [bin(98_590, 30, 30), bin(98_595, 40, 40), bin(98_600, 20, 60), bin(98_605, 50, 40), bin(98_610, 20, 10), bin(98_700, 15, 5), bin(90_000, 1_950, 2_050)],
  { poc: 98_602.5, va_low: 98_590, va_high: 98_615 },
);
const DAY = profile([bin(98_630, 10, 70), bin(98_635, 90, 20), bin(98_640, 30, 30)], {
  anchor_kind: "day open", anchor_time: iso(Date.UTC(2026, 11, 18) / 1000), ranges_crossed: 0, poc: 98_637.5, va_low: 98_630, va_high: 98_645,
});

async function open(page: Page, width = 1600): Promise<void> {
  await page.setViewportSize({ width, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/volume-profile", (route) => route.fulfill({ json: SWING }));
  await page.route("**/api/volume-profile/day", (route) => route.fulfill({ json: DAY }));
}

const vp = (page: Page, price: number) => page.locator(`[data-testid="ladder-row"][data-price="${price}"]`).getByTestId("ladder-vp");

async function lines(page: Page, chart: string) {
  return page.evaluate((name) => window.__adlCharts?.[name]?.volumeProfileLines() ?? null, chart);
}

test("Scenario: the profile's most one-sided price fills the Δ bar width; the setting changes the bars", async ({ page }) => {
  // 1920 px: the VP · Δ column is about 23 px wide there (9 px at 1600), room to see the bars grow
  await open(page, 1920);
  await page.goto("/");
  // Given the swing's busiest price is 90,000 (off the screen), 4,000 USD nearly balanced: its
  // −100 is the profile's largest |delta|, 2.5 % of its largest volume, as live (1.4–1.6 %).
  // The scale is the whole shown profile, not the rows on screen: 40 sell at 98,600 and 10 buy
  // at 98,610 are, at the default 30 %, 30 × 40 / 100 = 12 % and 30 × 10 / 100 = 3 %.
  // #396 (on screen) drew −100 and +25; #421 (volume) −0.3 and +0.08, both at the 2 px minimum
  await expect(page.getByTestId("delta-width")).toHaveValue("30");
  await expect(vp(page, 98_600)).toHaveAttribute("data-delta", "−12");
  await expect(vp(page, 98_610)).toHaveAttribute("data-delta", "+3");
  // the gray bar keeps its own scale: 80 / 4,000
  await expect(vp(page, 98_600)).toHaveAttribute("data-vp", "2");
  // a thin delta keeps 2 px, so it is never invisible, and none is wider than the setting
  const cell = (await vp(page, 98_600).boundingBox())!;
  for (const price of [98_600, 98_610]) {
    const bar = (await vp(page, price).getByTestId("delta-bar").boundingBox())!;
    expect(bar.width).toBeGreaterThanOrEqual(2 - 0.01);
    expect(bar.width).toBeLessThanOrEqual(Math.max(2, 0.3 * cell.width) + 0.5);
  }
  const at30 = (await vp(page, 98_600).getByTestId("delta-bar").boundingBox())!;
  expect(at30.width).toBeCloseTo(Math.max(2, 0.12 * cell.width), 0);
  await expect(vp(page, 98_600).getByTestId("delta-bar")).toHaveCSS("background-color", "rgb(239, 83, 80)");
  await expect(vp(page, 98_610).getByTestId("delta-bar")).toHaveCSS("background-color", "rgb(38, 166, 154)");
  // the hover text keeps the exact values
  await expect(vp(page, 98_600)).toHaveAttribute("title", /Δ swing −40 USD \(sellers\)/);
  // When I set the Δ bar width to 100 %: 40 % and 10 % of the column
  await page.getByTestId("delta-width").selectOption("100");
  await expect(vp(page, 98_600)).toHaveAttribute("data-delta", "−40");
  await expect(vp(page, 98_610)).toHaveAttribute("data-delta", "+10");
  // Then the rendered bar visibly widens (#421's bug: it stayed at 2 px whatever the setting)
  const at100 = (await vp(page, 98_600).getByTestId("delta-bar").boundingBox())!;
  expect(at100.width).toBeCloseTo(0.4 * cell.width, 0);
  expect(at100.width).toBeGreaterThan(at30.width * 3);
  expect(at100.width - at30.width).toBeGreaterThan(5);
  // a row with no data draws nothing
  await expect(vp(page, 98_650).getByTestId("delta-bar")).toHaveCount(0);
  await expect(vp(page, 98_650).getByTestId("vp-bar")).toHaveCount(0);
  // And the choice is saved for this DOM
  await page.reload();
  await expect(page.getByTestId("delta-width")).toHaveValue("100");
  expect(await page.evaluate(() => JSON.parse(window.localStorage.getItem("adl.monitor.deltaWidth.v1") ?? "{}"))).toEqual({ panel: 100 });
});

test("Scenario: day profile on the DOM; the lines in the VP column only, the choice saved", async ({ page }) => {
  await open(page);
  await page.goto("/");
  // Swing first: its POC, VAH and VAL lines, red, pink and orange, on their rows' middle, top, bottom
  await expect(vp(page, 98_600).getByTestId("vp-line")).toHaveAttribute("data-mark", "POC");
  const colour = (price: number) => vp(page, price).getByTestId("vp-line");
  await expect(colour(98_600)).toHaveCSS("background-color", "rgb(229, 54, 79)");
  await expect(colour(98_610)).toHaveAttribute("data-mark", "VAH");
  await expect(colour(98_610)).toHaveCSS("background-color", "rgb(212, 32, 180)");
  await expect(colour(98_590)).toHaveAttribute("data-mark", "VAL");
  await expect(colour(98_590)).toHaveCSS("background-color", "rgb(217, 122, 11)");
  const row = (await vp(page, 98_610).boundingBox())!;
  const vah = (await colour(98_610).boundingBox())!;
  expect(Math.abs(vah.y - row.y)).toBeLessThanOrEqual(1); // at the row's top: the value area's upper edge
  const valRow = (await vp(page, 98_590).boundingBox())!;
  const val = (await colour(98_590).boundingBox())!;
  expect(Math.abs(val.y + val.height - (valRow.y + valRow.height))).toBeLessThanOrEqual(1);
  // the labels stay as text, in the text colour
  await expect(vp(page, 98_600).getByTestId("vp-mark")).toHaveText("POC");
  await expect(vp(page, 98_600).getByTestId("vp-mark")).toHaveCSS("color", "rgb(230, 232, 235)");
  // never across Bid, Price or Ask
  await expect(page.getByTestId("ladder-bid").getByTestId("vp-line")).toHaveCount(0);
  await expect(page.getByTestId("ladder-price").getByTestId("vp-line")).toHaveCount(0);
  expect((await colour(98_600).boundingBox())!.width).toBeLessThanOrEqual((await vp(page, 98_600).boundingBox())!.width + 0.5);

  // When I switch the VP column to Day
  await page.getByTestId("vp-span-day").click();
  await expect(page.getByTestId("head-vp")).toHaveAttribute("data-span", "day");
  await expect(page.getByTestId("vp-span-day")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("vp-span-swing")).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("head-vp")).toHaveAttribute("title", /^VP · Δ Day: .*since 00:00 UTC/);
  // Then the gray bars, POC (red), VAH (pink), VAL (orange) and the delta all cover 00:00 UTC to now
  await expect(vp(page, 98_635)).toHaveAttribute("data-vp", "100");
  await expect(vp(page, 98_635)).toHaveAttribute("data-marks", "POC");
  await expect(colour(98_635)).toHaveCSS("background-color", "rgb(229, 54, 79)");
  await expect(vp(page, 98_640)).toHaveAttribute("data-marks", "VAH");
  await expect(vp(page, 98_630)).toHaveAttribute("data-marks", "VAL");
  // the day's delta against the day's largest |delta| (+70 at 98,635), at the default 30 %: +70
  // fills the 30 % and −60 is 26 % (#421's volume scale, 110, drew 19 % and 16 %)
  await expect(vp(page, 98_635)).toHaveAttribute("data-delta", "+30");
  await expect(vp(page, 98_630)).toHaveAttribute("data-delta", "−26");
  await expect(vp(page, 98_630)).toHaveAttribute("title", /Δ day −60 USD \(sellers\)/);
  // the swing's rows are empty now: no bar where the day has no bin
  await expect(vp(page, 98_600).getByTestId("vp-bar")).toHaveCount(0);
  await expect(vp(page, 98_600).getByTestId("vp-line")).toHaveCount(0);
  // And the choice is saved for this DOM
  await page.reload();
  await expect(page.getByTestId("head-vp")).toHaveAttribute("data-span", "day");
  expect(await page.evaluate(() => JSON.parse(window.localStorage.getItem("adl.monitor.profileSpan.v1") ?? "{}"))).toEqual({ "dom:panel": "day" });
});

for (const font of [null, "Verdana"]) {
  test(`the VP header and its toggle never clip their words${font ? ` (${font}, wider like CI's Linux fonts)` : ""}`, async ({ page }) => {
    if (font) {
      await page.addInitScript((f) => {
        document.addEventListener("DOMContentLoaded", () => {
          const style = document.createElement("style");
          style.textContent = `html, body, table, button, select { font-family: ${f} !important; }`;
          document.head.appendChild(style);
        });
      }, font);
    }
    for (const width of [1600, 1920]) {
      await open(page, width);
      await page.goto("/");
      await expect(page.getByTestId("vp-span-swing")).toBeVisible();
      for (const id of ["vp-span-swing", "vp-span-day"]) {
        expect(await page.getByTestId(id).evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      }
      // the "Δ bar width" setting beside them stays inside the DOM, its words whole
      const group = (await page.getByTestId("vp-span").boundingBox())!;
      const setting = page.getByTestId("delta-width");
      const label = (await setting.locator("xpath=..").boundingBox())!;
      expect(label.x + label.width).toBeLessThanOrEqual(group.x + group.width + 0.5);
      expect(await page.getByTestId("vp-span").evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      expect(await setting.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      await expect(setting.locator("xpath=..")).toHaveText(/^Δ bar width/);
      // the header's words, when there are any, fit inside the column whole
      const head = page.getByTestId("head-vp");
      await expect.poll(() => head.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
      const words = page.getByTestId("vp-head-text");
      const text = await words.textContent();
      if (text) {
        const h = (await head.boundingBox())!;
        const w = (await words.boundingBox())!;
        expect(w.x + w.width).toBeLessThanOrEqual(h.x + h.width + 0.5);
      }
    }
  });
}

test("Scenario: both on the chart", async ({ page }) => {
  await open(page);
  await page.goto("/?test");
  await expect(page.getByTestId("close-5m")).not.toHaveText("–");
  await expect.poll(async () => (await lines(page, "5m"))?.swing.length).toBe(3);
  expect((await lines(page, "5m"))!.day).toEqual([]);
  // When I set the 5-minute chart's profile to Both
  const group = page.getByTestId("vp-span-5m");
  await expect(group.getByRole("button", { name: "Swing" })).toHaveAttribute("aria-pressed", "true");
  await group.getByRole("button", { name: "Both" }).click();
  await expect(group.getByRole("button", { name: "Both" })).toHaveAttribute("aria-pressed", "true");
  // Then the swing and day profiles both show, each with its POC/VAH/VAL lines, the day's dashed
  await expect.poll(async () => (await lines(page, "5m"))?.day.length).toBe(3);
  const drawn = (await lines(page, "5m"))!;
  expect(drawn.swing.map((l) => [l.mark, l.price, l.dashed])).toEqual([["VAH", 98_615, false], ["POC", 98_602.5, false], ["VAL", 98_590, false]]);
  expect(drawn.day.map((l) => [l.mark, l.price, l.dashed])).toEqual([["VAH", 98_645, true], ["POC", 98_637.5, true], ["VAL", 98_630, true]]);
  expect(drawn.day.map((l) => l.color)).toEqual(["#D420B4", "#E5364F", "#D97A0B"]);
  expect(drawn.swing.map((l) => l.color)).toEqual(drawn.day.map((l) => l.color));
  const day = await page.evaluate(() => window.__adlCharts?.["5m"]?.dayVolumeProfile() ?? null);
  expect(day?.bars.length).toBe(3);
  expect(day?.kind).toBe("day");
  await expect(page.getByTestId("vpvr-5m")).toContainText("VPVR · POC 98,602.5");
  await expect(page.getByTestId("vpvr-day-5m")).toHaveText("Day VP · POC 98,637.5 · VA 98,630.0–98,645.0");
  // the 30 s chart keeps its own choice (Swing)
  expect((await lines(page, "30s"))!.day).toEqual([]);
  await expect(page.getByTestId("vpvr-day-30s")).toHaveCount(0);
  // Day alone: no swing profile on that chart; saved per chart across a reload
  await page.getByTestId("vp-span-30s").getByRole("button", { name: "Day" }).click();
  await expect.poll(async () => (await lines(page, "30s"))?.swing.length).toBe(0);
  await expect.poll(async () => (await lines(page, "30s"))?.day.length).toBe(3);
  await page.reload();
  await expect(page.getByTestId("vp-span-5m").getByRole("button", { name: "Both" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("vp-span-30s").getByRole("button", { name: "Day" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(async () => (await lines(page, "5m"))?.day.length).toBe(3);
  await expect.poll(async () => (await lines(page, "5m"))?.swing.length).toBe(3);
});
