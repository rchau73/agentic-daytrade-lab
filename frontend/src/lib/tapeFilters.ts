// The tapes' size filters (#102): each tape has its own threshold in BTC, set by the owner in its
// header, remembered on this device (localStorage) like the Show switches, never sent to the
// server. Also the rows' green and red tint, by size.
import { tokens } from "./tokens";

export type TapeId = "big" | "small";

/** The presets of the header's picker, in BTC; any other value in [MIN, MAX] is "custom".
 * #113: from 0.05, since Deribit's median print is about 0.08 BTC. */
export const PRESETS: readonly number[] = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20];
export const MIN_BTC = 0.01;
export const MAX_BTC = 1000;

export type TapeFilters = Record<TapeId, number>;

/** #113: big players >= 1 BTC (aggregated), Times & Trades >= 0.1 BTC. The old 5 and 1 BTC
 * dropped 99.9 % of the prints on the live feed. */
export const DEFAULT_FILTERS: TapeFilters = { big: 1, small: 0.1 };

/** Unchanged by #113: a value the owner saved is kept; only an unsaved tape gets the new default. */
export const STORAGE_KEY = "adl.monitor.tapes.v1";

/** A threshold the page accepts: a number in [0.01, 1000], to the hundredth; else null. */
export function validThreshold(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const rounded = Math.round(value * 100) / 100;
  return rounded >= MIN_BTC && rounded <= MAX_BTC ? rounded : null;
}

/** What the owner typed as a custom threshold ("2.5", "0,25"), or null when it is not one. */
export function parseThreshold(text: string): number | null {
  const clean = text.trim().replace(",", ".");
  if (!/^\d*\.?\d+$/.test(clean)) return null;
  return validThreshold(Number(clean));
}

/** The saved thresholds, over the defaults; anything unreadable gives the defaults. */
export function loadFilters(storage: Pick<Storage, "getItem"> | undefined): TapeFilters {
  const out = { ...DEFAULT_FILTERS };
  let saved: unknown;
  try {
    saved = JSON.parse(storage?.getItem(STORAGE_KEY) ?? "null");
  } catch {
    return out;
  }
  if (typeof saved !== "object" || saved === null) return out;
  for (const id of Object.keys(DEFAULT_FILTERS) as TapeId[]) {
    const value = validThreshold((saved as Record<string, unknown>)[id]);
    if (value !== null) out[id] = value;
  }
  return out;
}

export function saveFilters(storage: Pick<Storage, "setItem"> | undefined, f: TapeFilters): void {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(f));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}

/** The aggression meter sums the prints of the lower of the two thresholds. */
export function aggressionMin(f: TapeFilters): number {
  return Math.min(f.big, f.small);
}

const thresholdFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

/** "0.1", "2", "1,000": a threshold as the titles show it. */
export function formatThreshold(btc: number): string {
  return thresholdFormat.format(btc);
}

/** The row tint's opacity: 12 % at the threshold, rising with size to 40 % at 20 x it. */
export const ALPHA_MIN = 0.12;
export const ALPHA_MAX = 0.4;
export const ALPHA_FULL_AT = 20;

export function rowAlpha(btc: number, threshold: number): number {
  if (threshold <= 0) return ALPHA_MAX;
  const t = (btc - threshold) / ((ALPHA_FULL_AT - 1) * threshold);
  const clamped = Math.min(1, Math.max(0, t));
  return ALPHA_MIN + (ALPHA_MAX - ALPHA_MIN) * clamped;
}

/** A buy row's background green, a sell row's red, at `rowAlpha`. */
export function rowBackground(side: "buy" | "sell", btc: number, threshold: number): string {
  const hex = side === "buy" ? tokens.up : tokens.down;
  const n = Number.parseInt(hex.slice(1), 16);
  const alpha = Math.round(rowAlpha(btc, threshold) * 1000) / 1000;
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

// --- contrast (WCAG 2), to keep the rows' text >= 4.5:1 on the strongest tint ---------------

function channels(hex: string): [number, number, number] {
  const n = Number.parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** `top` at `alpha` over the opaque `base`, as `#rrggbb`. */
export function over(top: string, alpha: number, base: string): string {
  const a = channels(top);
  const b = channels(base);
  const mixed = a.map((v, i) => Math.round(v * alpha + (b[i] ?? 0) * (1 - alpha)));
  return `#${mixed.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}

function luminance(hex: string): number {
  const [r, g, b] = channels(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}
