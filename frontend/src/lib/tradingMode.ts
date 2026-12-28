// The test-mode switch (#227, PRD C12): one owner switch, `counted` or `test`, written by the
// monitor (`POST /api/settings/trading-mode`) and reread by the bot every minute. A trade's mode
// is fixed when it opens: the open trade keeps its mode. Test trades count in no metric, book,
// tile or analyst result, and have their own limits on the same B (-0.5 % a day, -1.5 % a week).
// #372 (owner, 2026-12-28): the screen says "Test · not counted", so it never reads as paper
// trading: test trades are real testnet orders. Words only: the stored value stays `test`.
import type { PerformanceTest, TradingMode, TradingModeView } from "../schema";
import { formatPnlBtc, formatPnlUsd } from "./account";
import { ManualApi } from "./manualDesk";

export const MODE_API = "/api/settings/trading-mode";
/** The bot rereads the switch every minute; the page reads it again as often. */
export const MODE_REFRESH_MS = 30_000;
const DASH = "–";

export const MODE_LABEL: Record<TradingMode, string> = { counted: "Counted", test: "Test · not counted" };

/** The confirmation before the switch changes: what it does, in the owner's words (#227). */
export function consequence(to: TradingMode): { title: string; text: string; confirm: string } {
  if (to === "test") {
    return {
      title: "Switch to test (not counted)?",
      text:
        "New trades will not count in your metrics; the open trade keeps its mode. " +
        "Test trades still send real testnet orders, count in no book, tile, win rate, analyst result or C3–C5, " +
        "and stop at their own limits: −0.5 % of B a day, −1.5 % of B a week. The bot applies it within a minute.",
      confirm: "Switch to test (not counted)",
    };
  }
  return {
    title: "Switch back to counted?",
    text:
      "New trades will count in your metrics and in C3–C5 again; the open trade keeps its mode. " +
      "The bot applies it within a minute.",
    confirm: "Switch to counted",
  };
}

/** The banner while the switch says test: text and colour, never colour alone. */
export const BANNER_TITLE = "TEST · NOT COUNTED";
export const BANNER =
  "real testnet orders that count in no book or limit: new trades are in no metric (books, tiles, win rate, analyst) or C3–C5, and stop at their own test limits, −0.5 % of B a day, −1.5 % a week.";

/** The top bar's switch, in words: the mode and since when. */
export function switchView(view: TradingModeView | null): { label: string; detail: string; next: TradingMode } {
  if (view === null) return { label: "Mode unknown", detail: "not read yet", next: "test" };
  const since = view.changed_at ? ` since ${view.changed_at.slice(0, 16).replace("T", " ")} UTC` : "";
  const detail =
    view.problem !== null
      ? `the switch file was ignored (counted): ${view.problem}`
      : view.mode === "test"
        ? `new trades are test trades${since}`
        : `new trades count${since}`;
  return { label: view.mode === "test" ? MODE_LABEL.test : "Counted mode", detail, next: view.mode === "test" ? "counted" : "test" };
}

/** The Test panel's figures (#227), in words. */
export interface TestPanelView {
  today: string;
  week: string;
  daily: string;
  weekly: string;
  trades: string;
  pnl: string;
  fees: string;
  reached: string | null;
}

function used(pct: number | null): string {
  return pct === null ? "0 % used" : `${Math.round(pct)} % used`;
}

function money(btc: number | null, usd: number | null): string {
  if (btc === null) return DASH;
  return `${formatPnlBtc(btc, 8)}${usd === null ? "" : ` · ${formatPnlUsd(usd)}`}`;
}

export function testPanel(t: PerformanceTest): TestPanelView {
  const closed = t.wins + t.losses;
  const limit = (pct: number, btc: number | null) =>
    `−${pct.toLocaleString("en-US", { maximumFractionDigits: 1 })} % of B${btc === null ? "" : ` (${formatPnlBtc(btc, 8)})`}`;
  const reached = t.daily_reached
    ? "Test daily drawdown reached: no test entry until 00:00 UTC"
    : t.weekly_reached
      ? "Test weekly drawdown reached: no test entry until Monday 00:00 UTC"
      : null;
  return {
    today: money(t.today_btc, t.today_usd),
    week: money(t.week_btc, t.week_usd),
    daily: `${limit(t.daily_limit_pct, t.daily_limit_btc)} · ${used(t.of_daily_pct)}`,
    weekly: `${limit(t.weekly_limit_pct, t.weekly_limit_btc)} · ${used(t.of_weekly_pct)}`,
    trades: `${t.trades.length === 1 ? "1 test trade" : `${t.trades.length} test trades`}${closed > 0 ? ` · ${t.wins} won, ${t.losses} lost` : ""}`,
    pnl: t.pnl_usd === null ? DASH : formatPnlUsd(t.pnl_usd),
    fees: t.fees_usd === null ? DASH : formatPnlUsd(-t.fees_usd),
    reached,
  };
}

async function answer(response: Response, what: string): Promise<TradingModeView> {
  if (response.ok) return (await response.json()) as TradingModeView;
  const detail = await response
    .json()
    .then((body: { detail?: unknown }) => body.detail)
    .catch(() => null);
  throw new Error(typeof detail === "string" ? detail : `${what}: ${response.status}`);
}

export async function fetchMode(signal?: AbortSignal): Promise<TradingModeView> {
  return answer(await fetch(MODE_API, { signal }), `GET ${MODE_API}`);
}

/** POST the mode with the page's session token, behind the monitor's write guard (#370), as the
 * manual desk does: a refusal (403) or a failure throws with the monitor's words. */
export async function saveMode(mode: TradingMode, api: ManualApi = new ManualApi()): Promise<TradingModeView> {
  const sent = await api.request("POST", MODE_API, { mode });
  if (sent.http >= 200 && sent.http < 300) return sent.json as TradingModeView;
  throw new Error(sent.detail ?? `POST ${MODE_API}: ${sent.http === 0 ? "no answer" : sent.http}`);
}
