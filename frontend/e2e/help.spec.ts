// #372: the ? Help page and its bilingual guide, against the mocked API (e2e/fixtures.ts). The
// guide is bundled with the page: Help makes no request of its own, and never one that acts.
import { expect, test, type Page } from "@playwright/test";
import { fakeServer } from "./fixtures";

/** Every request that could act (a manual order, the bot's Auto, a setting), with its method. */
function acting(page: Page): string[] {
  const seen: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (/^\/api\/(manual|bot|settings)/.test(url.pathname) && request.method() !== "GET") seen.push(`${request.method()} ${url.pathname}`);
  });
  return seen;
}

test.describe("in English", () => {
  test.use({ locale: "en-US" });

  test("Scenario: open Help from the menu, read a chapter, search, and the ? key", async ({ page }) => {
    await page.setViewportSize({ width: 1600, height: 1000 });
    await fakeServer(page);
    const writes = acting(page);
    await page.goto("/");
    await page.getByTestId("nav-help").click();
    await expect(page).toHaveURL(/\/help$/);
    await expect(page.getByTestId("nav-help")).toHaveAttribute("aria-current", "page");
    await expect(page.getByTestId("help-home")).toContainText("00 · Start here");
    await expect(page.getByTestId("help-lang-en")).toHaveAttribute("aria-pressed", "true");

    await page.getByTestId("help-chapter-manual").first().click();
    await expect(page).toHaveURL(/\/help\/manual$/);
    await expect(page.getByTestId("help-content")).toContainText("It asks no confirmation.");

    // typing "?" in a field types it; elsewhere it opens Help
    await page.getByTestId("help-search").fill("flatten?");
    await expect(page).toHaveURL(/\/help\/manual$/);
    await page.getByTestId("help-search").fill("flatten confirmation");
    await expect(page.getByTestId("help-results")).toContainText("03 Manual trades › Flatten");
    await page.getByTestId("help-results").getByRole("link", { name: /Flatten/ }).click();
    await expect(page).toHaveURL(/\/help\/manual#flatten$/);
    await expect(page.locator("#help-flatten")).toBeInViewport();

    await page.getByTestId("nav-overview").click();
    await page.keyboard.press("?");
    await expect(page).toHaveURL(/\/help$/);
    expect(writes).toEqual([]);
    await page.screenshot({ path: "test-results/help.png" });
  });

  test("an unknown anchor opens the chapter top and says the section moved", async ({ page }) => {
    await fakeServer(page);
    await page.goto("/help/manual#nowhere");
    await expect(page.getByTestId("help-chapter")).toHaveAttribute("data-chapter", "manual");
    await expect(page.getByTestId("help-moved")).toBeVisible();
  });
});

test.describe("in Portuguese", () => {
  test.use({ locale: "pt-BR" });

  test("Scenario: a contextual link in Portuguese opens the pt-BR section, and the language is remembered", async ({ page }) => {
    await page.setViewportSize({ width: 1600, height: 1000 });
    await fakeServer(page);
    const writes = acting(page);
    await page.goto("/");
    // the strip's help is the last line of each chip's popover (nothing beside the chips)
    await page.getByTestId("chip-auto").click();
    await page.getByTestId("chip-auto-panel").getByTestId("help-text-go").click();
    await expect(page).toHaveURL(/\/help\/auto-test-paused#auto-chip$/);
    await expect(page.getByTestId("help-content")).toHaveAttribute("lang", "pt-BR");
    await expect(page.locator("#help-auto-chip")).toHaveText("O chip Auto");
    await expect(page.locator("#help-auto-test-paused")).toContainText("Auto, Teste e pausado");

    // a panel's "?" opens two lines in Portuguese and its deep link
    await page.getByTestId("nav-overview").click();
    await page.getByTestId("help-reading-flow-dom").click();
    await expect(page.getByTestId("help-reading-flow-dom-panel")).toContainText("O DOM");
    await page.getByTestId("help-reading-flow-dom-panel").getByTestId("help-link-go").click();
    await expect(page).toHaveURL(/\/help\/reading-flow#dom$/);
    await expect(page.getByTestId("help-lang-pt-BR")).toHaveAttribute("aria-pressed", "true");

    await page.getByTestId("help-lang-en").click();
    await page.reload();
    await expect(page.locator("#help-dom")).toHaveText("The DOM");
    expect(writes).toEqual([]);
  });

  test("Scenario: phone: the chapters behind a menu, nothing scrolls sideways, every ? 44 px", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await fakeServer(page);
    await page.goto("/help/reading-flow");
    await expect(page.getByTestId("help-chapters-menu")).toBeVisible();
    await expect(page.getByTestId("help-chapters-menu")).toContainText("Capítulos ▾");
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(wide).toBe(false);
    await page.goto("/");
    const sizes = await page.locator("[data-testid^='help-'][aria-expanded]").evaluateAll((els) =>
      els.filter((e) => (e as HTMLElement).offsetParent !== null).map((e) => ({ id: e.getAttribute("data-testid"), width: e.getBoundingClientRect().width, height: e.getBoundingClientRect().height })),
    );
    expect(sizes.length).toBeGreaterThan(0);
    expect(sizes.filter((b) => Math.min(b.width, b.height) < 44)).toEqual([]);
  });
});
