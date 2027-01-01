// Times & Trades and the DOM (#29, #102, #113), against the fake `/ws/flow` of fixtures.ts.
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { book, envelope, fakeServer, MID, NOW, print } from "./fixtures";

async function box(page: Page, id: string) {
  return page.getByTestId(id).evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height };
  });
}

async function open(page: Page, width: number, height = 1000): Promise<WebSocketRoute[]> {
  await page.setViewportSize({ width, height });
  const flow: WebSocketRoute[] = [];
  await fakeServer(page, flow);
  await page.goto("/");
  await expect(page.getByTestId("tape-big")).toContainText("7.50");
  return flow;
}

test("Scenario: the tape is live", async ({ page }) => {
  const flow = await open(page, 1600);
  // When a trade prints on Deribit (the server relays it)
  const sentAt = Date.now();
  flow.at(-1)!.send(envelope("trade", { trades: [print("live-1", 12.34, "sell"), print("live-2", 0.55, "buy")] }));
  // Then it is at the top of the tape within 1 second
  const top = page.getByTestId("tape-big").locator("tbody tr").first();
  await expect(top).toContainText("12.34", { timeout: 1000 });
  // #349: ▼ and the red background carry the side; the word stays in the row's name
  await expect(top.getByTestId("tape-arrow")).toHaveText("▼");
  await expect(top).toHaveAttribute("aria-label", /^Sell 12\.34 BTC at /);
  expect(Date.now() - sentAt).toBeLessThan(1000);
  // the flow tape takes the orders of 0.1 to 1 BTC
  await expect(page.getByTestId("tape-small").locator("tbody tr").first()).toContainText("0.55");
});

test("Scenario: the big-player tape", async ({ page }) => {
  // Given trades of 0.4, 2.0 and 7.5 BTC (the fake server's welcome)
  await open(page, 1600);
  await page.getByTestId("tape-big-filter").selectOption("5");
  // Then the >= 5 BTC tape shows only the 7.5 BTC trade and the flow tape (0.1 to 1 BTC) the 0.4
  const big = page.getByTestId("tape-big").locator("tbody tr");
  await expect(big).toHaveCount(1);
  await expect(big.first()).toContainText("7.50");
  await expect(page.getByTestId("tape-small").getByTestId("tape-btc")).toHaveText(["0.40"]);
});

test("Scenario: liquidity pulled is visible", async ({ page }) => {
  const flow = await open(page, 1600);
  flow.at(-1)!.send(envelope("book", book(20, { asks: [[MID, 50], [MID + 1, 3]] })));
  const best = page.locator(`[data-testid="ladder-row"][data-price="${MID}"]`);
  await expect(best.getByTestId("ladder-ask")).toHaveText("50.0"); // #348: one decimal
  // When 50 resting at the best ask disappear without a trade (the server flags it pulled)
  flow.at(-1)!.send(
    envelope("book", { ...book(0), snapshot: false, asks: [[MID, 0]], pulled: [[MID, 50]] }),
  );
  // Then that level flashes as pulled (#182: in the Shadow lane, 3 s, then a 2 s fade), and the
  // flag goes after 5 s of the server's clock
  await expect(best.getByTestId("book-flag")).toHaveText("⚑ pulled");
  flow.at(-1)!.send(
    JSON.stringify({ ...JSON.parse(envelope("book", { ...book(0), snapshot: false })), ts: "2026-12-18T14:00:05.000Z" }),
  );
  await expect(best.getByTestId("book-flag")).toHaveCount(0);
  await expect(best.getByTestId("ladder-ask")).toHaveText("");
});

test("Scenario: phone layout", async ({ page }) => {
  // Given a 390 px wide viewport
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeServer(page);
  await page.goto("/");
  // Then the tape and the DOM sit below the chart as tabs
  const thirty = await box(page, "chart-30s");
  const aggression = await box(page, "aggression");
  expect(aggression.y).toBeGreaterThanOrEqual(thirty.y + thirty.height);
  const big = page.getByRole("tab", { name: "≥ 1 BTC" });
  await expect(big).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("tape-big")).toContainText("7.50");
  await expect(page.getByTestId("tape-big").locator("tbody tr")).toHaveCount(2);
  await expect(page.getByTestId("dom")).toHaveCount(0);
  const tabs = page.getByRole("tab");
  for (const tab of await tabs.all()) expect((await tab.boundingBox())!.height).toBeGreaterThanOrEqual(44);

  await page.getByRole("tab", { name: "0.1–1 BTC" }).click();
  await expect(page.getByTestId("tape-small").locator("tbody tr")).toHaveCount(1);
  await expect(page.getByTestId("tape-big")).toHaveCount(0);

  await page.getByRole("tab", { name: "Book" }).click();
  await expect(page.getByRole("tab", { name: "Book" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("ladder-row")).toHaveCount(28);
  const dom = await box(page, "dom");
  expect(dom.y).toBeGreaterThan(thirty.y + thirty.height);
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]!);
});

