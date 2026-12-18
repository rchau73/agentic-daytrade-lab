// Aggregated prints (#113): Deribit reports one aggressive order as one fill per price level it
// sweeps, all at the same millisecond. Fills of the same millisecond and the same side are one
// print: the summed BTC and USD, the first and last price (by Deribit's trade sequence) and the
// number of fills, "×7". Block trades never join a book order.
import type { TapeTrade } from "../schema";

/** Prints this big are bold (handoff), as `large` on a single trade. */
export const LARGE_BTC = 20;

export interface Print {
  /** The first fill's id: a stable React key while more fills join. */
  id: string;
  /** Millisecond, side and block: what makes fills one order. */
  key: string;
  time: string;
  /** `time` in ms, parsed once: the meter and the summaries read it every frame. */
  at: number;
  side: "buy" | "sell";
  block: boolean;
  /** Prices of the first and the last fill, by sequence. */
  first: number;
  last: number;
  btc: number;
  usd: number;
  /** The fills, oldest first (by sequence). */
  fills: TapeTrade[];
}

export function printKey(t: TapeTrade): string {
  return `${t.time}|${t.side}|${t.block ? "b" : ""}`;
}

/** Fills in Deribit's order: by time, then sequence. */
export function byTimeAndSeq(a: TapeTrade, b: TapeTrade): number {
  if (a.time !== b.time) return a.time < b.time ? -1 : 1;
  return a.seq - b.seq;
}

/** A new print of `fill`, or `print` with `fill` joined (a new object: rows redraw by identity). */
export function joinFill(print: Print | undefined, fill: TapeTrade): Print {
  if (print === undefined) {
    return {
      id: fill.id,
      key: printKey(fill),
      time: fill.time,
      at: Date.parse(fill.time),
      side: fill.side,
      block: fill.block,
      first: fill.price,
      last: fill.price,
      btc: fill.amount_btc,
      usd: fill.amount,
      fills: [fill],
    };
  }
  const fills = [...print.fills, fill].sort(byTimeAndSeq);
  return {
    ...print,
    first: fills[0]?.price ?? fill.price,
    last: fills[fills.length - 1]?.price ?? fill.price,
    btc: print.btc + fill.amount_btc,
    usd: print.usd + fill.amount,
    fills,
  };
}

/** The prints of `trades` (any order), newest first. */
export function aggregate(trades: readonly TapeTrade[]): Print[] {
  const byKey = new Map<string, Print>();
  for (const t of [...trades].sort(byTimeAndSeq)) byKey.set(printKey(t), joinFill(byKey.get(printKey(t)), t));
  return [...byKey.values()].sort((a, b) => (a.time < b.time ? 1 : a.time > b.time ? -1 : 0));
}

/** A single trade as a print of one fill: the tape's rows when aggregation is off. */
export function single(fill: TapeTrade): Print {
  return joinFill(undefined, fill);
}
