// The Cockpit's narrow DOM (#348): the 5-minute averages on the ladder and each level's memory,
// against the fake server (e2e/fixtures.ts). The ladder starts at 5 USD rows, centred on the last
// price (98,620): from 98,720 at the top to 98,525 at the bottom.
import { expect, test, type Page } from "@playwright/test";
import type { LevelMemoryData, Timeframe } from "../src/schema";
import { fakeServer, history, NOW } from "./fixtures";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

/** The 5-minute history with the newest closed candle's averages set (the forming one's are
 * far away: the ladder must not read them). */
async function averages(page: Page, ema9: number, sma20: number, vwap: number) {
  await page.route("**/api/candles?*", (route) => {
    const tf = new URL(route.request().url()).searchParams.get("tf") as Timeframe;
    const h = history(tf);
    if (tf === "5m") {
      const n = h.indicators.length;
      h.indicators[n - 2] = { ...h.indicators[n - 2]!, ema9, sma20, vwap };
      h.indicators[n - 1] = { ...h.indicators[n - 1]!, ema9: 1, sma20: 1, vwap: 1 };
    }
    return route.fulfill({ json: h });
  });
}

async function open(page: Page) {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
}

const row = (page: Page, price: number) => page.locator(`[data-testid="ladder-row"][data-price="${price}"]`);

test("Scenario: an average on the ladder, and one off it", async ({ page }) => {
  await open(page);
  // Given EMA 9 at 98,612.5 and group 5, VWAP 98,833.1 above the ladder's top, SMA 20 below it
  await averages(page, 98_612.5, 98_400, 98_833.1);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "5", exact: true })).toHaveAttribute("aria-pressed", "true");
  // Then the 98,610 row's price is green and its label says "EMA 9 98,612.5 (5 min)"
  const price = row(page, 98_610).getByTestId("ladder-price");
  await expect(price).toHaveAttribute("title", "EMA 9 98,612.5 (5 min)");
  await expect(price).toHaveCSS("color", "rgb(63, 185, 80)");
  await expect(price).toContainText("EMA 9 98,612.5 (5 min)"); // its words for a screen reader
  // And a pinned line "▲ VWAP 98,833.1 +213" shows above the ladder (the last price 98,620)
  const above = page.getByTestId("average-above");
  await expect(above).toHaveText("▲ VWAP 98,833.1 +213");
  await expect(above).toHaveCSS("color", "rgb(240, 243, 246)");
  const ladderTop = await page.getByTestId("ladder").evaluate((el) => el.getBoundingClientRect().top);
  expect(await above.evaluate((el) => el.getBoundingClientRect().bottom)).toBeLessThanOrEqual(ladderTop);
  await expect(page.getByTestId("average-below")).toHaveText("▼ SMA 20 98,400.0 −220");
  await expect(page.getByTestId("average-below")).toHaveCSS("color", "rgb(227, 179, 65)");
  // the sizes have one decimal
  await expect(row(page, 98_615).getByTestId("ladder-bid")).toHaveText(/^\d+\.\d$/);
});

function memory(): LevelMemoryData {
  // absorption at 98,600 at 23:31 BRT; the price back there at 23:50 BRT, and it held
  return {
    asset: "BTC",
    as_of: iso(NOW),
    since: "2026-12-17T00:00:00.000Z",
    live_since: "2026-12-17T20:00:00.000Z",
    candles_until: iso(NOW - 30),
    level_usd: 5,
    near_bp: 3,
    away_bp: 12,
    break_bp: 6,
    levels: [
      {
        price: 98_600,
        events: [
          {
            id: "live:A-b-1",
            kind: "absorbed",
            source: "live",
            time: "2026-12-18T02:31:07.000Z",
            last: "2026-12-18T02:31:09.000Z",
            price: 98_601,
            side: "support",
            text: "1.21M USD sold, 540k absorbed, 2.1x the average, bids held",
            revisits: [{ at: "2026-12-18T02:50:00.000Z", outcome: "held" }],
            revisit_count: 1,
            checked_until: iso(NOW - 30),
          },
          {
            id: "pull:s:98600:1",
            kind: "pulled",
            source: "book",
            time: "2026-12-18T01:10:00.000Z",
            last: "2026-12-18T01:10:20.000Z",
            price: 98_600,
            side: "support",
            text: "12.0 BTC pulled from the bids (2 pulls)",
            revisits: [],
            revisit_count: 0,
            checked_until: iso(NOW - 30),
          },
        ],
      },
      {
        price: 98_650,
        events: [
          {
            id: "journal:d1",
            kind: "defended",
            source: "journal",
            time: "2026-12-18T13:50:00.000Z",
            last: "2026-12-18T13:50:00.000Z",
            price: 98_652.5,
            side: "resistance",
            text: "R 98,652.5, 2 tests, score 80",
            revisits: [],
            revisit_count: 0,
            checked_until: iso(NOW - 30),
          },
        ],
      },
    ],
  };
}

test("Scenario: a level remembers", async ({ page }) => {
  await open(page);
  await page.route("**/api/level-memory", (route) => route.fulfill({ json: memory() }));
  await page.goto("/");
  // Given absorption at 98,600 at 23:31 and the price back at 98,600 at 23:50
  const mark = row(page, 98_600).getByTestId("memory-mark");
  // Then the 98,600 row shows ⊠ (the newest event of the row)
  await expect(mark).toHaveText("⊠");
  await expect(mark).toHaveCSS("color", "rgb(244, 114, 182)");
  await expect(mark).toHaveAttribute("aria-label", "98,600: absorbed, 17/12 23:31 BRT; 1 more here. Show the details");
  await expect(row(page, 98_650).getByTestId("memory-mark")).toHaveText("R");
  // and its line says "revisited once since"
  await mark.click();
  await expect(mark).toHaveAttribute("aria-expanded", "true");
  const detail = page.getByTestId("memory-detail");
  await expect(detail).toContainText(
    "98,600: absorbed. 1.21M USD sold, 540k absorbed, 2.1x the average, bids held, 17/12 23:31 BRT. Revisited once since: held.",
  );
  await expect(detail).toContainText("Earlier here: ⇣ pulled 17/12 22:10 BRT.");
  // a level never revisited says so; the keyboard opens it too
  await row(page, 98_650).getByTestId("memory-mark").focus();
  await page.keyboard.press("Enter");
  await expect(detail).toContainText("98,650: defended. R 98,652.5, 2 tests, score 80, 10:50 BRT. Not revisited since.");
  await page.getByTestId("memory-detail-close").click();
  await expect(detail).toHaveCount(0);
  // the legend, in the marks' colours
  const legend = page.getByTestId("dom-legend");
  await expect(legend).toContainText("⊠ absorbed");
  await expect(legend).toContainText("↺ delta turned");
  await expect(legend).toContainText("S defended");
  await expect(legend).toContainText("◇ iceberg?");
  await expect(legend).toContainText("⇣ pulled");
  await expect(legend).toContainText("5 min:EMA 9SMA 20SMA200VWAP"); // #416: the SMA200 too
  await expect(page.getByTestId("memory-since")).toHaveText(
    "Kept: the last 5 days (UTC); live marks since 17/12 17:00 BRT",
  );
});
