// The macro panes under the 5 min chart (#350): DVOL, VIX, DXY, the US yields and the ETF volume,
// as `GET /api/macro` sends them (5-minute bars, the source, the age, the market's closed spans,
// the 30-minute change and ρ with BTC). Context, not a signal. Pure: the pane draws what this says.
import type { MacroData, MacroPane, MacroSeries, MacroSource } from "../schema";

export const MACRO_STEP_S = 300;
/** The window asked for: the API's 2 days, less one bar of slack. */
export const MACRO_WINDOW_S = 2 * 86_400 - MACRO_STEP_S;
/** A 5-minute bar arrives at each close: once a minute is often enough. */
export const MACRO_POLL_MS = 60_000;

export async function fetchMacro(nowMs: number, signal?: AbortSignal): Promise<MacroData> {
  const to = new Date(nowMs + 60_000).toISOString();
  const from = new Date(nowMs + 60_000 - MACRO_WINDOW_S * 1000).toISOString();
  const query = new URLSearchParams({ from, to });
  const response = await fetch(`/api/macro?${query.toString()}`, { signal });
  if (!response.ok) throw new Error(`GET /api/macro: ${response.status}`);
  return (await response.json()) as MacroData;
}

export interface PaneDef {
  pane: MacroPane;
  title: string;
  /** How to read the line, for a screen reader and the pane's title. */
  what: string;
}

/** Top to bottom; the X axis (BRT) is under the last one. */
export const PANES: readonly PaneDef[] = [
  { pane: "dvol", title: "DVOL", what: "BTC implied volatility (Deribit)" },
  { pane: "vix", title: "VIX", what: "US equity implied volatility" },
  { pane: "dxy", title: "DXY", what: "the US dollar index" },
  { pane: "yields", title: "US yields", what: "the 2, 5 and 10-year Treasury yields" },
  { pane: "etf", title: "ETF volume", what: "IBIT and FBTC 5-minute volume, US hours" },
];

export function seriesOf(data: MacroData | null, pane: MacroPane): MacroSeries[] {
  return data ? data.series.filter((s) => s.pane === pane) : [];
}

const SOURCE_NAME: Record<MacroSource, string> = {
  tradingview: "TradingView",
  synthetic: "synthetic",
  proxy: "proxy",
  deribit: "Deribit",
};

/** The source flag: "TradingView", "synthetic", "proxy", "Deribit"; "—" before any source. */
export function sourceFlag(series: readonly MacroSeries[]): string {
  const names = [...new Set(series.map((s) => (s.source ? SOURCE_NAME[s.source] : null)).filter((s) => s !== null))];
  return names.length ? names.join(" + ") : "—";
}

export type PaneState = "live" | "stale" | "closed" | "waiting" | "loading";

/** The pane's state: waiting (no source has sent a bar), stale (a source has stopped while its
 * market is open; its line stops there), market closed (shaded), or live. */
export function paneState(series: readonly MacroSeries[]): PaneState {
  if (series.length === 0) return "loading";
  if (series.every((s) => s.source === null)) return "waiting";
  const shown = series.filter((s) => s.source !== null);
  if (shown.some((s) => s.stale)) return "stale";
  if (shown.every((s) => !s.market_open)) return "closed";
  return "live";
}