test("phone: the flow tape's tab names the saved band (#358), and follows a change", async ({ page }) => {
  await page.addInitScript(() => {
    // once: a reload keeps what the owner chose
    if (!window.localStorage.getItem("adl.monitor.flowBand.v1")) {
      window.localStorage.setItem("adl.monitor.flowBand.v1", JSON.stringify({ min: 0.2, max: 2 }));
    }
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeServer(page);
  await page.goto("/");
  await expect(page.getByRole("tab", { name: "0.1–1 BTC" })).toHaveCount(0);
  await page.getByRole("tab", { name: "0.2–2 BTC" }).click();
  await expect(page.getByTestId("tape-small-title")).toHaveText("T&T · flow 0.2–2 BTC");
  // the owner widens the band in the tape's header: the tab follows, and it is remembered
  await page.getByTestId("tape-small-max").selectOption("5");
  await expect(page.getByRole("tab", { name: "0.2–5 BTC" })).toHaveAttribute("aria-selected", "true");
  await page.reload();
  await expect(page.getByRole("tab", { name: "0.2–5 BTC" })).toBeVisible();
});

test("desktop: the DOM is the third column, the tapes the fourth (#347), grouped by 1 to 1000, 5 by default", async ({ page }) => {
  await open(page, 1600);
  const dom = await box(page, "dom");
  const thirty = await box(page, "chart-30s");
  const five = await box(page, "chart-5m");
  // right of the charts, as tall as the 5 min chart, from the top of the grid
  expect(dom.x).toBeGreaterThan(thirty.x + thirty.width);
  expect(Math.abs(dom.y - five.y)).toBeLessThan(2);
  expect(dom.height).toBeGreaterThan(five.height - 20);
  await expect(page.getByTestId("ladder-row")).toHaveCount(40);
  // the tapes on the right of it, at the page's edge
  const tape = await box(page, "tape-big");
  expect(tape.x).toBeGreaterThan(dom.x + dom.width - 1);
  expect(tape.x + tape.width).toBeGreaterThan(1600 - 20);

  // #348: the columns are Bid | Price | Ask | the memory mark, and 5 USD is the default group;
  // #390: the VP · Δ column first (#396: Swing by default), the +/− 5m pair (Right 1, Right 2) after the mark
  await expect(page.getByTestId("ladder").locator("thead th")).toHaveText([/^(VP · Δ Swing|Swing|S|)$/, "Bid", "Price", "Ask", "Level memory", "+/− 5m", /Shadow/]);
  const fiveUsd = page.getByRole("button", { name: "5", exact: true });
  await expect(fiveUsd).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "10", exact: true }).click();
  await expect(page.getByRole("button", { name: "10", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(fiveUsd).toHaveAttribute("aria-pressed", "false");
  // 40 bids 0.5 apart under 98,620: buckets 98,610 and 98,600, on a ladder of 10 USD rows
  await expect(page.getByTestId("ladder-row")).toHaveCount(40);
  const bids = page.getByTestId("ladder-bid").filter({ hasText: /\d/ });
  await expect(bids).toHaveCount(2);
  await expect(page.locator('[data-testid="ladder-row"][data-price="98610"]')).toContainText("98,610");
  await page.getByRole("button", { name: "0.1", exact: true }).click();
  await expect(page.getByTestId("below-tick")).toContainText("Below the tick size (0.5)");
  await expect(page.getByTestId("ladder-row")).toHaveCount(40);
});

// --- #102: owner-set size filters, the feed's kind, green and red rows ------------------------

test("Scenario: the owner raises the big-player filter (0.5, 1, 2, 5, 10 or 20 BTC)", async ({ page }) => {
  // Given the big-player tape at its default, 1 BTC
  await open(page, 1600);
  const big = page.getByTestId("tape-big");
  await expect(page.getByTestId("tape-big-title")).toHaveText("T&T · big players ≥ 1 BTC");
  await expect(big.locator("tbody tr")).toHaveCount(2);
  // the select offers the six sizes only (owner, 2026-12-28; 0.5 added 2027-01-01)
  await expect(page.getByTestId("tape-big-filter").locator("option")).toHaveText(["0.5 BTC", "1 BTC", "2 BTC", "5 BTC", "10 BTC", "20 BTC"]);
  // When the owner picks 5 BTC
  await page.getByTestId("tape-big-filter").selectOption("5");
  // Then only the 7.5 BTC trade shows, the title reads "≥ 5 BTC"
  await expect(page.getByTestId("tape-big-title")).toHaveText("T&T · big players ≥ 5 BTC");
  await expect(big.getByTestId("tape-btc")).toHaveText(["7.50"]);
  await expect(page.getByTestId("tape-big-summary")).toContainText("Last 5 min ≥ 5 BTC: 1 print");
  // the aggression meter follows the lower threshold (0.1 BTC)
  await expect(page.getByTestId("aggression")).toContainText("Aggression ≥ 0.1 BTC");
  // and the choice survives a reload
  await page.reload();
  await expect(page.getByTestId("tape-big-title")).toHaveText("T&T · big players ≥ 5 BTC");
  await expect(page.getByTestId("tape-big-filter")).toHaveValue("5");
});

test("a big-player filter saved that is not a choice (0.2 BTC) reads as 1 BTC", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("adl.monitor.tapes.v1", JSON.stringify({ big: 0.2, small: 0.1 })));
  await open(page, 1600);
  await expect(page.getByTestId("tape-big-title")).toHaveText("T&T · big players ≥ 1 BTC");
  await expect(page.getByTestId("tape-big-filter")).toHaveValue("1");
});

test("a saved 0.5 BTC big-player filter is kept (owner, 2027-01-01: quiet days)", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("adl.monitor.tapes.v1", JSON.stringify({ big: 0.5, small: 0.1 })));
  await open(page, 1600);
  await expect(page.getByTestId("tape-big-title")).toHaveText("T&T · big players ≥ 0.5 BTC");
  await expect(page.getByTestId("tape-big-filter")).toHaveValue("0.5");
});

