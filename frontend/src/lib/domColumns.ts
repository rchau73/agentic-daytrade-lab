// The DOM's columns (#390): what they are, their default widths, and the owner's own widths
// (owner 2026-12-28: every column resizes by dragging its edge in the header, or with the arrow
// keys on the edge's handle). An edge moves between a column and the next one: the next one
// absorbs the change, so the ladder never outgrows its panel, and neither goes under its minimum,
// so a number never clips. The widths are saved on this device (localStorage) per DOM (the
// Cockpit's panel, the phone's) and per set of columns (with or without the Shadow lane), as
// shares of the ladder's width; double-clicking an edge puts its column back, "Reset widths" all
// of them. Pure, but for the storage, which is passed in.

export type ColumnId = "vp" | "bid" | "price" | "ask" | "mark" | "r1" | "r2" | "lane";

/** Each column's name, for its edge's label: "Resize VP · Δ" (#396: Swing or Day, its header says). */
export const COLUMN_NAME: Record<ColumnId, string> = {
  vp: "VP · Δ",
  bid: "Bid",
  price: "Price",
  ask: "Ask",
  mark: "Level memory",
  r1: "+/− 5m below",
  r2: "+/− 5m above",
  lane: "Shadow",
};

/** The narrowest a column goes (px) when the text cannot be measured (tests without a canvas):
 * the widest usual text at 12 px in macOS's system font with the cells' padding. On the page the
 * minimums are measured from the text in the font the browser really uses (`measuredMins`):
 * system fonts differ by OS (the app ships none: Inter, else the system's), and Linux's
 * DejaVu Sans is about 10 % wider than macOS's. */
export const MIN_PX: Record<ColumnId, number> = {
  vp: 16,
  bid: 40,
  price: 48,
  ask: 40,
  mark: 12,
  r1: 44,
  r2: 44,
  lane: 16,
};

/** The widest text each number column usually shows, how heavy, and its cell's padding (px):
 * bold sizes of 100 BTC or more, a semibold price with an average tag, a six-character net;
 * the padding is the cell's own (the width is rounded up to the pixel). */
const SAMPLES: Partial<Record<ColumnId, { text: string; weight: number; pad: number }>> = {
  bid: { text: "888.8", weight: 700, pad: 0 },
  ask: { text: "888.8", weight: 700, pad: 2 },
  price: { text: "88,888", weight: 600, pad: 4 },
  r1: { text: "+888.8", weight: 400, pad: 2 },
  r2: { text: "+888.8", weight: 400, pad: 2 },
};

/** Measures `text` at `weight` in the ladder's font at 12 px (px wide). */
export type MeasureText = (text: string, weight: number) => number;

/** The minimums measured from the text at 12 px, rounded up; the others as `MIN_PX`. */
export function measuredMins(measure: MeasureText): Record<ColumnId, number> {
  const out = { ...MIN_PX };
  for (const [id, sample] of Object.entries(SAMPLES) as [ColumnId, { text: string; weight: number; pad: number }][]) {
    out[id] = Math.ceil(measure(sample.text, sample.weight) + sample.pad);
  }
  return out;
}

/** The ladder's font size (px): 12, or as much smaller (to 10, in half pixels) as it takes for
 * the number columns' minimums to fit the ladder with the profile and the lane at their
 * narrowest. Text widths scale with the size; the mark, the profile and the lane do not. */
export const FONT_PX = 12;
export const MIN_FONT_PX = 10;
export function fitFont(variant: Variant, tablePx: number, mins: Record<ColumnId, number>): number {
  const columns = columnsOf(variant);
  const scaled = columns.filter((id) => SAMPLES[id] !== undefined);
  const text = scaled.reduce((a, id) => a + mins[id], 0);
  const fixed = columns.filter((id) => SAMPLES[id] === undefined).reduce((a, id) => a + (SOFT[id] ?? mins[id]), 0);
  if (tablePx <= 0 || text + fixed <= tablePx) return FONT_PX;
  const size = Math.floor(((FONT_PX * (tablePx - fixed)) / text) * 2) / 2;
  return Math.max(MIN_FONT_PX, Math.min(FONT_PX, size));
}

/** The minimums at a font size: the text columns' scale with it. */
export function minsAt(mins: Record<ColumnId, number>, fontPx: number): Record<ColumnId, number> {
  const out = { ...mins };
  for (const id of Object.keys(SAMPLES) as ColumnId[]) out[id] = Math.ceil((mins[id] * fontPx) / FONT_PX);
  return out;
}

/** Under the minimums these columns give way first, down to this (px): the profile's bars and
 * the Shadow lane read by their shape and glyph; the numbers need their width. */
const SOFT: Partial<Record<ColumnId, number>> = { vp: 8, lane: 8 };

/** How far an arrow key moves an edge (px). */
export const KEY_STEP_PX = 4;

export type Variant = "none" | "lane" | "compact";

/** The columns of a variant, left to right: VP · Δ | Bid | Price | Ask | the memory mark |
 * Right 1 | Right 2, then the Shadow lane when it is on. */
export function columnsOf(variant: Variant): ColumnId[] {
  const base: ColumnId[] = ["vp", "bid", "price", "ask", "mark", "r1", "r2"];
  return variant === "none" ? base : [...base, "lane"];
}

/** How the width past the minimums is shared by default: most to the profile's bars and the
 * Shadow lane's words, the numbers' columns a little each; the memory mark none. */
