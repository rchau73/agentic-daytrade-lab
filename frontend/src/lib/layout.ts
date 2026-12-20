// The Overview's panel layout (#156): where each panel sits on a grid of 24 columns and rows of
// 20 px, one layout per desktop width (handoff "Layout"), moved and resized by the owner and
// remembered on this device (localStorage, a versioned key). The phone keeps its stacked layout.
//
// Placement is free: a panel goes exactly where it is put, gaps allowed, and any panel it lands
// on is pushed down under it (and so on down the page). Nothing floats up by itself, so one
// arrow key press is always one column or one row.

export type PanelId =
  | "chart5m"
  | "chart30s"
  | "chart15m"
  | "chart1h"
  | "range"
  | "aggression"
  | "big"
  | "small"
  | "dom";

export interface PanelDef {
  id: PanelId;
  /** The name the handles and the announcements use: "Move the 5 min chart". */
  name: string;
  /** The smallest size, in columns and rows. */
  minW: number;
  minH: number;
}

export const PANELS: readonly PanelDef[] = [
  { id: "chart5m", name: "5 min chart", minW: 4, minH: 8 },
  { id: "chart30s", name: "30 s chart", minW: 4, minH: 8 },
  { id: "chart15m", name: "15 min chart", minW: 4, minH: 6 },
  { id: "chart1h", name: "1 h chart", minW: 4, minH: 6 },
  { id: "range", name: "Day's range and open trade", minW: 3, minH: 4 },
  { id: "aggression", name: "Aggression", minW: 3, minH: 3 },
  { id: "big", name: "Big players", minW: 3, minH: 6 },
  { id: "small", name: "Times & Trades", minW: 3, minH: 6 },
  // #182: the Shadow lane takes 40 % of the ladder, so the DOM needs 5 columns.
  { id: "dom", name: "DOM", minW: 5, minH: 8 },
];

const BY_ID = new Map(PANELS.map((p) => [p.id, p]));

export function panelDef(id: PanelId): PanelDef {
  return BY_ID.get(id) ?? { id, name: id, minW: 1, minH: 1 };
}

/** The grid: 24 columns, rows of 20 px, 8 px between them (a row step is 28 px). */
export const COLS = 24;
export const ROW_PX = 20;
export const GAP_PX = 8;
/** No panel starts lower than this row or is taller than this: a saved layout past it is bad. */
export const MAX_ROWS = 400;

export interface Item {
  id: PanelId;
  x: number;
  y: number;
  w: number;
  h: number;
}

export type Layout = readonly Item[];

/** The desktop widths of the handoff: 768–1199 px, 1200–1599 px and from 1600 px. */
export type Breakpoint = "md" | "xl" | "3xl";
export const BREAKPOINTS: readonly Breakpoint[] = ["md", "xl", "3xl"];

export type Layouts = Record<Breakpoint, Layout>;

const item = (id: PanelId, x: number, y: number, w: number, h: number): Item => ({ id, x, y, w, h });

/** The handoff's layouts, as before #156: the 5 min and 30 s charts side by side, the 15 min
 * and 1 h under them; from 1600 px the flow column and the full-height DOM on the right, from
 * 1200 px the DOM on the right and the flow under the charts, below that everything stacked. */
const DEFAULTS: Layouts = {
  "3xl": [
    item("chart5m", 0, 0, 7, 19),
    item("chart30s", 7, 0, 7, 19),
    item("chart15m", 0, 19, 7, 11),
    item("chart1h", 7, 19, 7, 11),
    item("range", 14, 0, 5, 10),
    item("aggression", 14, 10, 5, 5),
    item("big", 14, 15, 5, 15),
    item("small", 14, 30, 5, 26),
    item("dom", 19, 0, 5, 56),
  ],
  xl: [
    item("chart5m", 0, 0, 9, 19),
    item("chart30s", 9, 0, 9, 19),
    item("chart15m", 0, 19, 9, 11),
    item("chart1h", 9, 19, 9, 11),
    item("range", 0, 30, 9, 10),
    item("aggression", 0, 40, 9, 5),
    item("big", 0, 45, 9, 15),
    item("small", 9, 30, 9, 26),
    item("dom", 18, 0, 6, 60),
  ],
  md: [
    item("chart5m", 0, 0, 12, 19),
    item("chart30s", 12, 0, 12, 19),
    item("chart15m", 0, 19, 12, 11),
    item("chart1h", 12, 19, 12, 11),
    item("range", 0, 30, 12, 10),
    item("aggression", 0, 40, 12, 5),
    item("big", 0, 45, 12, 15),
    item("small", 12, 30, 12, 26),
    item("dom", 0, 60, 24, 34),
  ],
};

export function defaultLayouts(): Layouts {
  return { "3xl": [...DEFAULTS["3xl"]], xl: [...DEFAULTS.xl], md: [...DEFAULTS.md] };
}

/** The layout for a window width; null on a phone (< 768 px), which keeps its stacked layout. */
export function breakpointOf(width: number): Breakpoint | null {
  if (width >= 1600) return "3xl";
  if (width >= 1200) return "xl";
  if (width >= 768) return "md";
  return null;
}

