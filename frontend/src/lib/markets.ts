// BTC and traditional markets (#217) on the Research page: the server computes every figure
// (`adl-research markets`, `GET /api/research/markets`); this file only chooses words, formats
// numbers and turns the points into chart lines.
import type { MarketData, MarketFlag, MarketRegime, MarketSeries } from "../schema";

const DASH = "–";

export async function fetchMarkets(signal?: AbortSignal): Promise<MarketData> {
  const response = await fetch("/api/research/markets", { signal });
  if (!response.ok) throw new Error(`GET /api/research/markets: ${response.status}`);
  return (await response.json()) as MarketData;
}

/** A correlation or beta, signed, 2 decimals: "+0.55", "−0.16", "–" when unknown. */
export function corr(value: number | null | undefined): string {
  if (value === null || value === undefined) return DASH;
  const text = Math.abs(value).toFixed(2);
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

/** A % move, signed, 1 decimal. */
export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined) return DASH;
  const text = Math.abs(value).toFixed(1);
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${text} %`;
}

export const REGIME_WORDS: Record<MarketRegime, string> = {
  coupled: "Coupled",
  decoupled: "Decoupled",
  inverse: "Inverse",
};

/** The regime in a sentence: "Coupled since 2026-10-02 (30-day correlation with the Nasdaq-100 +0.55)". */
export function regimeLine(regime: MarketRegime | null, since: string | null, corr30: number | null): string {
  if (regime === null) return "Regime unknown: too few closes yet.";
  const from = since ? ` since ${since}` : "";
  return `${REGIME_WORDS[regime]}${from} (30-day correlation with the Nasdaq-100 ${corr(corr30)}; coupled at ≥ +0.5, inverse at ≤ −0.5).`;
}

/** How old the data is, in words; `stale` past 3 US trading days. */
export function ageLine(asOf: string | null, old: number | null, stale: boolean): string {
  if (asOf === null) return "No US close yet.";
  const days = old === null ? "" : old === 0 ? ", the latest" : ` · ${old} US trading day${old === 1 ? "" : "s"} ago`;
  return `As of the US close of ${asOf}${days}${stale ? " · stale (older than 3 US trading days)" : ""}.`;
}

export function flagWords(flag: MarketFlag): string {
  return `${flag.day} · ${flag.kind === "cross" ? "Cross" : "2-week jump"}: ${flag.text}`;
}

export interface ChartPoint {
  /** UTC seconds of the day (00:00 UTC): Lightweight Charts' time. */
  time: number;
  value: number;
}

/** The 30- and 90-day lines of one series, without the days a window was short. */
export function lines(series: MarketSeries): { c30: ChartPoint[]; c90: ChartPoint[] } {
  const c30: ChartPoint[] = [];
  const c90: ChartPoint[] = [];
  for (const p of series.points) {
    const time = Date.parse(`${p.day}T00:00:00Z`) / 1000;
    if (p.corr_30 !== null) c30.push({ time, value: p.corr_30 });
    if (p.corr_90 !== null) c90.push({ time, value: p.corr_90 });
  }
  return { c30, c90 };
}

/** The chart's text alternative. */
export function chartLabel(series: MarketSeries): string {
  const first = series.points[0]?.day ?? DASH;
  return `BTC's 30- and 90-day correlation with the ${series.label}, ${first} to ${series.day ?? DASH}: now ${corr(series.corr_30)} (30 d) and ${corr(series.corr_90)} (90 d).`;
}
