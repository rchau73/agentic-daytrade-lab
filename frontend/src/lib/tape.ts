// Times & Trades (handoff "Flow column"): two tapes of the same trades, filtered by size in the
// coin, and the aggression of the last 5 minutes. The server sends every trade; the filters are
// views, not streams (ADR 0008). The owner sets each tape's threshold (#102, tapeFilters.ts).
import type { TapeTrade } from "../schema";
import { formatThreshold } from "./tapeFilters";

export const BIG_PLAYERS_BTC = 5;
export const TAPE_MIN_BTC = 1;
export const WINDOW_MS = 5 * 60_000;

/** The trades of `minBtc` or more, as they are given (newest first on the page). */
export function filterTape(trades: readonly TapeTrade[], minBtc: number): TapeTrade[] {
  return trades.filter((t) => t.amount_btc >= minBtc);
}

export interface Summary {
  prints: number;
  buy: number;
  sell: number;
  net: number;
}

/** "Last 5 min" of one tape, and the aggression bar (>= 1 BTC). `now` is the server's time of
 * the last message (ms): the page never ages data by its own clock. Block trades are off the
 * book: on the tape, but in no aggression figure. */
export function summarize(trades: readonly TapeTrade[], minBtc: number, now: number): Summary {
  let prints = 0;
  let buy = 0;
  let sell = 0;
  for (const t of trades) {
    if (t.block || t.amount_btc < minBtc || Date.parse(t.time) < now - WINDOW_MS) continue;
    prints += 1;
    if (t.side === "buy") buy += t.amount_btc;
    else sell += t.amount_btc;
  }
  return { prints, buy, sell, net: buy - sell };
}

const btc2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function formatBtc(value: number): string {
  return btc2.format(value);
}

export function formatSigned(value: number): string {
  const text = btc2.format(Math.abs(value));
  if (text === "0.00") return text;
  return value > 0 ? `+${text}` : `−${text}`;
}

const thousands = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** USD in thousands: 1,234,567 → "1,235k"; under 500 USD, "<1k". */
export function formatUsdK(usd: number): string {
  if (usd < 500) return "<1k";
  return `${thousands.format(usd / 1000)}k`;
}

export function formatPrice(price: number, decimals: number): string {
  return price.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

/** HH:MM:SS in UTC. */
export function formatTime(iso: string): string {
  return iso.slice(11, 19);
}

/** The tape's 5-minute line, with its threshold: "Last 5 min ≥ 2 BTC: 3 prints · …". */
export function summaryLine(s: Summary, minBtc: number): string {
  return (
    `Last 5 min ≥ ${formatThreshold(minBtc)} BTC: ${s.prints} print${s.prints === 1 ? "" : "s"} · buy ${formatBtc(s.buy)} · ` +
    `sell ${formatBtc(s.sell)} · net ${formatSigned(s.net)} BTC`
  );
}
