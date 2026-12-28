// The DOM's "+/− 5m" columns (#390, owner 2026-12-28): the liquidity added minus pulled at each
// price over the last 5 minutes, one net number in BTC.
//
// The amounts are the book messages' `added` and `pulled` levels (`BookData`: at least 5 BTC
// added at a level, or gone from it without trading there, since the last message; size that
// traded is consumed, not pulled), the same flags the price cell and the Shadow lane show. Each
// one counts from the server's time of its message until it is 5 minutes old, then leaves the sum
// (a rolling window); none is kept beyond it. Nothing is read from the server: after a page load
// the sums are empty and fill over 5 minutes.
//
// Where a row's number goes: prices above the current price in Right 2, below it in Right 1, only
// the 10 rows on each side; the current price's own row on the side the last trade hit (a buy
// lifts the asks: Right 2; a sell hits the bids: Right 1). The owner (2026-12-28): the yellow ⚑
// added/pulled flag moves there too, next to the row's number ("⚑ +26.0"), on any row, when the
// Shadow lane is off (with it on, the lane shows the flags). Pure, the clock comes in as `now`.
import { bucketOf, type BookSide } from "./book";

/** The window (owner): 5 minutes. */
export const WINDOW_MS = 5 * 60_000;
/** The rows that fill on each side of the current price (owner: 10 above, 10 below). */
export const NET_ROWS = 10;
/** A bound on the amounts kept: far more than 5 minutes of flags (about 2 a second at most). */
export const MAX_AMOUNTS = 20_000;

interface Amount {
  side: BookSide;
  price: number;
  /** + added, − pulled (BTC). */
  btc: number;
  /** The server's time of the message (ms). */
  at: number;
}

export type NetColumn = "r1" | "r2";

export interface NetCell {
  /** BTC added − pulled at the row in the window. */
  btc: number;
  column: NetColumn;
}

/** The amounts of the last 5 minutes, oldest first, with their sums by side and price kept as
 * they come and go, so reading the sums never walks the window. */
export class NetLiquidity {
  private amounts: Amount[] = [];
  private head = 0;
  private sums: Record<BookSide, Map<number, number>> = { bid: new Map(), ask: new Map() };

  /** One added (+) or pulled (−) amount at `at`; out-of-order times are treated as `at`. */
  add(side: BookSide, price: number, btc: number, at: number): void {
    if (!Number.isFinite(btc) || btc === 0) return;
    this.amounts.push({ side, price, btc, at });
    this.move(side, price, btc);
    if (this.amounts.length - this.head > MAX_AMOUNTS) this.drop();
  }

  /** Remove every amount older than the window at `now`: one that is exactly 5 minutes old still
   * counts; a millisecond later it is gone. */
  expire(now: number): void {
    while (this.head < this.amounts.length) {
      const a = this.amounts[this.head];
      if (a === undefined || now - a.at <= WINDOW_MS) break;
      this.drop();
    }
    // compact now and then, so the array never holds more than the window
    if (this.head > 1024 && this.head * 2 > this.amounts.length) {
      this.amounts = this.amounts.slice(this.head);
      this.head = 0;
    }
  }

  /** The net BTC by side and exact price (the sums of the amounts in the window). */
  bySide(side: BookSide): ReadonlyMap<number, number> {
    return this.sums[side];
  }

  /** How many amounts are in the window. */
  get size(): number {
    return this.amounts.length - this.head;
  }

  private drop(): void {
    const a = this.amounts[this.head];
    this.head += 1;
    if (a) this.move(a.side, a.price, -a.btc);
  }

  private move(side: BookSide, price: number, btc: number): void {
    const map = this.sums[side];
    const next = (map.get(price) ?? 0) + btc;
    // a sum back to (about) nothing leaves the map: the row shows no number, not "+0.0"
    if (Math.abs(next) < 1e-9) map.delete(price);
    else map.set(price, next);
  }
}

/** The net BTC by ladder row: each side's prices in their bucket (bids round down, asks up, as
 * the book), both sides summed. */
export function netByRow(net: NetLiquidity, group: number, tick: number): Map<number, number> {
  const out = new Map<number, number>();
  for (const side of ["bid", "ask"] as const) {
    for (const [price, btc] of net.bySide(side)) {
      const row = bucketOf(price, group, side, tick);
      out.set(row, (out.get(row) ?? 0) + btc);
    }
  }
  for (const [row, btc] of out) if (Math.abs(btc) < 0.05) out.delete(row); // prints as ±0.0
  return out;
}

/** The column of the row at `index` (top first) against the current price's row at `at`: above
 * in Right 2, below in Right 1, the price's own row on the last trade's side (a buy: Right 2). */
export function columnAt(index: number, at: number, lastSide: "buy" | "sell" | null): NetColumn {
  return index < at ? "r2" : index > at ? "r1" : lastSide === "buy" ? "r2" : "r1";
}

/** #399: how many rows `price` is above the current price's row `last` (negative: below), on
 * rows `step` USD apart; counted from the price, not from the screen, so it holds while the owner
 * has scrolled the price off the ladder. */
export function rowsAbove(price: number, last: number, step: number): number {
  return Math.round((Math.round(price * 100) - Math.round(last * 100)) / Math.round(step * 100));
}

/** Each shown row's number and column: the 10 rows above the current price in Right 2, the 10
 * below in Right 1, the current price's row on the last trade's side. `prices` top (highest)
 * first, `step` USD apart; `last` the current price's row, null when there is none (no number
 * then). #399: the 10 rows are counted from the price, on the screen or not. */
export function placeNet(
  byRow: ReadonlyMap<number, number>,
  prices: readonly number[],
  last: number | null,
  lastSide: "buy" | "sell" | null,
  step: number,
): Map<number, NetCell> {
  const out = new Map<number, NetCell>();
  if (last === null || !(step > 0)) return out;
  for (const price of prices) {
    const above = rowsAbove(price, last, step);
    if (Math.abs(above) > NET_ROWS) continue;
    const btc = byRow.get(price);
    if (btc === undefined) continue;
    out.set(price, { btc, column: columnAt(-above, 0, lastSide) });
  }
  return out;
}

const one = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** "+26.0", "−8.1": the sign is the reading (added or pulled), not only the colour. */
export function formatNet(btc: number): string {
  const text = one.format(Math.abs(btc));
  return btc > 0 ? `+${text}` : `−${text}`;
}
