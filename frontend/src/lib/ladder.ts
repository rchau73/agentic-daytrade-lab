// The DOM as a price ladder (#113): a fixed column of price rows, one per group step, where the
// last price moves up and down. It recenters on the price when the price comes within 20 % of
// the ladder's height from either edge (the usual ladder behaviour: Sierra Chart, Jigsaw,
// ATAS), when the owner presses ⟳ Center, or when the grouping (the zoom) changes. Each row also
// shows the BTC traded there since the last recenter: sells (hitting the bids) and buys
// (lifting the asks). Prices are worked in whole cents, as in book.ts.
// #399: the owner scrolls it (wheel, drag, keys) to look at other levels (`scroll`); while it is
// scrolled the edge recentering waits, and `back` brings it to the price again keeping the
// traded counts (a look elsewhere is not a new start, as ⟳ Center is).
import type { TapeTrade } from "../schema";
import { bucketOf, type BookSide } from "./book";

/** Recenter when the price is this close to an edge, as a share of the rows. */
export const EDGE = 0.2;

const cents = (usd: number) => Math.round(usd * 100);

/** True when the row `index` (0 at the top) lies within 20 % of the height of an edge, or off
 * the ladder: with 40 rows, rows 0–7 and 32–39. */
export function needsRecenter(index: number, rows: number): boolean {
  const edge = rows * EDGE;
  return index < edge || rows - 1 - index < edge;
}

export interface Traded {
  buy: number;
  sell: number;
}

export interface Last {
  price: number;
  side: "buy" | "sell";
}

export class Ladder {
  /** The top row's price, in cents; null until it is centred on a price. */
  private topCents: number | null = null;
  private group = 1;
  private tick = 0.5;
  /** BTC traded by row price since the last recenter. */
  traded = new Map<number, Traded>();
  last: Last | null = null;
  /** The owner's switch: off, the ladder moves only on ⟳ Center or a new grouping. */
  auto = true;
  /** Bumped by every change the page draws. */
  revision = 0;
  /** #399: the owner scrolled away from the price: no edge recentering until `back` or ⟳ Center. */
  scrolled = false;

  constructor(public readonly rows: number) {}

  /** The price step of a row: the group, or the tick below it. */
  step(): number {
    return Math.max(this.group, this.tick);
  }

  /** The row a price falls in (bids round down, asks up, as in the grouped book). */
  rowOf(price: number, side: BookSide = "bid"): number {
    return bucketOf(price, this.group, side, this.tick);
  }

  /** A new grouping or tick size: the rows change, so the ladder recenters. */
  configure(group: number, tick: number): void {
    if (group === this.group && tick === this.tick) return;
    this.group = group;
    this.tick = tick;
    this.topCents = null;
  }

  centred(): boolean {
    return this.topCents !== null;
  }

  /** The rows' prices, top (highest) to bottom. */
  prices(): number[] {
    const top = this.topCents;
    if (top === null) return [];
    const step = cents(this.step());
    return Array.from({ length: this.rows }, (_, i) => (top - i * step) / 100);
  }

  /** The row index of `price` from the top; may be off the ladder (< 0 or >= rows). */
  indexOf(price: number): number {
    if (this.topCents === null) return -1;
    return Math.round((this.topCents - cents(this.rowOf(price))) / cents(this.step()));
  }

  /** Centre on `price` and start counting the traded volume again. */
  recenter(price: number): void {
    const step = cents(this.step());
    this.topCents = cents(this.rowOf(price)) + Math.floor(this.rows / 2) * step;
    this.traded = new Map();
    this.scrolled = false;
    this.revision += 1;
  }

  /** #399: move the window `rows` rows up (to higher prices; negative: down). Nothing before the
   * ladder has a centre. The rows it reaches are only prices: their sizes come from the book. */
  scroll(rows: number): void {
    if (this.topCents === null || rows === 0 || !Number.isFinite(rows)) return;
    this.topCents += Math.trunc(rows) * cents(this.step());
    this.scrolled = true;
    this.revision += 1;
  }

  /** #399: rows from the ladder's middle row to `price`'s row: positive when the price is above
   * it (scroll up that many to centre it); 0 before the ladder has a centre. */
  offsetOf(price: number): number {
    if (this.topCents === null) return 0;
    return Math.floor(this.rows / 2) - this.indexOf(price);
  }

  /** #399: back on `price` after a scroll, the traded counts kept. */
  back(price: number): void {
    if (this.topCents === null) {
      this.recenter(price);
      return;
    }
    this.topCents = cents(this.rowOf(price)) + Math.floor(this.rows / 2) * cents(this.step());
    this.scrolled = false;
    this.revision += 1;
  }

  /** Recenter if the ladder has no centre yet, or (auto on) the price is near an edge. */
  follow(price: number): void {
    if (this.topCents === null || (this.auto && !this.scrolled && needsRecenter(this.indexOf(price), this.rows))) {
      this.recenter(price);
    }
  }

  /** The fills of the book (blocks are off it), oldest first: the last price, the traded
   * volume at each row, and a recenter when the price nears an edge. */
  addFills(fills: readonly TapeTrade[]): void {
    for (const f of fills) {
      if (f.block) continue;
      this.last = { price: f.price, side: f.side };
      this.follow(f.price);
      const row = this.rowOf(f.price, f.side === "buy" ? "ask" : "bid");
      const now = this.traded.get(row) ?? { buy: 0, sell: 0 };
      this.traded.set(row, f.side === "buy" ? { ...now, buy: now.buy + f.amount_btc } : { ...now, sell: now.sell + f.amount_btc });
      this.revision += 1;
    }
  }
}