test("Scenario: the flow's direction at a glance", async ({ page }) => {
  const flow = await open(page, 1600);
  await page.getByTestId("tape-big-filter").selectOption("5");
  // Given 3 buys then 2 sells above the threshold (5 BTC)
  flow.at(-1)!.send(
    envelope("trade", {
      trades: [
        print("b1", 5, "buy"),
        print("b2", 8, "buy"),
        print("b3", 100, "buy"),
        print("s1", 6, "sell"),
        print("s2", 60, "sell"),
      ],
    }),
  );
  const rows = page.getByTestId("tape-big").locator("tbody tr");
  await expect(rows).toHaveCount(6); // and the welcome's 7.5 BTC buy
  // Then (#349) the buy rows have the strong green background, the sell rows the strong red,
  // white text, ▲ or ▼
  for (const row of await rows.all()) {
    const side = await row.getAttribute("data-side");
    const style = await row.evaluate((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).color]);
    expect(style[1]).toBe("rgb(255, 255, 255)");
    if (side === "buy") {
      expect(style[0]).toBe("rgb(11, 90, 77)");
      await expect(row.getByTestId("tape-arrow")).toHaveText("▲");
    } else {
      expect(style[0]).toBe("rgb(140, 38, 38)");
      await expect(row.getByTestId("tape-arrow")).toHaveText("▼");
    }
    await expect(row).not.toContainText(/Buy|Sell/);
  }
  const sides = await rows.evaluateAll((els) => els.map((el) => el.getAttribute("data-side")));
  expect(sides.filter((s) => s === "buy")).toHaveLength(4);
  expect(sides.filter((s) => s === "sell")).toHaveLength(2);
});