export function overlaps(a: Item, b: Item): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

/** `moved` where it is; every other panel it, or a panel pushed by it, lands on goes down just
 * under the one in its way. The others keep their place. */
function settle(layout: Layout, moved: Item): Item[] {
  const placed: Item[] = [moved];
  const rest = layout
    .filter((i) => i.id !== moved.id)
    .sort((a, b) => a.y - b.y || a.x - b.x);
  for (const other of rest) {
    let next = other;
    for (let hit = placed.find((p) => overlaps(p, next)); hit; hit = placed.find((p) => overlaps(p, next))) {
      next = { ...next, y: hit.y + hit.h };
    }
    placed.push(next);
  }
  // The panels' order stays the layout's (the page's DOM order does not depend on it).
  return layout.map((i) => placed.find((p) => p.id === i.id) ?? i);
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** The panel `id` moved to column `x`, row `y` (kept on the grid). */
export function moveItem(layout: Layout, id: PanelId, x: number, y: number): Item[] {
  const current = layout.find((i) => i.id === id);
  if (!current) return [...layout];
  const moved = {
    ...current,
    x: clamp(Math.round(x), 0, COLS - current.w),
    y: clamp(Math.round(y), 0, MAX_ROWS - current.h),
  };
  return settle(layout, moved);
}

/** The panel `id` resized to `w` columns and `h` rows (at least its minimum, inside the grid). */
export function resizeItem(layout: Layout, id: PanelId, w: number, h: number): Item[] {
  const current = layout.find((i) => i.id === id);
  if (!current) return [...layout];
  const def = panelDef(id);
  const resized = {
    ...current,
    w: clamp(Math.round(w), def.minW, COLS - current.x),
    h: clamp(Math.round(h), def.minH, MAX_ROWS - current.y),
  };
  return settle(layout, resized);
}

/** The rows the layout takes, top to the lowest panel's bottom. */
export function rowsOf(layout: Layout): number {
  return Math.max(0, ...layout.map((i) => i.y + i.h));
}

/** "column 1, row 1, 7 columns by 19 rows": what a screen reader hears after a move or resize. */
export function describe(i: Item): string {
  return `column ${i.x + 1}, row ${i.y + 1}, ${i.w} columns by ${i.h} rows`;
}

// --- Saving ---------------------------------------------------------------------------------

/** The key carries the format's version: a new format gets a new key, and an old saved layout
 * is simply not read (the default applies). */
export const STORAGE_KEY = "adl.monitor.layout.v1";
const VERSION = 1;

const isInt = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v);

/** A saved layout for one width, if it is whole and sound: every panel once, on the grid, at
 * least its minimum size and none on another. Anything else is null, and the default applies. */
export function parseLayout(value: unknown): Item[] | null {
  if (!Array.isArray(value) || value.length !== PANELS.length) return null;
  const out: Item[] = [];
  for (const raw of value as unknown[]) {
    if (typeof raw !== "object" || raw === null) return null;
    const { id, x, y, w, h } = raw as Record<string, unknown>;
    const def = typeof id === "string" ? BY_ID.get(id as PanelId) : undefined;
    if (!def || out.some((i) => i.id === def.id)) return null;
    if (!isInt(x) || !isInt(y) || !isInt(w) || !isInt(h)) return null;
    if (x < 0 || y < 0 || w < def.minW || h < def.minH || x + w > COLS || y + h > MAX_ROWS) return null;
    const next = { id: def.id, x, y, w, h };
    if (out.some((i) => overlaps(i, next))) return null;
    out.push(next);
  }
  return out;
}

/** The saved layouts over the defaults: a width whose saved layout is bad, missing or of an
 * older format gets its default; unreadable storage gives every default. */
export function loadLayouts(storage: Pick<Storage, "getItem"> | undefined): Layouts {
  const out = defaultLayouts();
  let saved: unknown;
  try {
    saved = JSON.parse(storage?.getItem(STORAGE_KEY) ?? "null");
  } catch {
    return out;
  }
  if (typeof saved !== "object" || saved === null) return out;
  const { version, layouts } = saved as { version?: unknown; layouts?: unknown };
  if (version !== VERSION || typeof layouts !== "object" || layouts === null) return out;
  for (const bp of BREAKPOINTS) {
    const parsed = parseLayout((layouts as Record<string, unknown>)[bp]);
    if (parsed) out[bp] = parsed;
  }
  return out;
}

export function saveLayouts(storage: Pick<Storage, "setItem"> | undefined, layouts: Layouts): void {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify({ version: VERSION, layouts }));
  } catch {
    // Private mode or a full storage: the layout lasts until the page closes.
  }
}

/** "Reset layout": the saved layout is removed, every width back to its default. */
export function clearLayouts(storage: Pick<Storage, "removeItem"> | undefined): Layouts {
  try {
    storage?.removeItem(STORAGE_KEY);
  } catch {
    // Nothing to remove.
  }
  return defaultLayouts();
}
