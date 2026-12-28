// The DOM's columns (#390): what they are, their default widths, and the owner's own widths
// (owner 2026-12-28: every column resizes by dragging its edge in the header, or with the arrow
// keys on the edge's handle). An edge moves between a column and the next one: the next one
// absorbs the change, so the ladder never outgrows its panel, and neither goes under its minimum,
// so a number never clips. The widths are saved on this device (localStorage) per DOM (the
// Cockpit's panel, the phone's) and per set of columns (with or without the Shadow lane), as
// shares of the ladder's width; double-clicking an edge puts its column back, "Reset widths" all
// of them. Pure, but for the storage, which is passed in.

export type ColumnId = "vp" | "bid" | "price" | "ask" | "mark" | "r1" | "r2" | "lane";

/** Each column's name, for its edge's label: "Resize VP · Δ day". */
export const COLUMN_NAME: Record<ColumnId, string> = {
  vp: "VP · Δ day",
  bid: "Bid",
  price: "Price",
  ask: "Ask",
  mark: "Level memory",
  r1: "+/− 5m below",
  r2: "+/− 5m above",
  lane: "Shadow",
};

/** The narrowest a column goes (px): its widest usual text at 12 px with the cells' padding (a
 * bold "145.0" is 37 px, "98,620" 40 px (42 semibold), "+123.4" 40 px, with the padding), the memory mark's glyph, the lane's
 * glyph, the profile's bars. */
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

/** Under the minimums these columns give way first, down to this (px): the profile's bars and
 * the Shadow lane read by their shape and glyph; the numbers need their width. */
const SOFT: Partial<Record<ColumnId, number>> = { vp: 8, lane: 8 };

/** How far an arrow key moves an edge (px). */
export const KEY_STEP_PX = 4;

export type Variant = "none" | "lane" | "compact";

/** The columns of a variant, left to right: VP · Δ day | Bid | Price | Ask | the memory mark |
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
export function defaultPx(variant: Variant, tablePx: number): number[] {
  const columns = columnsOf(variant);
  const mins = columns.map((id) => MIN_PX[id]);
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
