// Times & Trades (handoff "Flow column"): two tapes of the same prints, filtered by size in the
// coin. The server sends every trade; the filters are views, not streams (ADR 0008). The owner
// sets each tape's threshold (#102, tapeFilters.ts). #113: a row is one aggressive order (the
// fills of one millisecond and side, prints.ts) unless the owner turns aggregation off, and the
// filter applies to the row's size: the order's when aggregated, the fill's when not.
import type { TapeTrade } from "../schema";
import { single, type Print } from "./prints";
import { formatThreshold } from "./tapeFilters";
import { clockMs } from "./time";

export const BIG_PLAYERS_BTC = 1;
export const TAPE_MIN_BTC = 0.1;
export const WINDOW_MS = 5 * 60_000;
/** Rows each tape always has room for (#113): its box is this tall, full or empty. */
export const BIG_ROWS = 15;
export const SMALL_ROWS = 30;
/** Rows drawn per tape, the newest; past the box's height they scroll. */
export const DRAWN_ROWS = 60;

/** The tape's rows of `minBtc` or more, newest first, at most `limit`: the prints (aggregated)
 * or each of their fills, newest first. */
export function tapeRows(prints: readonly Print[], minBtc: number, aggregate: boolean, limit = DRAWN_ROWS): Print[] {
  const out: Print[] = [];
  for (const p of prints) {
    if (aggregate) {
      if (p.btc >= minBtc) out.push(p);
    } else {
      for (let i = p.fills.length - 1; i >= 0; i -= 1) {
        const fill = p.fills[i];
        if (fill !== undefined && fill.amount_btc >= minBtc) out.push(p.fills.length === 1 ? p : singleOf(fill));
      }
    }
    if (out.length >= limit) return out.slice(0, limit);
  }
  return out;
}

// The same row object for the same fill, frame after frame, so its memoised row does not redraw.
const singles = new WeakMap<TapeTrade, Print>();
function singleOf(fill: TapeTrade): Print {
  let row = singles.get(fill);
  if (row === undefined) {
    row = single(fill);
    singles.set(fill, row);
  }
  return row;
}

/** A row flashes when it is this new by the server's clock (#113). */
export const FLASH_MS = 2000;

export function isFresh(at: number, now: number): boolean {
  return now - at < FLASH_MS;
}

/** The new row's flash: none under `prefers-reduced-motion`, nor for an old row (the welcome's
 * 5 minutes). */
export function flashClass(reducedMotion: boolean, fresh: boolean): string {
  return fresh && !reducedMotion ? "row-flash" : "";
}

export interface Summary {
  prints: number;
  buy: number;
  sell: number;
  net: number;
}

/** "Last 5 min" of one tape: its rows (orders or fills) of `minBtc` or more. `now` is the
 * server's time of the last message (ms): the page never ages data by its own clock. Block
 * trades are off the book: on the tape, but in no aggression figure. */
export function summarize(prints: readonly Print[], minBtc: number, now: number, aggregate = true): Summary {
  let count = 0;
  let buy = 0;
  let sell = 0;
  for (const p of prints) {
    if (p.at < now - WINDOW_MS) break;
    if (p.block) continue;
    const sizes = aggregate ? [p.btc] : p.fills.map((f) => f.amount_btc);
    for (const btc of sizes) {
      if (btc < minBtc) continue;
      count += 1;
      if (p.side === "buy") buy += btc;
      else sell += btc;
    }
  }
  return { prints: count, buy, sell, net: buy - sell };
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

/** One price, or a sweep's first and last: "44,250.0→44,253.5". */
export function formatRange(first: number, last: number, decimals = 1): string {
  const a = formatPrice(first, decimals);
  return first === last ? a : `${a}→${formatPrice(last, decimals)}`;
}

/** HH:MM:SS.mmm in BRT (#114: lib/time.ts formats every time on the screen). */
export function formatTime(iso: string): string {
  return clockMs(iso);
}

/** The tape's 5-minute line, with its threshold: "Last 5 min ≥ 2 BTC: 3 prints · …". */
export function summaryLine(s: Summary, minBtc: number): string {
  return (
    `Last 5 min ≥ ${formatThreshold(minBtc)} BTC: ${s.prints} print${s.prints === 1 ? "" : "s"} · buy ${formatBtc(s.buy)} · ` +
    `sell ${formatBtc(s.sell)} · net ${formatSigned(s.net)} BTC`
  );
}
