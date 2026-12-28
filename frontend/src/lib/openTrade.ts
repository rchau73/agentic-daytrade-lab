import { formatPrice } from "../chart/chartData";
import type { BotOrdersData, OpenTradeData, TradeStopData } from "../schema";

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

/** The level each exit step's target rests at, from the bot's resting orders (`bot_orders`):
 * step 1 → "X5-edge" (merged levels "X1 + X2"). Only the open trade's targets; the runner has no
 * step. #347: the exit's number is not its level, so the card names both. */
export function exitLevels(t: OpenTradeData, orders: BotOrdersData | null | undefined): Map<number, string> {
  const out = new Map<number, string>();
  if (!orders || orders.trade_id !== t.trade_id) return out;
  for (const o of orders.orders) {
    if (o.role !== "target" || o.trade_id !== t.trade_id || o.step === null) continue;
    const levels = o.levels.filter((l) => l !== "runner");
    if (levels.length > 0) out.set(o.step, levels.join(" + "));
  }
  return out;
}

/** "Exit 1 ✓ 15 % at 46,424.0 · Exit 2 · X5-edge 48,144.0 · 20 % resting": each step taken, then
 * what rests, by its number and, when the bot's orders say it, the level it rests at (#347: the
 * card said "X1 resting" for exit 1 at an X5-edge level, as if it were the EMA 9 level). */
export function exitParts(t: OpenTradeData, orders: BotOrdersData | null = null): string[] {
  const levels = exitLevels(t, orders);
  if (t.exit_steps.length === 0) return t.exits.map((n) => `Exit ${n}`);
  const of = (v: number) => (t.filled > 0 ? `${pct(v, t.filled)} %` : `${usd(v)} USD`);
  const out: string[] = [];
  for (const s of t.exit_steps) {
    if (s.taken > 0) out.push(`Exit ${s.step} ✓ ${of(s.taken)} at ${formatPrice(s.taken_price)}`);
    if (s.resting > 0) {
      const level = levels.get(s.step);
      out.push(
        level
          ? `Exit ${s.step} · ${level} ${formatPrice(s.resting_price)} · ${of(s.resting)} resting`
          : `Exit ${s.step} resting ${of(s.resting)} at ${formatPrice(s.resting_price)}`,
      );
    }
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
