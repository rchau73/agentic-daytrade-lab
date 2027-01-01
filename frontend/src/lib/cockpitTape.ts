// The Cockpit's two Times & Trades (#349, design option A, owner 2026-12-28): the owner reads the
// tape by colour, not by numbers.
// - "T&T · big players": the aggressive orders of 0.5, 1, 2, 5, 10 or 20 BTC or more; the size's colour
//   by the owner's tiers (10 / 20 / 50 / 100 BTC), bold.
// - "T&T · flow": the noise out. Orders in the owner's band (default 0.1 to under 1 BTC; owner
//   2026-12-28: 1 BTC fits a quiet day, but in US hours it can be too small, so both bounds are
//   chosen in the header and remembered on this device), the fills of one aggressive order (one
//   millisecond, one side: `prints.ts`) always one row. Under it a 60-cell pulse, one cell a
//   second, green or red by the second's net aggression of the band's orders only.
// Both have strong backgrounds, white text, and ▲ ▼ instead of the words Buy and Sell; the
// words stay in each row's accessible name. Pure: the server's clock comes in as `now`.
import type { Print } from "./prints";
import { formatBtc, formatPrice, formatSigned } from "./tape";
import { formatThreshold } from "./tapeFilters";
import { clockMs, ZONE_LABEL } from "./time";

/** The big players' minimum sizes (BTC): the header's select (owner, 2026-12-28: 1 to 20; 0.5
 * added 2027-01-01: on a very quiet day there are no 1 BTC institutional orders). */
export const BIG_CHOICES: readonly number[] = [0.5, 1, 2, 5, 10, 20];
export const DEFAULT_BIG = 1;

/** The saved big-player filter when it is one of the choices, else the default (1 BTC): a custom
 * value saved before #349 (0.2, 3) is not a choice. */
export function bigChoice(saved: number): number {
  return BIG_CHOICES.includes(saved) ? saved : DEFAULT_BIG;
}

/** The rows' backgrounds and text (owner, 2026-12-28): >= 8:1 for white on either. */
export const TAPE_BG = { buy: "#0b5a4d", sell: "#8c2626" } as const;
export const TAPE_TEXT = "#ffffff";

export interface SizeTier {
  min: number;
  color: string;
  name: string;
}

/** The owner's size tiers, largest first. The 50 BTC blue is the design's #8cc4ff lightened a
 * little (#92c8ff): #8cc4ff is 4.43:1 on the buy background, under the 4.5:1 the design asks
 * for; #92c8ff is 4.62:1 (buy) and 4.93:1 (sell). The others keep the design's values. */
export const SIZE_TIERS: readonly SizeTier[] = [
  { min: 100, color: "#ffe14d", name: "yellow" },
  { min: 50, color: "#92c8ff", name: "blue" },
  { min: 20, color: "#d3b8ff", name: "purple" },
  { min: 10, color: "#ffb366", name: "orange" },
];

/** The tier of an order's size, or null under 10 BTC (white, not bold). */
export function sizeTier(btc: number): SizeTier | null {
  return SIZE_TIERS.find((t) => btc >= t.min) ?? null;
}

/** The flow tape's band (BTC): orders of `min` or more and under `max`. */
export interface FlowBand {
  min: number;
  max: number;
}

/** The band's choices (owner, 2026-12-28): the lower bound, the upper bound. */
export const FLOW_MIN_CHOICES: readonly number[] = [0.05, 0.1, 0.2, 0.5];
export const FLOW_MAX_CHOICES: readonly number[] = [0.5, 1, 2, 5, 10];
/** The default band: from 0.1, under 1 BTC (1 BTC and more is the big players'). */
export const FLOW_MIN = 0.1;
export const FLOW_MAX = 1;
export const DEFAULT_BAND: FlowBand = { min: FLOW_MIN, max: FLOW_MAX };

/** Remembered on this device (localStorage), never sent to the server. */
export const FLOW_BAND_KEY = "adl.monitor.flowBand.v1";

/** A band the page accepts: both bounds among the choices and the lower under the upper; else
 * null. */
export function validBand(value: unknown): FlowBand | null {
  if (typeof value !== "object" || value === null) return null;
  const { min, max } = value as Record<string, unknown>;
  if (typeof min !== "number" || typeof max !== "number") return null;
  if (!FLOW_MIN_CHOICES.includes(min) || !FLOW_MAX_CHOICES.includes(max) || min >= max) return null;
  return { min, max };
}

/** The saved band, or the default (0.1 to 1 BTC) when none is saved or it is not a valid one. */
export function loadFlowBand(storage: Pick<Storage, "getItem"> | undefined): FlowBand {
  try {
    return validBand(JSON.parse(storage?.getItem(FLOW_BAND_KEY) ?? "null")) ?? { ...DEFAULT_BAND };
  } catch {
    return { ...DEFAULT_BAND };
  }
}