test("Scenario: a 54 BTC sell", async ({ page }) => {
  const flow = await open(page, 1600);
  // Given a 54 BTC sell print
  flow.at(-1)!.send(envelope("trade", { trades: [print("s54", 54, "sell"), print("b12", 12, "buy"), print("b120", 120, "buy")] }));
  const row = page.getByTestId("tape-big").locator("tbody tr").filter({ hasText: "54.00" });
  // Then the big players row has the sell background and its size is blue and bold
  await expect(row).toHaveAttribute("data-side", "sell");
  expect(await row.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(140, 38, 38)");
  const size = row.getByTestId("tape-btc");
  expect(await size.evaluate((el) => [getComputedStyle(el).color, getComputedStyle(el).fontWeight])).toEqual([
    "rgb(146, 200, 255)",
    "700",
  ]);
  // the other tiers: 12 BTC orange, 120 BTC yellow; under 10 BTC white and not bold
  const color = (text: string) =>
    page.getByTestId("tape-big").locator("tbody tr").filter({ hasText: text }).getByTestId("tape-btc").evaluate((el) => getComputedStyle(el).color);
  expect(await color("12.00")).toBe("rgb(255, 179, 102)");
  expect(await color("120.00")).toBe("rgb(255, 225, 77)");
  expect(await color("7.50")).toBe("rgb(255, 255, 255)");
  // and the legend names the tiers
  await expect(page.getByTestId("tape-big-legend")).toHaveText("▲ buy▼ sell≥10≥20≥50≥100BTC");
});

test("Scenario: noise is merged", async ({ page }) => {
  const flow = await open(page, 1600);
  // Given 6 fills of one 0.6 BTC buy in the same millisecond, and a 0.05 BTC print
  const at = NOW * 1000 - 5_000;
  flow.at(-1)!.send(
    envelope("trade", {
      trades: [
        ...Array.from({ length: 6 }, (_, i) => print(`n${i}`, 0.1, "buy", 98_620 + i * 0.5, at)),
        print("dust", 0.05, "sell", 98_620, at + 300),
      ],
    }),
  );
  // Then the flow T&T shows one 0.60 row (and drops the 0.05)
  const rows = page.getByTestId("tape-small").locator("tbody tr");
  await expect(rows.first().getByTestId("tape-btc")).toHaveText("0.60");
  await expect(rows.first()).toHaveAttribute("data-fills", "6");
  await expect(rows.first()).toHaveAttribute("aria-label", /^Buy 0\.60 BTC at 98,620\.0 to 98,622\.5, .* BRT, 6 fills$/);
  await expect(rows.first().getByTestId("tape-time")).toHaveText(/^10:59:55\.0$/);
  await expect(rows).toHaveCount(2); // and the welcome's 0.4
});

test("Scenario: the pulse", async ({ page }) => {
  const flow = await open(page, 1600);
  // Given net sellers in each of the last 20 seconds (orders in the band, 0.1 to under 1 BTC)
  // and a 3 BTC sell 25 s ago, a big player's: not in the pulse (owner, 2026-12-28)
  const now = NOW * 1000 + 60_500;
  flow.at(-1)!.send(
    envelope("trade", {
      trades: [
        ...Array.from({ length: 20 }, (_, i) => print(`p${i}`, i < 10 ? 0.3 : 0.8, "sell", MID, now - i * 1000)),
        print("big", 3, "sell", MID, now - 25_000),
      ],
    }),
  );
  flow.at(-1)!.send(JSON.stringify({ ...JSON.parse(envelope("book", { ...book(0), snapshot: false })), ts: new Date(now).toISOString() }));
  // Then the strip's last 20 cells are red, the stronger seconds more opaque
  const cells = page.getByTestId("tape-small-pulse").getByTestId("pulse-cell");
  await expect(cells).toHaveCount(60);
  await expect.poll(() => cells.evaluateAll((els) => els.slice(-20).map((el) => el.getAttribute("data-side")))).toEqual(
    Array(20).fill("sell"),
  );
  const sides = await cells.evaluateAll((els) => els.slice(0, 40).map((el) => el.getAttribute("data-side")));
  expect(sides.every((s) => s === "none")).toBe(true);
  const levels = await cells.evaluateAll((els) => els.slice(-20).map((el) => Number(el.getAttribute("data-level"))));
  expect(levels.slice(-10)).toEqual(Array(10).fill(1)); // 0.3 BTC a second
  expect(levels.slice(0, 10)).toEqual(Array(10).fill(2)); // 0.8 BTC a second
  expect(await cells.last().evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgba(140, 38, 38, 0.35)");
  // and "net 60 s" under it, the legend saying which orders it counts
  await expect(page.getByTestId("tape-small-net")).toHaveText("net 60 s, 0.1–1 BTC ▼ −11.00 BTC");
  await expect(page.getByTestId("tape-small-pulse")).toHaveAttribute(
    "aria-label",
    /^Last 60 s of orders from 0\.1 to under 1 BTC, .*20 s net sellers, 0 s net buyers/,
  );
});

test("Scenario: in US hours the owner widens the flow T&T band", async ({ page }) => {
  // Given trades of 0.4, 2.0 and 7.5 BTC (the fake server's welcome) and the default band
  await open(page, 1600);
  const small = page.getByTestId("tape-small");
  const lower = page.getByRole("combobox", { name: /^Flow T&T lower bound, BTC/ });
  const upper = page.getByRole("combobox", { name: /^Flow T&T upper bound, BTC/ });
  await expect(page.getByTestId("tape-small-title")).toHaveText("T&T · flow 0.1–1 BTC");
  await expect(lower).toHaveValue("0.1");
  await expect(upper).toHaveValue("1");
  await expect(lower.locator("option")).toHaveText(["0.05", "0.1", "0.2", "0.5"]);
  await expect(upper.locator("option")).toHaveText(["0.5 BTC", "1 BTC", "2 BTC", "5 BTC", "10 BTC"]);
  await expect(small.getByTestId("tape-btc")).toHaveText(["0.40"]);
  // When the owner sets the upper bound to 5 BTC: the 2.0 BTC order joins, the 7.5 stays out
  await upper.selectOption("5");
  await expect(page.getByTestId("tape-small-title")).toHaveText("T&T · flow 0.1–5 BTC");
  await expect(small.getByTestId("tape-btc")).toHaveText(["2.00", "0.40"]);
  await expect(page.getByTestId("tape-small-net")).toContainText("net 60 s, 0.1–5 BTC");
  // and the lower bound to 0.5 BTC: the 0.4 goes
  await lower.selectOption("0.5");
  await expect(small.getByTestId("tape-btc")).toHaveText(["2.00"]);
  await expect(page.getByTestId("tape-small-summary")).toHaveText("Under 0.5 BTC dropped; one order, one row");
  // the lower must stay below the upper: 0.5 BTC is not offered as the upper bound now
  await expect(upper.locator('option[value="0.5"]')).toBeDisabled();
  // and the band survives a reload
  await page.reload();
  await expect(page.getByTestId("tape-small-title")).toHaveText("T&T · flow 0.5–5 BTC");
  await expect(lower).toHaveValue("0.5");
  await expect(upper).toHaveValue("5");
});

test("a flow band saved that is not valid reads as 0.1 to under 1 BTC", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("adl.monitor.flowBand.v1", JSON.stringify({ min: 0.5, max: 0.5 })));
  await open(page, 1600);
  await expect(page.getByTestId("tape-small-title")).toHaveText("T&T · flow 0.1–1 BTC");
});

