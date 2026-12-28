// Grouping the DOM (handoff "DOM"): the server sends every level within 3,000 USD of the mid,
// and the page sums them into buckets of 0.01 to 1000 USD. Asks round up and bids round down, so
// a bucket never crosses the mid. Prices are worked in whole cents so 98,619.5 / 10 never
// becomes 9,861.949999.

export type BookSide = "bid" | "ask";
export type Level = [price: number, btc: number];

/** #348: 5 USD added, and the default: the Cockpit's narrow DOM reads 5 USD rows. */
export const GROUPS = [0.01, 0.1, 1, 5, 10, 100, 1000] as const;
export type Group = (typeof GROUPS)[number];
export const DEFAULT_GROUP: Group = 5;

export interface Row {
  /** The bucket's price: its lower edge for bids, its upper edge for asks. */
  price: number;
  btc: number;
}

const cents = (usd: number) => Math.round(usd * 100);

/** Below the tick size every tick is its own row: grouping by less than a tick changes nothing. */
export function belowTick(group: number, tick: number): boolean {
  return cents(group) < cents(tick);
}

/** The bucket a price falls in, for one side. */
export function bucketOf(price: number, group: number, side: BookSide, tick: number): number {
  if (belowTick(group, tick)) return price;
  const g = cents(group);
  const c = cents(price);
  const bucket = side === "ask" ? Math.ceil(c / g) * g : Math.floor(c / g) * g;
  return bucket / 100;
}

/** The levels of one side summed by bucket, best first (bids high to low, asks low to high). */
export function groupBook(levels: readonly Level[], group: number, side: BookSide, tick: number): Row[] {
  const sums = new Map<number, number>();
  for (const [price, btc] of levels) {
    const bucket = bucketOf(price, group, side, tick);
    sums.set(bucket, (sums.get(bucket) ?? 0) + btc);
  }
  const rows = [...sums].map(([price, btc]) => ({ price, btc }));
  rows.sort((a, b) => (side === "bid" ? b.price - a.price : a.price - b.price));
  return rows;
}

/** Decimals to print a bucket's price with: none from 1 USD up, the tick's below it. */
export function priceDecimals(group: number, tick: number): number {
  const step = Math.max(group, tick);
  if (step >= 1) return 0;
  return cents(step) % 10 === 0 ? 1 : 2;
}
