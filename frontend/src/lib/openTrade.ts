import { formatPrice } from "../chart/chartData";
import type { OpenTradeData, TradeStopData } from "../schema";

/** The open-trade card's lines (#191): what is open now, apart from what was built.
 *
 * Exits are a % of the trade (15/20/20/20/25), not whole slices, so "2 of 5" says what was
 * built and the Open line says what is still open: in USD, in % of what was filled and in
 * slices (≈, one decimal, once an exit has taken part of them). Every % is of `filled`. */

export const usd = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 0 });

const pct = (part: number, whole: number) => Math.round((part / whole) * 100);
const slices = (n: number) => `${n} slice${n === 1 ? "" : "s"}`;

/** "25,720 USD · 85 % of 30,260 (≈1.7 slices)"; "30,260 USD · 100 % of 30,260 (2 slices)". */
export function openLine(t: OpenTradeData): string {
  if (t.filled <= 0) return "nothing filled yet";
  const all = Math.abs(t.open - t.filled) < 1;
  const count = all ? slices(t.slices) : `≈${((t.open / t.filled) * t.slices).toFixed(1)} slices`;
  return `${usd(t.open)} USD · ${all ? 100 : pct(t.open, t.filled)} % of ${usd(t.filled)} (${count})`;
}

/** "Built" once the build has ended, "Building" while it is on. */
export const builtLabel = (t: OpenTradeData) => (t.status === "building" ? "Building" : "Built");

/** "2 of 5 slices · average 46,455.5". */
export function builtLine(t: OpenTradeData): string {
  const average = t.average_entry === null ? "" : ` · average ${formatPrice(t.average_entry)}`;
  return `${t.slices} of ${slices(t.max_slices)}${average}`;
}

/** "X1 ✓ 15 % at 46,424.0 · X2 resting 20 % at 46,129.5": each step taken, then what rests. */
export function exitParts(t: OpenTradeData): string[] {
  if (t.exit_steps.length === 0) return t.exits.map((n) => `X${n}`);
  const of = (v: number) => (t.filled > 0 ? `${pct(v, t.filled)} %` : `${usd(v)} USD`);
  const out: string[] = [];
  for (const s of t.exit_steps) {
    if (s.taken > 0) out.push(`X${s.step} ✓ ${of(s.taken)} at ${formatPrice(s.taken_price)}`);
    if (s.resting > 0) out.push(`X${s.step} resting ${of(s.resting)} at ${formatPrice(s.resting_price)}`);
  }
  return out;
}

/** Break-even is the average entry rounded to the tick (0.5) on the trade's side: a stop
 * under 1 USD from the average entry is at break-even. */
export const isBreakEven = (stop: TradeStopData, t: OpenTradeData) =>
  t.average_entry !== null && Math.abs(stop.price - t.average_entry) < 1;

/** "46,455.0 · break-even (25,720 USD)": the price, break-even when it is, the USD it covers. */
export function stopParts(t: OpenTradeData): string[] {
  return t.stops.map(
    (s) => `${formatPrice(s.price)}${isBreakEven(s, t) ? " · break-even" : ""} (${usd(s.amount)} USD)`,
  );
}
