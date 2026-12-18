// The aggression meter (#113): buy and sell aggression of the aggregated prints at or above the
// tapes' lower filter, exponentially decayed with a half-life the owner picks (5, 15 or 60 s),
// and the cumulative net delta since 00:00 UTC. Block trades are off the book: in neither.
// "Now" is the server's time of the last message (the page never ages data by its own clock);
// the book's keep-alive moves it at least once a second, so the meter decays with no trades.
import type { DayDeltaData } from "../schema";
import type { Print } from "./prints";

export const HALF_LIVES = [5, 15, 60] as const;
export type HalfLife = (typeof HALF_LIVES)[number];
export const DEFAULT_HALF_LIFE: HalfLife = 15;
/** Prints older than this many half-lives weigh under 0.1 %: the meter stops summing there. */
const HORIZON = 10;

export interface Meter {
  buy: number;
  sell: number;
  net: number;
  /** The net's speed, BTC per second: the decayed net is the flow of the last half-life or so,
   * and a steady flow of r BTC/s settles at r × H / ln 2, so its speed is net × ln 2 / H. */
  speed: number;
}

/** The decayed buy and sell of `prints` (newest first) of `minBtc` or more, at `now` (ms). */
export function meter(prints: readonly Print[], minBtc: number, halfLife: number, now: number): Meter {
  const h = halfLife * 1000;
  let buy = 0;
  let sell = 0;
  for (const p of prints) {
    const age = Math.max(0, now - p.at);
    if (age > HORIZON * h) break;
    if (p.block || p.btc < minBtc) continue;
    const weight = 2 ** (-age / h);
    if (p.side === "buy") buy += p.btc * weight;
    else sell += p.btc * weight;
  }
  const net = buy - sell;
  return { buy, sell, net, speed: (net * Math.LN2) / halfLife };
}

/** An order's size in hundredths of BTC, rounded down: as the server's `size_bucket`. An order
 * is >= a threshold (a hundredth) exactly when its bucket is. */
export function sizeBucket(btc: number): number {
  return Math.floor(btc * 100 + 1e-9);
}

const midnight = (day: string) => `${day}T00:00:00.000Z`;

/** The UTC day's net delta of aggressive orders by size: the server's `day_delta` when the page
 * connects (it counts the trades the page already got), then every print that follows. */
export class DayDelta {
  /** "2026-12-18", or null before the server's `day_delta`. */
  day: string | null = null;
  /** From when it counts: 00:00 UTC, or later when the server started counting later today. */
  since: string | null = null;
  private net = new Map<number, number>();

  load(data: DayDeltaData): void {
    this.day = data.day;
    this.since = data.since;
    this.net = new Map(data.net);
  }

  /** A print appeared (`before` undefined) or grew from `before` to `after`. */
  move(before: Print | undefined, after: Print): void {
    if (this.day === null || after.block) return;
    const day = after.time.slice(0, 10);
    if (day < this.day) return;
    if (day > this.day) {
      this.day = day;
      this.since = midnight(day);
      this.net = new Map();
      before = undefined; // counted on the day before
    }
    const sign = after.side === "buy" ? 1 : -1;
    if (before !== undefined) this.add(sizeBucket(before.btc), -sign * before.btc);
    this.add(sizeBucket(after.btc), sign * after.btc);
  }

  /** Net BTC (buy − sell) of the day's orders of `minBtc` or more; null before the first load. */
  cumulative(minBtc: number): number | null {
    if (this.day === null) return null;
    const from = sizeBucket(minBtc);
    let sum = 0;
    for (const [bucket, btc] of this.net) if (bucket >= from) sum += btc;
    return sum;
  }

  private add(bucket: number, btc: number): void {
    const value = (this.net.get(bucket) ?? 0) + btc;
    if (Math.abs(value) < 1e-9) this.net.delete(bucket);
    else this.net.set(bucket, value);
  }
}
