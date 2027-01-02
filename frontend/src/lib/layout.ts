// The Overview's panel layout (#156): where each panel sits on a grid of 24 columns and rows of
// 20 px, one layout per desktop width (handoff "Layout"), moved and resized by the owner and
// remembered on this device (localStorage, a versioned key). The phone keeps its stacked layout.
// #218: a saved layout is migrated, never thrown away, when a deploy adds, drops or grows a panel.
// #347 (the owner, 2026-12-28): the Cockpit is the default; its panel set replaced the old one,
// so a layout saved before it (version 1) is not migrated but gives the Cockpit default.
//
// Placement is free: a panel goes exactly where it is put, gaps allowed, and any panel it lands
// on is pushed down under it (and so on down the page). Nothing floats up by itself, so one
// arrow key press is always one column or one row.

export type PanelId = "chart5m" | "chart30s" | "flow" | "dom" | "big" | "small" | "macro";

export interface PanelDef {
  id: PanelId;
  /** The name the handles and the announcements use: "Move the 5 min chart". */
  name: string;
  /** The smallest size, in columns and rows. */
  minW: number;
  minH: number;
}

/** #347: the Cockpit's panels. The 5 min chart shows the 15 min and 1 h as its tabs; the day's
 * range and the aggression meter are in the Flow card; the manual position is on Performance. */
export const PANELS: readonly PanelDef[] = [
  { id: "chart5m", name: "5 min chart", minW: 4, minH: 8 },
  { id: "chart30s", name: "30 s chart", minW: 4, minH: 8 },
  { id: "flow", name: "Flow card", minW: 3, minH: 4 },
  // #347: the DOM's default is the Cockpit's narrow column; #390 (owner, 2026-12-28): 4 columns
  // from 1600 px, 5 at 1280-1599 px, for its 8 columns. The ladder is fixed to its panel's width
  // (its cells truncate, the full words in their title); resized under 3 columns, the Shadow lane
  // shows glyphs only, as on a phone.
  { id: "dom", name: "DOM", minW: 2, minH: 8 },
  { id: "big", name: "Big players", minW: 2, minH: 6 },
  { id: "small", name: "Times & Trades", minW: 2, minH: 6 },
  // #350: the macro panes (DVOL, VIX, DXY, yields, ETF volume) under the 5 min chart, on its axis
  { id: "macro", name: "Macro panes", minW: 4, minH: 10 },
];

/** Under this many columns the DOM's Shadow lane shows glyphs only (#182 sized its words for 5;
 * the Cockpit's default, 3, truncates them). */
export const LANE_WORDS_COLS = 3;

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

/** The desktop widths: 768–1279 px (the Cockpit's columns wrap), 1280–1599 px and from 1600 px. */
export type Breakpoint = "md" | "xl" | "3xl";
export const BREAKPOINTS: readonly Breakpoint[] = ["md", "xl", "3xl"];

export type Layouts = Record<Breakpoint, Layout>;

const item = (id: PanelId, x: number, y: number, w: number, h: number): Item => ({ id, x, y, w, h });

/** The Cockpit (#347, option A, approved 2026-12-28): col 1 the 5 min chart (15 min and 1 h as
 * its tabs) and under it the macro panes (#350, as wide as it, so their time axes line up), col 2 the 30 s chart over the
 * Flow card, col 3 the DOM, col 4 the two Times & Trades panels. On 24 columns the design's
 * ~212 px tapes are the nearest whole columns; #390 (owner, 2026-12-28): the DOM grew for its
 * VP · Δ day and +/− 5m columns, the 30 s chart beside it giving the width, the tapes keeping
 * theirs. From 1600 px DOM 4 + tapes 4 (about 256 + 256 px at 1600; 2027-01-01, the owner: the tapes
 * grew a column, from the 5 min chart, so the time with its hour, hh:mm:ss.s, fits whole), 1280–1599 px
 * 5 + 4 (about 272 + 216 px at 1366, 290 + 228 at 1440). Under 1280 px the columns wrap: the
 * charts side by side, the DOM and the tapes below. */
const DEFAULTS: Layouts = {
  "3xl": [
    item("chart5m", 0, 0, 9, 27),
    item("chart30s", 9, 0, 7, 17),
    item("flow", 9, 17, 7, 10),
    item("dom", 16, 0, 4, 27),
    item("big", 20, 0, 4, 12),
    item("small", 20, 12, 4, 15),
    item("macro", 0, 27, 9, 22),
  ],
  xl: [
    item("chart5m", 0, 0, 10, 27),
    item("chart30s", 10, 0, 5, 17),
    item("flow", 10, 17, 5, 10),
    item("dom", 15, 0, 5, 27),
    item("big", 20, 0, 4, 12),
    item("small", 20, 12, 4, 15),
    item("macro", 0, 27, 10, 22),
  ],
  md: [
    item("chart5m", 0, 0, 12, 24),
    item("chart30s", 12, 0, 12, 15),
    item("flow", 12, 15, 12, 9),
    item("dom", 0, 24, 12, 26),
    item("big", 12, 24, 12, 12),
    item("small", 12, 36, 12, 14),
    // under 1280 px the columns wrap: the macro panes go under everything, full width
    item("macro", 0, 50, 24, 20),
  ],
};