export function saveFlowBand(storage: Pick<Storage, "setItem"> | undefined, band: FlowBand): void {
  try {
    storage?.setItem(FLOW_BAND_KEY, JSON.stringify(band));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}

/** The band with one bound changed, or null when the lower would not stay under the upper. */
export function withBound(band: FlowBand, bound: keyof FlowBand, btc: number): FlowBand | null {
  return validBand({ ...band, [bound]: btc });
}

/** Whether an order of `btc` is in the band: lower <= size < upper. */
export function inBand(btc: number, band: FlowBand): boolean {
  return btc >= band.min && btc < band.max;
}

/** "0.1–1 BTC": the band as the title shows it. */
export function bandLabel(band: FlowBand): string {
  return `${formatThreshold(band.min)}–${formatThreshold(band.max)} BTC`;
}

/** "orders from 0.1 to under 1 BTC": the band in words, for the legend and screen readers. */
export function bandWords(band: FlowBand): string {
  return `orders from ${formatThreshold(band.min)} to under ${formatThreshold(band.max)} BTC`;
}

/** The flow tape's rows, newest first, at most `limit`: whole orders in the band. Block trades
 * are off the book and not flow: they stay on the big players' tape. */
export function flowRows(prints: readonly Print[], limit: number, band: FlowBand = DEFAULT_BAND): Print[] {
  const out: Print[] = [];
  for (const p of prints) {
    if (p.block || !inBand(p.btc, band)) continue;
    out.push(p);
    if (out.length >= limit) break;
  }
  return out;
}

/** mm:ss.s, the minute and second being the same in BRT and UTC: "31:07.4". */
export function shortTime(iso: string): string {
  return clockMs(iso).slice(3, 10);
}

/** What a screen reader hears of a row: "Sell 54.00 BTC at 48,712.5, 23:31:07.250 BRT". */
export function rowLabel(p: Print): string {
  const side = p.side === "buy" ? "Buy" : "Sell";
  const price = p.first === p.last ? formatPrice(p.last, 1) : `${formatPrice(p.first, 1)} to ${formatPrice(p.last, 1)}`;
  const fills = p.fills.length > 1 ? `, ${p.fills.length} fills` : "";
  const block = p.block ? ", block trade" : "";
  return `${side} ${formatBtc(p.btc)} BTC at ${price}, ${clockMs(p.time)} ${ZONE_LABEL}${fills}${block}`;
}

// --- the pulse ------------------------------------------------------------------------------

export const PULSE_SECONDS = 60;

export interface PulseCell {
  /** The second's start (ms). */
  at: number;
  buy: number;
  sell: number;
  net: number;
}

export interface Pulse {
  /** Oldest first: the newest second is on the right. */
  cells: PulseCell[];
  /** Buy minus sell over the 60 s (BTC). */
  net: number;
}

/** The net aggression of each of the last 60 seconds to `now` (ms, the server's clock): the
 * orders in the band only (lower <= size < upper: the noise and the big players out, owner
 * 2026-12-28), block trades not counted. `prints` newest first, as the store keeps them. */
export function pulse(
  prints: readonly Print[],
  now: number,
  band: FlowBand = DEFAULT_BAND,
  seconds = PULSE_SECONDS,
): Pulse {
  const last = Math.floor(now / 1000);
  const first = last - seconds + 1;
  const cells: PulseCell[] = Array.from({ length: seconds }, (_, i) => ({ at: (first + i) * 1000, buy: 0, sell: 0, net: 0 }));
  let net = 0;
  for (const p of prints) {
    const s = Math.floor(p.at / 1000);
    if (s < first) break;
    if (s > last || p.block || !inBand(p.btc, band)) continue;
    const cell = cells[s - first];
    if (cell === undefined) continue;
    if (p.side === "buy") cell.buy += p.btc;
    else cell.sell += p.btc;
    cell.net = cell.buy - cell.sell;
    net += p.side === "buy" ? p.btc : -p.btc;
  }
  return { cells, net };
}

/** The strength steps of a second's net (BTC): stronger, more opaque. */
export const PULSE_STEPS: readonly number[] = [0.5, 2, 5];
const PULSE_ALPHA = [0.35, 0.6, 0.8, 1];

/** A cell's strength, 0 (no net) to 4. */
export function pulseLevel(net: number): number {
  const abs = Math.abs(net);
  if (abs < 1e-9) return 0;
  return 1 + PULSE_STEPS.filter((s) => abs >= s).length;
}

/** A cell's colour: the rows' green or red, more opaque for a stronger second; null when the
 * second had no net (the strip's own grey shows). */
export function pulseColor(net: number): string | null {
  const level = pulseLevel(net);
  if (level === 0) return null;
  const hex = net > 0 ? TAPE_BG.buy : TAPE_BG.sell;
  const n = Number.parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${PULSE_ALPHA[level - 1]})`;
}

/** The strip's accessible name: "Last 60 s of orders from 0.1 to under 1 BTC, one cell a second:
 * 20 s net sellers, 5 s net buyers; net −12.40 BTC". */
export function pulseLabel(p: Pulse, band: FlowBand = DEFAULT_BAND): string {
  const sellers = p.cells.filter((c) => c.net < -1e-9).length;
  const buyers = p.cells.filter((c) => c.net > 1e-9).length;
  return `Last ${p.cells.length} s of ${bandWords(band)}, one cell a second: ${sellers} s net sellers, ${buyers} s net buyers; net ${formatSigned(p.net)} BTC`;
}
