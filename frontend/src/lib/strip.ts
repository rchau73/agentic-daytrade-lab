// The Overview's status strip (#347, design "Cockpit", the owner 2026-12-28): one row of chips,
// each the short form of what its popover says in full. Pure, so every chip's words are
// unit-tested without a page. Nothing here computes a trading figure: the P&L, B and the limits
// come from the server (ADR 0008), the walls and the regime from the recorders.
import type { AccountData, OpenTradeData, RegimeData, WallsData } from "../schema";
import { formatPrice, regimeView, signed, type MeterView, type RegimeTone } from "./account";
import { formatAge, type ChipState, type StreamView } from "./status";
import { noWallsYet } from "../chart/levels";

// --- Data (C10) ----------------------------------------------------------------------------------

export interface DataChipView {
  /** The worst feed's state: ok (all within C10), warn (the stream is lost), stale (past C10). */
  state: ChipState;
  /** "All fresh · oldest 0.4 s", or the stale feed named: "Walls 3 min", "Walls 3 min · +1". */
  text: string;
  /** The words for a screen reader and the tooltip: every feed against its limit. */
  label: string;
}

const RANK: Record<ChipState, number> = { ok: 0, warn: 1, stale: 2 };

/** The Data chip: never hides a stale feed. With every feed fresh, the oldest one's age; else
 * the worst feed by name (stale before warn, then the oldest), and how many more are not fresh. */
export function dataChip(view: StreamView): DataChipView {
  const label = view.chips.map((c) => `${c.label} ${formatAge(c.age)} (${c.state === "ok" ? "fresh" : c.state})`).join(", ");
  const bad = view.chips
    .filter((c) => c.state !== "ok")
    .sort((a, b) => RANK[b.state] - RANK[a.state] || (b.age ?? Infinity) - (a.age ?? Infinity));
  const worst = bad[0];
  if (!worst) {
    const ages = view.chips.map((c) => c.age).filter((a): a is number => a !== null);
    const oldest = ages.length === 0 ? null : Math.max(...ages);
    return { state: "ok", text: `All fresh · oldest ${formatAge(oldest)}`, label: `Data age, C10: ${label}` };
  }
  const more = bad.length > 1 ? ` · +${bad.length - 1}` : "";
  return { state: worst.state, text: `${worst.label} ${formatAge(worst.age)}${more}`, label: `Data age, C10: ${label}` };
}

// --- Day P&L -------------------------------------------------------------------------------------

export interface PnlChipView {
  /** "−0.00610 BTC", or "–". */
  btc: string;
  /** "21 % of target", "⚠ 75 % of drawdown", "Target reached", "Drawdown reached", "–". */
  progress: string;
}

/** The Day P&L chip's words, from the day's meter (the same states and colours). */
export function pnlChip(view: MeterView): PnlChipView {
  const btc = view.btc ?? "–";
  switch (view.state) {
    case "unavailable":
      return { btc, progress: "–" };
    case "gain":
      return { btc, progress: `${view.share ?? 0} % of target` };
    case "target":
      return { btc, progress: "Target reached" };
    case "loss":
      return { btc, progress: `${view.share ?? 0} % of drawdown` };
    case "warn":
      return { btc, progress: `⚠ ${view.share ?? 0} % of drawdown` };
    case "limit":
      return { btc, progress: "Drawdown reached" };
  }
}

// --- Balance -------------------------------------------------------------------------------------

/** "22,700 USD · ½ size", "22,700 USD", "Not connected", "–" (no account message yet). */
export function balanceChip(account: AccountData | null): { text: string; connected: boolean } {
  if (account === null) return { text: "–", connected: false };
  if (!account.connected) return { text: "Not connected", connected: false };
  const money =
    account.balance !== null
      ? `${formatPrice(account.balance)} USD`
      : account.balance_coin !== null
        ? `${account.balance_coin.toFixed(4)} ${account.currency}`
        : "–";
  const half = account.size_factor !== null && account.size_factor < 1;
  const share = account.size_factor === 0.5 ? "½" : `×${account.size_factor}`;
  return { text: half ? `${money} · ${share} size` : money, connected: true };
}

// --- Gamma ---------------------------------------------------------------------------------------

export interface GammaChipView {
  tone: RegimeTone;
  /** "▼ Negative", "Unknown". */
  label: string;
  /** "flip 99,100", "no flip", or null when unknown. */
  flip: string | null;
  /** Why it is unknown, when it is. */
  reason: string | null;
}

const WORD: Record<Exclude<RegimeTone, "unknown">, string> = {
  positive: "▲ Positive",
  negative: "▼ Negative",
  neutral: "◆ Neutral",
};

/** The Gamma chip. #347: the card said "Unknown · No walls yet" while the charts drew the walls:
 * it read only the account stream's `regime` (every 5 s, its own read of the wall file), and
 * before that message came, or while that stream was lost, it said "No walls yet". The walls the
 * charts draw carry their own regime and flip (the `walls` message, the same recorded row), so the
 * chip reads those first and the account's regime only when the charts have no walls. */
export function gammaChip(regime: RegimeData | null, latest: WallsData | null | undefined): GammaChipView {
  if (latest && !noWallsYet(latest) && latest.regime !== null) {
    return {
      tone: latest.regime,
      label: WORD[latest.regime],
      flip: latest.flip === null ? "no flip" : `flip ${formatPrice(latest.flip)}`,
      reason: null,
    };
  }
  const view = regimeView(regime);
  if (view.tone === "unknown") return { tone: "unknown", label: "Unknown", flip: null, reason: view.meaning };
  return {
    tone: view.tone,
    label: WORD[view.tone],
    flip: regime?.flip == null ? "no flip" : `flip ${formatPrice(regime.flip)}`,
    reason: null,
  };
}

// --- the bot's trade -----------------------------------------------------------------------------

export interface TradeChipView {
  /** "flat", "loading", "long", "short": the chip's colour. */
  tone: "flat" | "loading" | "long" | "short";
  /** "Short 2/5 · avg 46,455.5 · +12.0 bp", "Flat", "Loading…". */
  text: string;
}

/** The bot's trade in one line: side, slices, average entry and its move in bp at `last`. */
export function tradeChip(trade: OpenTradeData | null | undefined, last: number | null | undefined): TradeChipView {
  if (trade === undefined) return { tone: "loading", text: "Loading…" };
  if (trade === null) return { tone: "flat", text: "Flat" };
  const long = trade.side === "buy";
  const parts = [`${long ? "Long" : "Short"} ${trade.slices}/${trade.max_slices}`];
  if (trade.average_entry !== null) {
    parts.push(`avg ${trade.average_entry.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}`);
    if (last !== null && last !== undefined && trade.open > 0) {
      const move = (last / trade.average_entry - 1) * 10_000;
      parts.push(`${signed(long ? move : -move, 1)} bp`);
    }
  } else {
    parts.push(trade.status);
  }
  return { tone: long ? "long" : "short", text: parts.join(" · ") };
}