export function defaultLayouts(): Layouts {
  return { "3xl": [...DEFAULTS["3xl"]], xl: [...DEFAULTS.xl], md: [...DEFAULTS.md] };
}

/** The layout for a window width; null on a phone (< 768 px), which keeps its stacked layout. */
export function breakpointOf(width: number): Breakpoint | null {
  if (width >= 1600) return "3xl";
  if (width >= 1280) return "xl";
  if (width >= 768) return "md";
  return null;
}

export function overlaps(a: Item, b: Item): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

/** `rest`, top to bottom, each placed where it is or, if it lands on a placed panel, just under
 * the one in its way. */
function pushDown(placed: Item[], rest: readonly Item[]): Item[] {
  const out = [...placed];
  for (const other of [...rest].sort((a, b) => a.y - b.y || a.x - b.x)) {
    let next = other;
    for (let hit = out.find((p) => overlaps(p, next)); hit; hit = out.find((p) => overlaps(p, next))) {
      next = { ...next, y: hit.y + hit.h };
    }
    out.push(next);
  }
  return out;
}

/** `moved` where it is; every other panel it, or a panel pushed by it, lands on goes down just
 * under the one in its way. The others keep their place. */
function settle(layout: Layout, moved: Item): Item[] {
  const placed = pushDown(
    [moved],
    layout.filter((i) => i.id !== moved.id),
  );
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

/** The key carries the format's version. #218: a saved layout of this version or a newer one is
 * migrated (`parseLayout`), never thrown away; only an unreadable one gives the default.
 * #347: version 2, the Cockpit's panels. A version 1 save (the panels before the Cockpit: four
 * charts, the range, the aggression and the manual panels) gives the Cockpit default. */
export const STORAGE_KEY = "adl.monitor.layout.v1";
export const VERSION = 2;

const isInt = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v);

const ORDER = new Map(PANELS.map((p, i) => [p.id, i]));

/** A saved layout for one width, migrated to today's panels (#218) over `fallback`, that
 * width's default:
 *   - every saved panel that still exists keeps its place and size;
 *   - an unknown panel, a second copy of one, or one not on whole cells is dropped;
 *   - a panel under its (new) minimum grows to it, and one past the grid's right edge moves left;
 *   - panels that now overlap (one grew) push the lower one down, as a move does;
 *   - a panel the save does not have (new in this deploy, or dropped above) takes its default
 *     place; if one of the owner's panels is there, the first free rows under it in the same
 *     columns (the owner's panels never move for a new one).
 * Null only when there is nothing to keep (not a list, or no panel left): the default applies. */
export function parseLayout(value: unknown, fallback: Layout): Item[] | null {
  if (!Array.isArray(value)) return null;
  const kept: Item[] = [];
  for (const raw of value as unknown[]) {
    if (typeof raw !== "object" || raw === null) continue;
    const { id, x, y, w, h } = raw as Record<string, unknown>;
    const def = typeof id === "string" ? BY_ID.get(id as PanelId) : undefined;
    if (!def || kept.some((i) => i.id === def.id)) continue;
    if (!isInt(x) || !isInt(y) || !isInt(w) || !isInt(h) || x < 0 || y < 0) continue;
    const width = clamp(w, def.minW, COLS);
    const height = clamp(h, def.minH, MAX_ROWS);
    kept.push({ id: def.id, x: Math.min(x, COLS - width), y: Math.min(y, MAX_ROWS - height), w: width, h: height });
  }
  if (kept.length === 0) return null;
  let out = pushDown([], kept);
  for (const missing of fallback) {
    if (!out.some((i) => i.id === missing.id)) out = pushDown(out, [missing]);
  }
  return out.sort((a, b) => (ORDER.get(a.id) ?? 0) - (ORDER.get(b.id) ?? 0));
}

/** The saved layouts over the defaults, each migrated to today's panels; a width with no saved
 * layout, or an unreadable storage, gets its default. */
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
  // This version is migrated; a newer one (a rolled-back deploy) too, as far as its panels are
  // understood. An older one is another panel set (#347): the default.
  if (!isInt(version) || version < VERSION || typeof layouts !== "object" || layouts === null) return out;
  for (const bp of BREAKPOINTS) {
    const parsed = parseLayout((layouts as Record<string, unknown>)[bp], out[bp]);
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