test("Scenario: no key", async ({ page }) => {
  // Given no read-only key (the server says the flow is on the 100 ms channels)
  await open(page, 1600);
  // Then the Data chip's popover says "flow: 100 ms"
  await page.getByTestId("chip-data").click();
  await expect(page.getByTestId("flow-feed")).toBeVisible();
  await expect(page.getByTestId("flow-feed")).toHaveText("flow: 100 ms");
});

// --- #113: aggregated prints, tapes sized in rows, the meter, the ladder ----------------------

test("the tapes show at least 15 and 30 rows, at a height that does not shrink or grow", async ({ page }) => {
  // #397: where no panel sizes them (the phone), the #113 boxes of 15 and 30 rows; in the
  // Cockpit's grid each box is as tall as its panel (e2e/tapeFit.spec.ts), still in whole rows
  const flow = await open(page, 390);
  const big = page.getByTestId("tape-big");
  await expect(big.locator("tbody tr")).toHaveCount(2); // 7.5 and 2.0 at the new 1 BTC default
  const rowHeight = await big.locator("tbody tr").first().evaluate((el) => el.getBoundingClientRect().height);
  const height = (id: string) => page.getByTestId(id).evaluate((el) => el.clientHeight);
  const bigBox = await height("tape-big-box");
  // a header row and 15 (30) rows
  expect(bigBox).toBeGreaterThanOrEqual(16 * rowHeight);
  expect(bigBox).toBeLessThan(17 * rowHeight);
  // Many more prints: the box keeps its height and scrolls
  flow.at(-1)!.send(envelope("trade", { trades: Array.from({ length: 40 }, (_, i) => print(`m${i}`, 2 + i)) }));
  await expect(big.locator("tbody tr")).toHaveCount(42);
  expect(await height("tape-big-box")).toBe(bigBox);
  await page.getByRole("tab", { name: "0.1–1 BTC" }).click();
  const smallBox = await height("tape-small-box");
  expect(smallBox).toBeGreaterThanOrEqual(31 * rowHeight);
  expect(smallBox).toBeLessThan(32 * rowHeight);
});

