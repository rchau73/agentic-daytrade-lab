// #396: which volume profile a view draws. "Swing" is the anchored VPVR (#247, from the swing
// where the move started); "Day" is the UTC day's (#390, from 00:00 UTC). The DOM's left column
// shows one of them, its gray bars, its POC/VAH/VAL and its delta together; the 5 min and 30 s
// charts show one or both. Saved on this device per DOM ("dom:panel", "dom:phone") and per chart
// ("chart:5m", "chart:30s"), never sent to the server.

export type DomSpan = "swing" | "day";
export type ChartSpan = DomSpan | "both";

export const DOM_SPANS: readonly DomSpan[] = ["swing", "day"];
export const CHART_SPANS: readonly ChartSpan[] = ["swing", "day", "both"];

export const SPAN_LABEL: Record<ChartSpan, string> = { swing: "Swing", day: "Day", both: "Both" };

/** What each span covers, in words (titles and screen readers). */
export const SPAN_WORDS: Record<ChartSpan, string> = {
  swing: "since the swing where the move started (the anchored VPVR)",
  day: "since 00:00 UTC (21:00 BRT)",
  both: "the swing's and the day's side by side",
};

/** The defaults: the anchored profile, as before #396. */
export const DEFAULT_DOM_SPAN: DomSpan = "swing";
export const DEFAULT_CHART_SPAN: ChartSpan = "swing";

export const SPAN_KEY = "adl.monitor.profileSpan.v1";

function readAll(storage: Pick<Storage, "getItem"> | undefined): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(storage?.getItem(SPAN_KEY) ?? "null");
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
  } catch {
    // Not JSON (an old or hand-edited value): the defaults
    return {};
  }
}

function write(storage: Pick<Storage, "getItem" | "setItem"> | undefined, key: string, value: string): void {
  const all = { ...readAll(storage), [key]: value };
  try {
    storage?.setItem(SPAN_KEY, JSON.stringify(all));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}

/** One DOM's saved span ("panel", "phone"); anything else is the default. */
export function loadDomSpan(storage: Pick<Storage, "getItem"> | undefined, instance: string): DomSpan {
  const saved = readAll(storage)[`dom:${instance}`];
  return DOM_SPANS.find((s) => s === saved) ?? DEFAULT_DOM_SPAN;
}

export function saveDomSpan(storage: Pick<Storage, "getItem" | "setItem"> | undefined, instance: string, span: DomSpan): void {
  write(storage, `dom:${instance}`, span);
}

/** One chart's saved span ("5m", "30s"); anything else is the default. */
export function loadChartSpan(storage: Pick<Storage, "getItem"> | undefined, chart: string): ChartSpan {
  const saved = readAll(storage)[`chart:${chart}`];
  return CHART_SPANS.find((s) => s === saved) ?? DEFAULT_CHART_SPAN;
}

export function saveChartSpan(storage: Pick<Storage, "getItem" | "setItem"> | undefined, chart: string, span: ChartSpan): void {
  write(storage, `chart:${chart}`, span);
}

/** The DOM's other span: its header's toggle. */
export function otherSpan(span: DomSpan): DomSpan {
  return span === "swing" ? "day" : "swing";
}

/** Which profiles a chart draws for its span. */
export function chartDraws(span: ChartSpan): { swing: boolean; day: boolean } {
  return { swing: span !== "day", day: span !== "swing" };
}