const EXTRA: Record<Variant, Partial<Record<ColumnId, number>>> = {
  none: { vp: 4, bid: 1, price: 1, ask: 1, r1: 1, r2: 1 },
  lane: { vp: 3, bid: 1, price: 1, ask: 1, r1: 1, r2: 1, lane: 6 },
  compact: { vp: 3, bid: 1, price: 1, ask: 1, r1: 1, r2: 1, lane: 1 },
};

/** The default widths in px for a ladder `tablePx` wide: every column's minimum, and the rest
 * shared by `EXTRA`. A ladder narrower than the minimums (the Cockpit's default DOM with the
 * Shadow lane at 1600 px: about 236 px for 260) first narrows the profile and the lane, then
 * shares what is left in proportion to the minimums: the numbers can lose a pixel or two
 * (their value in the cell's title). */
export function defaultPx(variant: Variant, tablePx: number, minPx: Record<ColumnId, number> = MIN_PX): number[] {
  const columns = columnsOf(variant);
  const mins = columns.map((id) => minPx[id]);
  const sumMin = mins.reduce((a, b) => a + b, 0);
  if (tablePx < sumMin) {
    const soft = columns.map((id, i) => SOFT[id] ?? mins[i] ?? 0);
    const give = sumMin - soft.reduce((a, b) => a + b, 0);
    const short = sumMin - tablePx;
    if (short <= give) {
      // the soft columns give the shortfall, in proportion to what each can give
      return mins.map((m, i) => m - (give > 0 ? (short * (m - (soft[i] ?? m))) / give : 0));
    }
    const sumSoft = sumMin - give;
    return soft.map((m) => (m * tablePx) / sumSoft);
  }
  const weights = columns.map((id) => EXTRA[variant][id] ?? 0);
  const sumWeights = weights.reduce((a, b) => a + b, 0);
  return mins.map((m, i) => m + ((tablePx - sumMin) * (weights[i] ?? 0)) / sumWeights);
}

/** The CSS widths before the ladder is measured (one frame): the defaults of a 200 px ladder. */
export function defaultCss(variant: Variant): string[] {
  return toShares(defaultPx(variant, 200)).map((s) => `${(s * 100).toFixed(3)}%`);
}

/** Px widths as shares of their sum: how they are saved and drawn (so they follow the panel). */
export function toShares(px: readonly number[]): number[] {
  const sum = px.reduce((a, b) => a + b, 0);
  return sum > 0 ? px.map((w) => w / sum) : px.map(() => 1 / px.length);
}

/** Move the right edge of column `index` by `dx` px: the column takes it from (or gives it to)
 * the next one, each kept at its minimum or more. The last column has no edge of its own. */
export function moveEdge(px: readonly number[], index: number, dx: number, mins: readonly number[]): number[] {
  const out = [...px];
  const a = out[index];
  const b = out[index + 1];
  if (a === undefined || b === undefined) return out;
  const minA = mins[index] ?? 0;
  const minB = mins[index + 1] ?? 0;
  // as far as both minimums allow; nothing when they already do not fit
  const step = Math.max(Math.min(dx, b - minB), minA - a);
  if ((dx > 0 && step < 0) || (dx < 0 && step > 0)) return out;
  out[index] = a + step;
  out[index + 1] = b - step;
  return out;
}

/** Column `index` back to its default width, the next column (the previous for the last one)
 * absorbing the change within the minimums. */
export function resetColumn(px: readonly number[], index: number, defaults: readonly number[], mins: readonly number[]): number[] {
  const want = defaults[index];
  const now = px[index];
  if (want === undefined || now === undefined) return [...px];
  if (index < px.length - 1) return moveEdge(px, index, want - now, mins);
  return moveEdge(px, index - 1, now - want, mins);
}

/** Saved on this device, never sent to the server. */
export const WIDTHS_KEY = "adl.monitor.domWidths.v1";

/** The saved widths' key of one DOM and one set of columns: "panel:vp,bid,…". */
export function widthsKey(instance: string, columns: readonly ColumnId[]): string {
  return `${instance}:${columns.join(",")}`;
}

function readAll(storage: Pick<Storage, "getItem"> | undefined): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(storage?.getItem(WIDTHS_KEY) ?? "null");
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
  } catch {
    // Not JSON (an old or hand-edited value): the defaults
    return {};
  }
}

/** Saved shares the page accepts: one positive share a column, summing to 1. */
export function validShares(value: unknown, count: number): number[] | null {
  if (!Array.isArray(value) || value.length !== count) return null;
  if (!value.every((v): v is number => typeof v === "number" && Number.isFinite(v) && v > 0)) return null;
  const sum = value.reduce((a: number, b: number) => a + b, 0);
  return Math.abs(sum - 1) < 0.01 ? value : null;
}

/** The saved shares of one DOM's columns, or null (the defaults). */
export function loadWidths(storage: Pick<Storage, "getItem"> | undefined, key: string, count: number): number[] | null {
  return validShares(readAll(storage)[key], count);
}

/** Save (or, with null, forget) one DOM's shares; the other DOMs' stay. */
export function saveWidths(storage: (Pick<Storage, "getItem" | "setItem">) | undefined, key: string, shares: number[] | null): void {
  const others = Object.fromEntries(Object.entries(readAll(storage)).filter(([k]) => k !== key));
  const all = shares === null ? others : { ...others, [key]: shares.map((s) => Math.round(s * 10_000) / 10_000) };
  try {
    storage?.setItem(WIDTHS_KEY, JSON.stringify(all));
  } catch {
    // Private mode or a full storage: the widths last until the page closes.
  }
}