test("in the Cockpit the tapes' boxes keep their height as prints come, in whole rows", async ({ page }) => {
  const flow = await open(page, 1600);
  const big = page.getByTestId("tape-big");
  await expect(big.locator("tbody tr")).toHaveCount(2);
  const height = (id: string) => page.getByTestId(id).evaluate((el) => el.clientHeight);
  const bigBox = await height("tape-big-box");
  const smallBox = await height("tape-small-box");
  // the rows the box shows whole under its header row (by its fractional height: clientHeight rounds)
  const exact = (id: string) => page.getByTestId(id).evaluate((el) => el.getBoundingClientRect().height);
  await expect(page.getByTestId("tape-big-box")).toHaveAttribute("data-rows", String(Math.floor((await exact("tape-big-box")) / 20) - 1));
  await expect(page.getByTestId("tape-small-box")).toHaveAttribute("data-rows", String(Math.floor((await exact("tape-small-box")) / 20) - 1));
  // Many more prints: the boxes keep their height and scroll
  flow.at(-1)!.send(envelope("trade", { trades: Array.from({ length: 40 }, (_, i) => print(`m${i}`, 2 + i)) }));
  await expect(big.locator("tbody tr")).toHaveCount(42);
  expect(await height("tape-big-box")).toBe(bigBox);
  expect(await height("tape-small-box")).toBe(smallBox);
});

test("Scenario: one sweep is one print, and aggregation can be turned off on the big players", async ({ page }) => {
  const flow = await open(page, 1600);
  // Given 7 buy fills at the same millisecond, 0.3 BTC in total, from 44,250.0 to 44,253.5
  const at = NOW * 1000 - 10_000;
  const prices = [44_250.0, 44_250.5, 44_251.0, 44_251.5, 44_252.0, 44_253.0, 44_253.5];
  const sizes = [0.03, 0.05, 0.04, 0.06, 0.04, 0.05, 0.03];
  flow.at(-1)!.send(
    envelope("trade", { trades: prices.map((p, i) => print(`f${i}`, sizes[i]!, "buy", p, at)) }),
  );
  // Then the flow tape shows one buy row of 0.3 BTC at the sweep's last price, 7 fills
  const top = page.getByTestId("tape-small").locator("tbody tr").first();
  await expect(top.getByTestId("tape-price")).toHaveText("44,253.5");
  await expect(top.getByTestId("tape-btc")).toHaveText("0.30");
  await expect(top).toHaveAttribute("data-fills", "7");
  await expect(top).toHaveAttribute("aria-label", /^Buy 0\.30 BTC at 44,250\.0 to 44,253\.5, .*, 7 fills$/);
  await expect(page.getByTestId("aggregate-switch")).toHaveAttribute("aria-pressed", "true");
  // With aggregation off the flow tape still merges one order's fills (#349: the noise out)
  await page.getByTestId("aggregate-switch").click();
  await expect(page.getByTestId("aggregate-switch")).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("tape-small").locator("tbody tr").filter({ hasText: "44,25" })).toHaveCount(1);
  await page.reload();
  await expect(page.getByTestId("aggregate-switch")).toHaveAttribute("aria-pressed", "false");
});

test("the aggression meter: decayed buy and sell, the net's speed, the day's delta, the half-life", async ({ page }) => {
  await open(page, 1600);
  const meter = page.getByTestId("aggression");
  await expect(meter).toContainText("Aggression ≥ 0.1 BTC");
  await expect(page.getByTestId("aggression-meter")).toBeVisible();
  // 7.9 BTC of buys and 2 of sells, 30 s old at a 15 s half-life: a quarter of each
  await expect(page.getByTestId("aggression-buy")).toHaveText("▲ Buy 1.98 BTC");
  await expect(page.getByTestId("aggression-sell")).toHaveText("▼ Sell 0.50 BTC");
  await expect(page.getByTestId("aggression-net")).toContainText("Net +1.48 BTC ▲");
  await expect(page.getByTestId("aggression-net")).toContainText("BTC/s");
  // the server's day so far, at the 0.1 BTC filter
  await expect(page.getByTestId("aggression-day")).toHaveText("Since 21:00 BRT (00:00 UTC): net +5.90 BTC");
  const sixty = page.getByRole("button", { name: "Half-life 60 s" });
  await sixty.click();
  await expect(sixty).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(page.getByRole("button", { name: "Half-life 60 s" })).toHaveAttribute("aria-pressed", "true");
});

