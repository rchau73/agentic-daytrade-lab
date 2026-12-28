// Each chart's zoom (#218), remembered on this device (localStorage) like the layout, so a
// reload or a deploy leaves the charts as the owner left them. Never sent to the server.
//
// What a chart keeps (a "view"):
//   - the bar spacing: how wide a bar is drawn, in px (the zoom);
//   - whether it follows the live edge (the last bar in sight, so a new bar moves the chart on)
//     and how far the last bar sits from the right edge, in bars; or, parked on the past, the
//     first and last times in sight;
//   - the price scale: automatic, or the range the owner dragged it to.
// "Reset layout" also forgets every chart's zoom (they go back to their opening span).

export type PriceView = { auto: true } | { auto: false; from: number; to: number };

export interface ChartView {
  barSpacing: number;
  /** Following the live edge: `rightOffset` bars between the last bar and the right edge. */
  follow: boolean;
  rightOffset: number;
  /** Parked on the past (`follow` false): the times in sight, UTC seconds. */
  from: number | null;
  to: number | null;
  price: PriceView;
}

export const STORAGE_KEY = "adl.monitor.zoom.v1";
const VERSION = 1;
/** Saves wait for the owner to stop zooming or scrolling for this long. */
export const SAVE_DELAY_MS = 300;

/** The bounds a sound view stays in; anything outside is a bad save and is not used. */
const MIN_SPACING = 0.1;
const MAX_SPACING = 500;
const MAX_OFFSET = 10_000;

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** A saved view, if it is sound; else null (the chart opens on its default span). */
export function parseView(value: unknown): ChartView | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (!isNum(v.barSpacing) || v.barSpacing < MIN_SPACING || v.barSpacing > MAX_SPACING) return null;
  if (typeof v.follow !== "boolean") return null;
  const rightOffset = isNum(v.rightOffset) && Math.abs(v.rightOffset) <= MAX_OFFSET ? v.rightOffset : 0;
  let from: number | null = null;
  let to: number | null = null;
  if (!v.follow) {
    if (!isNum(v.from) || !isNum(v.to) || v.from >= v.to) return null;
    from = v.from;
    to = v.to;
  }
  return { barSpacing: v.barSpacing, follow: v.follow, rightOffset, from, to, price: parsePrice(v.price) };
}

function parsePrice(value: unknown): PriceView {
  if (typeof value !== "object" || value === null) return { auto: true };
  const p = value as Record<string, unknown>;
  if (p.auto === false && isNum(p.from) && isNum(p.to) && p.from < p.to) return { auto: false, from: p.from, to: p.to };
  return { auto: true };
}

function readAll(storage: Pick<Storage, "getItem"> | undefined): Record<string, unknown> {
  try {
    const saved: unknown = JSON.parse(storage?.getItem(STORAGE_KEY) ?? "null");
    if (typeof saved !== "object" || saved === null) return {};
    const charts = (saved as { charts?: unknown }).charts;
    return typeof charts === "object" && charts !== null ? (charts as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** The chart's saved view, or null: none, unreadable or bad. */
export function loadView(storage: Pick<Storage, "getItem"> | undefined, chart: string): ChartView | null {
  return parseView(readAll(storage)[chart]);
}

/** Save one chart's view, keeping the others'. */
export function saveView(storage: Pick<Storage, "getItem" | "setItem"> | undefined, chart: string, view: ChartView): void {
  const charts = { ...readAll(storage), [chart]: view };
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify({ version: VERSION, charts }));
  } catch {
    // Private mode or a full storage: the zoom lasts until the page closes.
  }
}

// --- Reset ------------------------------------------------------------------------------------

const resetListeners = new Set<() => void>();

/** A chart hears "Reset layout" here, to go back to its opening span. */
export function onZoomReset(listener: () => void): () => void {
  resetListeners.add(listener);
  return () => resetListeners.delete(listener);
}

/** "Reset layout": every saved zoom is removed and every chart goes back to its opening span. */
export function resetZoom(storage: Pick<Storage, "removeItem"> | undefined): void {
  try {
    storage?.removeItem(STORAGE_KEY);
  } catch {
    // Nothing to remove.
  }
  for (const listener of resetListeners) listener();
}

// --- Restoring --------------------------------------------------------------------------------

export type RestorePlan =
  | { kind: "edge"; barSpacing: number; rightOffset: number }
  | { kind: "range"; from: number; to: number };

/** The default room right of the last bar (the chart's `rightOffset`). */
export const EDGE_OFFSET = 4;

/** How to put a saved view back on a chart whose bars run `first`…`last` (UTC seconds): a
 * following chart goes to the live edge at its zoom; a parked one to its times, if they are
 * still loaded, else to the live edge at the same zoom. */
export function restorePlan(view: ChartView, first: number, last: number): RestorePlan {
  if (!view.follow && view.from !== null && view.to !== null && view.from >= first && view.to <= last) {
    return { kind: "range", from: view.from, to: view.to };
  }
  return { kind: "edge", barSpacing: view.barSpacing, rightOffset: view.follow ? view.rightOffset : EDGE_OFFSET };
}