/** "3 min", "2 h 05", "1 d 4 h": a bar's age. */
export function ageText(ageS: number | null): string {
  if (ageS === null) return "no bar";
  const m = Math.floor(ageS / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} h ${String(m % 60).padStart(2, "0")}`;
  return `${Math.floor(h / 24)} d ${h % 24} h`;
}

/** The pane's state in words, beside its source flag. */
export function stateText(series: readonly MacroSeries[], title: string): string {
  const state = paneState(series);
  if (state === "loading") return "loading…";
  if (state === "waiting") return `${title}: ${series[0]?.waiting ?? "waiting for its source"}`;
  if (state === "stale") {
    const old = series.filter((s) => s.stale).map((s) => s.age_s ?? Infinity);
    const age = Math.max(...old);
    return Number.isFinite(age) ? `stale · last bar ${ageText(age)} ago` : "stale · no bar in this window";
  }
  if (state === "closed") return "market closed";
  return "live";
}

const isYield = (s: MacroSeries) => s.pane === "yields";

/** Compact shares: "1.24M", "860k", "420". */
export function compact(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1e6) return `${(value / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${(value / 1e3).toFixed(0)}k`;
  return value.toFixed(0);
}

function decimals(s: MacroSeries): number {
  if (s.source === "synthetic") return 3;
  if (s.pane === "dxy" || isYield(s)) return 3;
  return 2;
}

/** A value with its unit: "52.31", "4.215 %", "+0.120 %", "1.24M". */
export function valueText(s: MacroSeries, value: number): string {
  if (s.kind === "volume") return compact(value);
  const text = value.toFixed(decimals(s));
  return s.unit.startsWith("%") ? `${text} %` : s.unit === "USD" ? `$${text}` : text;
}

/** The last bar's value (the close; a volume for the ETFs), or null with no bar. */
export function lastValue(s: MacroSeries): number | null {
  const last = s.bars.at(-1);
  if (!last) return null;
  return s.kind === "volume" ? last.volume : last.close;
}

const signed = (v: number, digits: number) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(digits)}`;

/** The 30-minute change: in bp for a yield, in % for the synthetic DXY, in the unit otherwise;
 * for a volume, the 30 minutes' total. "—" when the bar 30 minutes back is missing. */
export function changeText(s: MacroSeries): string {
  if (s.kind === "volume") {
    const sum = volume30(s);
    return sum === null ? "30 min —" : `30 min ${compact(sum)}`;
  }
  if (s.change_30m === null) return "30 min —";
  if (isYield(s)) return `30 min ${signed(s.change_30m * 100, 1)} bp`;
  if (s.unit.startsWith("%")) return `30 min ${signed(s.change_30m, 3)} %`;
  return `30 min ${signed(s.change_30m, decimals(s))}`;
}

/** The last 30 minutes' volume (the last six 5-minute bars present in them), null with none. */
export function volume30(s: MacroSeries): number | null {
  const last = s.bars.at(-1);
  if (!last) return null;
  const since = Date.parse(last.start) - 25 * 60_000;
  const vols = s.bars.filter((b) => Date.parse(b.start) >= since && b.volume !== null).map((b) => b.volume ?? 0);
  return vols.length ? vols.reduce((a, b) => a + b, 0) : null;
}

/** "ρ +0.32": the 5-minute return correlation with BTC over 24 h; "ρ —" with too few bars, while
 * the market is closed, or for a volume. */
export function rhoText(s: MacroSeries): string {
  if (s.kind === "volume") return "ρ n/a";
  if (s.rho_24h === null) return "ρ —";
  return `ρ ${signed(s.rho_24h, 2)}`;
}

export function rhoTitle(s: MacroSeries): string {
  if (s.kind === "volume") return "No return correlation for a volume.";
  if (s.rho_24h === null) {
    return s.market_open
      ? `Too few 5-minute bars with BTC in the last 24 h (${s.rho_n}).`
      : "Market closed: no correlation on flat bars.";
  }
  return `Correlation of 5-minute returns with BTC, last 24 h, ${s.rho_n} bars (open market, moving bars only).`;
}

// --- the chart's data -----------------------------------------------------------------------------

/** The 5-minute slots of [from, to), UTC seconds: the panes' common grid, so every pane (and the
 * 5 min chart) has the same bar spacing; a slot without a bar is whitespace, never a value. */
export function grid(fromS: number, toS: number): number[] {
  const out: number[] = [];
  for (let t = Math.ceil(fromS / MACRO_STEP_S) * MACRO_STEP_S; t < toS; t += MACRO_STEP_S) out.push(t);
  return out;
}

export type Point = { time: number; value?: number };

/** A line (or a volume histogram) on the grid: the bar's close (or volume) where it exists,
 * whitespace where it is missing, so the line breaks at a gap and stops where the source stopped. */
export function lineData(s: MacroSeries, slots: readonly number[]): Point[] {
  const at = new Map<number, number>();
  for (const b of s.bars) {
    const v = s.kind === "volume" ? b.volume : b.close;
    if (v !== null) at.set(Date.parse(b.start) / 1000, v);
  }
  return slots.map((time) => {
    const value = at.get(time);
    return value === undefined ? { time } : { time, value };
  });
}

export type Candle = { time: number; open?: number; high?: number; low?: number; close?: number };

/** DXY's candles on the grid. The synthetic DXY has no high or low (a composite's extremes are not
 * known): its candles have no wicks, the body from open to close. */
export function candleData(s: MacroSeries, slots: readonly number[]): Candle[] {
  const at = new Map(s.bars.map((b) => [Date.parse(b.start) / 1000, b]));
  return slots.map((time) => {
    const b = at.get(time);
    if (!b) return { time };
    return {
      time,
      open: b.open,
      high: b.high ?? Math.max(b.open, b.close),
      low: b.low ?? Math.min(b.open, b.close),
      close: b.close,
    };
  });
}

export type MaskPoint = { time: number; value: number; color: string };

/** The market-hours mask on the grid, on a hidden scale of its own: 1 (a full-height band in
 * `closed`) on a closed slot, 0 (transparent) on an open one. It is the session, not a price:
 * every slot has a point, so a pane whose source has sent nothing yet still has the grid's time
 * axis (the library extrapolates nothing from whitespace alone). */
export function closedData(series: readonly MacroSeries[], slots: readonly number[], closed: string): MaskPoint[] {
  const spans = (series.find((s) => s.closed.length) ?? series[0])?.closed ?? [];
  const ranges = spans.map((p) => [Date.parse(p.start) / 1000, Date.parse(p.end) / 1000] as const);
  return slots.map((time) =>
    ranges.some(([a, b]) => time >= a && time < b) ? { time, value: 1, color: closed } : { time, value: 0, color: "rgba(0, 0, 0, 0)" },
  );
}

/** The pane's summary for a screen reader. */
export function paneLabel(def: PaneDef, series: readonly MacroSeries[]): string {
  const parts = series
    .filter((s) => s.source !== null)
    .map((s) => {
      const v = lastValue(s);
      return `${s.label} ${v === null ? "no bar" : valueText(s, v)} (${s.unit}), ${changeText(s)}, ${rhoText(s)}`;
    });
  return `${def.title}, ${def.what}: ${stateText(series, def.title)}. ${parts.join("; ")}`;
}