test("a new row flashes, except under reduced motion", async ({ page }) => {
  const flow = await open(page, 1600);
  const top = page.getByTestId("tape-big").locator("tbody tr").first();
  // the welcome's 30 s old prints do not flash
  await expect(top).not.toHaveClass(/row-flash/);
  flow.at(-1)!.send(envelope("trade", { trades: [print("new-1", 3, "buy", MID, NOW * 1000 - 200)] }));
  await expect(top).toContainText("3.00");
  await expect(top).toHaveClass(/row-flash/);
  await page.emulateMedia({ reducedMotion: "reduce" });
  flow.at(-1)!.send(envelope("trade", { trades: [print("new-2", 4, "buy", MID, NOW * 1000 - 100)] }));
  await expect(top).toContainText("4.00");
  await expect(top).not.toHaveClass(/row-flash/);
});

test("Scenario: the ladder recenters near the edge", async ({ page }) => {
  const flow = await open(page, 1600);
  await page.getByRole("button", { name: "1", exact: true }).click(); // the scenario's 1 USD rows
  const rows = page.getByTestId("ladder-row");
  await expect(rows).toHaveCount(40);
  const top = () => rows.first().getAttribute("data-price");
  const lastIndex = () =>
    rows.evaluateAll((els) => els.findIndex((el) => el.getAttribute("data-last") === "true"));
  // centred on the last price (98,620): 98,640 at the top
  await expect.poll(top).toBe("98640");
  expect(await lastIndex()).toBe(20);
  // Given a ladder of 40 rows and the price 6 rows from the top: it recenters on the price
  flow.at(-1)!.send(envelope("trade", { trades: [print("up", 0.5, "buy", 98_634)] }));
  await expect.poll(top).toBe("98654");
  expect(await lastIndex()).toBe(20);
  // And it does not recenter while the price stays in the middle 60 %
  flow.at(-1)!.send(envelope("trade", { trades: [print("mid", 0.2, "sell", 98_630)] }));
  await expect.poll(lastIndex).toBe(24);
  expect(await top()).toBe("98654");
  // ⟳ Center forces it
  await page.getByTestId("ladder-center").click();
  await expect.poll(top).toBe("98650");
  // With auto-center off, the price may reach the edge
  await page.getByTestId("ladder-auto").click();
  await expect(page.getByTestId("ladder-auto")).toHaveAttribute("aria-pressed", "false");
  flow.at(-1)!.send(envelope("trade", { trades: [print("edge", 0.2, "buy", 98_648)] }));
  await expect.poll(lastIndex).toBe(2);
  expect(await top()).toBe("98650");
});

test("the Flow card says whether the entries' gate is met (#347), with the bot's own ratio", async ({ page }) => {
  // Given the welcome's prints: buy 0.4 + 7.5 BTC, sell 2.0 BTC (every print, as the gate reads)
  const flow = await open(page, 1600);
  const gate = page.getByTestId("flow-gate");
  await expect(gate).toHaveText("Gate 1.2× met · buy");
  await expect(gate).toHaveAttribute("title", /half-life 15 s/);
  // When the sellers take over, 1.2× the buyers
  flow.at(-1)!.send(envelope("trade", { trades: [print("g1", 9.5, "sell")] }));
  // 11.5 sell against 7.9 buy: about 1.46×
  await expect(gate).toHaveText("Gate 1.2× met · sell");
  // and when neither side leads by 1.2×
  flow.at(-1)!.send(envelope("trade", { trades: [print("g2", 3.0, "buy")] }));
  await expect(gate).toHaveText("Gate 1.2× not met");
});

test("no gate line when the gate's settings cannot be read", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await fakeServer(page);
  await page.route("**/api/entry-gate", (route) => route.fulfill({ status: 503, body: "down" }));
  await page.goto("/");
  await expect(page.getByTestId("flow-ratio")).toBeVisible();
  await expect(page.getByTestId("flow-gate")).toHaveCount(0);
});
