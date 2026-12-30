// Defended levels and shadow trades (#179, E4 §8): `GET /api/shadow?date=YYYY-MM-DD` (#178).
//
// Shadow mode: the detector's signals and the trades it would have taken, journaled by the bot,
// never an order and never in the books (decision 2026-12-20). The figures (score, R, BTC) are
// the runner's, as journaled (ADR 0008: no trading arithmetic in the browser). This file only
// fetches the day and turns it into words; `chart/shadow.ts` turns it into the chart's drawing.
//
// Nothing here feeds the top bar's P&L or the Performance page: they read the account stream
// and `/api/performance`, which skip the shadow lines.
import type {
  ShadowDay,
  ShadowDecisionData,
  ShadowExitData,
  ShadowSignalData,
  ShadowSignalStatus,
  ShadowTradeData,
} from "../schema";
import { formatPnlBtc, signed } from "./account";
import { price } from "./journal";
import { hhmm, ZONE_LABEL } from "./time";

/** The detector runs on each 30 s close; the page reads the day this long after it, so the
 * runner has written its line (a level shows within one 30 s candle of its detection). */
export const SHADOW_PERIOD_MS = 30_000;
export const SHADOW_AFTER_CLOSE_MS = 3_000;

/** How long until the next read: the next 30 s close plus `SHADOW_AFTER_CLOSE_MS`. */
export function nextShadowRead(nowMs: number): number {
  const phase = (((nowMs - SHADOW_AFTER_CLOSE_MS) % SHADOW_PERIOD_MS) + SHADOW_PERIOD_MS) % SHADOW_PERIOD_MS;
  return SHADOW_PERIOD_MS - phase;
}

export async function fetchShadow(day: string, signal?: AbortSignal): Promise<ShadowDay> {
  const response = await fetch(`/api/shadow?date=${encodeURIComponent(day)}`, { signal });
  if (!response.ok) throw new Error(`GET /api/shadow: ${response.status}`);
  return (await response.json()) as ShadowDay;
}

// --- a defended level --------------------------------------------------------------------------

/** Each status in words, so a level's state is never read from its style alone. */
export const STATUS_WORD: Record<ShadowSignalStatus, string> = {
  new: "new",
  entered: "entered",
  skipped: "skipped",
  expired: "expired",
  invalidated: "× invalidated",
};

/** A level's price on its badge: whole dollars, the half when it has one ("46,520", "46,520.5"). */
export function levelPrice(value: number): string {
  return value.toLocaleString("en-US", { maximumFractionDigits: 1 });
}

/** A sweep reclaim (#204), not a defended level. */
export const isSweep = (s: ShadowSignalData) => s.setup === "sweep reclaim";

/** A sweep's glyph: ⤴ swept below and reclaimed (a long), ⤵ swept above (a short). */
export const sweepGlyph = (s: ShadowSignalData) => (s.kind === "support" ? "⤴" : "⤵");

/** The badge by the level's line: "S 46,520 · 74 · new" (S support, R resistance); a sweep
 * reclaim's "⤴ sweep 46,179 · 50 · new". */
export function levelBadge(s: ShadowSignalData): string {
  const head = isSweep(s) ? `${sweepGlyph(s)} sweep` : s.kind === "support" ? "S" : "R";
  return `${head} ${levelPrice(s.level)} · ${Math.round(s.score)} · ${STATUS_WORD[s.status]}`;
}

/** What hovering or focusing a level shows: what it is, its score, the detector's reason, and why
 * it was skipped, expired or invalidated. */
export function levelTooltip(s: ShadowSignalData): string {
  const name = s.kind === "support" ? "Support" : "Resistance";
  const what = isSweep(s)
    ? `Sweep ${s.kind === "support" ? "below" : "above"} ${levelPrice(s.level)} reclaimed`
    : `${name} ${levelPrice(s.level)} defended`;
  const head = `Shadow · ${what} · score ${Math.round(s.score)} · ${STATUS_WORD[s.status]}`;
  return [head, s.reason, s.why ? `Why ${s.status}: ${s.why}` : null].filter(Boolean).join("\n");
}

// --- a shadow trade ----------------------------------------------------------------------------

const PCT = (fraction: number) => `${Math.round(fraction * 100)} %`;

/** "+1.40 R". */
export function formatR(value: number): string {
  return `${signed(value)} R`;
}

/** The order side of an exit: a long exits by selling. */
export function exitSide(trade: ShadowTradeData): "buy" | "sell" {
  return trade.side === "buy" ? "sell" : "buy";
}

/** A pullback slice (#222): a hypothetical slice added to the live trade, not a trade of its own. */
export const isPullback = (t: ShadowTradeData) => t.setup === "pullback slice";

/** The flow exits (#248): the live trade's slices followed in shadow, the last target trailed by
 * the flow and a reversal that closes every slice and the runner. */
export const isFlowExit = (t: ShadowTradeData) => t.setup === "flow exit";

/** The range edge as the first target of a continuation pullback (PRD v3.43): the live trade's
 * exits in shadow with the first one at the entry range's far edge, then today's exits. */
export const isEdgeExit = (t: ShadowTradeData) => t.setup === "edge first exit";

/** The edge shadow's first exit in words: where it rests or filled, beside the live one, and
 * when its stops reached break-even. */
export function edgeText(t: ShadowTradeData): string {
  const live = t.live_first_exit === null ? "" : ` (live: ${price(t.live_first_exit)})`;
  const first =
    t.first_exit_at !== null && t.first_exit_fill !== null
      ? `first exit filled at ${price(t.first_exit_fill)} ${at(t.first_exit_at)}${live}`
      : t.first_exit !== null
        ? `first exit rests at ${price(t.first_exit)}${t.first_exit_levels?.includes("EDGE") ? ", the range edge" : ""}${live}`
        : `no first exit resting${live}`;
  const be = t.break_even_at === null ? "stops at full risk" : `stops at break-even since ${at(t.break_even_at)}`;
  return `${first} · ${be}`;
}

const at = (iso: string) => `${hhmm(iso)} ${ZONE_LABEL}`;

// --- the direction shadows (PRD v3.48): walls near σ, and Wyckoff phase A ------------------------

/** The two direction shadows: each its own trade on today's rules, simulated, never an order. */
export const isSigmaDefence = (t: { setup: string }) => t.setup === "sigma defence";
export const isPhaseA = (t: { setup: string }) => t.setup === "phase A";
export const isDirection = (t: { setup: string }) => isSigmaDefence(t) || isPhaseA(t);

/** A direction shadow's name on the page: "σ defence", "phase A". */
export function directionName(t: { setup: string }): string {
  return isSigmaDefence(t) ? "σ defence" : "phase A";
}

/** "−1σ" as journaled ("-1σ"), with a true minus sign. */
export function sigmaLevel(level: string | null): string {
  return level === null ? "–" : level.replace("-", "−");
}

type SigmaFields = Pick<ShadowDecisionData, "sigma_level" | "sigma_widths" | "sigma_bp" | "sigma_missing">;

/** The σ distance in words: "−1σ · 0.00 width · 4.6 bp"; why it is missing otherwise. */
export function sigmaText(d: SigmaFields): string {
  if (d.sigma_level === null || d.sigma_widths === null) return d.sigma_missing ?? "no sigma";
  const bp = d.sigma_bp === null ? "" : ` · ${d.sigma_bp.toLocaleString("en-US", { maximumFractionDigits: 1 })} bp`;
  return `${sigmaLevel(d.sigma_level)} · ${d.sigma_widths.toFixed(2)} width${bp}`;
}

/** What one direction shadow did at a close: "▲ buy · enter SD-5991984", "stand aside". */
export function verdictText(d: ShadowDecisionData): string {
  if (d.side === null) return "stand aside";
  const side = d.side === "buy" ? "▲ buy" : "▼ sell";
  const opened = d.verdict === "enter" && d.opens !== null ? ` ${d.opens}` : "";
  return `${side} · ${d.verdict}${opened}`;
}

/** The live decision at the same close: "look to buy (close inside) · trade 5991984". */
export function liveText(d: ShadowDecisionData): string {
  const rule = d.live_rule === null ? "" : ` (${d.live_rule})`;
  const trade = d.live_trade === null ? "" : ` · trade ${d.live_trade}`;
  const blocked = d.live_blocked === null ? "" : ` · not opened: ${d.live_blocked}`;
  return `${d.live_action}${rule}${trade}${blocked}`;
}

/** One live decision with both shadows beside it. */
export interface DirectionRow {
  time: string;
  live: ShadowDecisionData;
  sigma: ShadowDecisionData | null;
  phaseA: ShadowDecisionData | null;
}

/** The day's direction-shadow decisions, one row per 5-minute close, by time. */
export function directionRows(day: ShadowDay): DirectionRow[] {
  const byTime = new Map<string, DirectionRow>();
  for (const d of day.decisions) {
    const row = byTime.get(d.time) ?? { time: d.time, live: d, sigma: null, phaseA: null };
    if (isSigmaDefence(d)) row.sigma = d;
    else if (isPhaseA(d)) row.phaseA = d;
    byTime.set(d.time, row);
  }
  return [...byTime.values()].sort((a, b) => a.time.localeCompare(b.time));
}

/** A direction shadow's trade in words, with the split the review reads (σ band, gamma). */
export function directionText(t: ShadowTradeData): string {
  const side = t.side === "buy" ? "buy" : "sell";
  const usd = t.amount_usd.toLocaleString("en-US", { maximumFractionDigits: 0 });
  const band = t.sigma_band === null ? "" : `, ${t.sigma_band}`;
  const split = [
    t.sigma_level === null ? null : `${sigmaLevel(t.sigma_level)}${band}`,
    t.regime === null ? null : `${t.regime} gamma`,
    isPhaseA(t) && t.wyckoff_phase !== null ? `phase ${t.wyckoff_phase}` : null,
  ].filter((part) => part !== null);
  const parts = split.length > 0 ? ` · ${split.join(" · ")}` : "";
  const live = t.live_trade === null ? "" : ` · live trade ${t.live_trade} from the same decision`;
  return `Shadow ${directionName(t)} · ${side} ${usd} USD at ${price(t.entry)} · stop ${price(t.initial_stop)}${parts}${live} · today's rules, simulated · not an order`;
}

export function entryText(t: ShadowTradeData): string {
  const side = t.side === "buy" ? "buy" : "sell";
  if (isDirection(t)) return directionText(t);
  if (isEdgeExit(t))
    return `Shadow edge first exit · live trade ${t.live_trade ?? "?"}'s ${side} slices, ${t.amount_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD at ${price(t.entry)} · ${edgeText(t)} · then today's exits · not an order`;
  if (isFlowExit(t))
    return `Shadow flow exits · the live trade's ${side} slices, ${t.amount_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD at ${price(t.entry)} · the last target follows the flow${t.target === null ? "" : ` (now ${price(t.target)})`} · a reversal closes every slice and the runner · not an order`;
  if (isPullback(t))
    return `Shadow pullback slice · ${side} ${t.amount_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD at ${price(t.entry)} · its own stop ${price(t.initial_stop)} · added to the live trade · not an order`;
  return `Shadow entry · ${side} ${t.amount_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD at ${price(t.entry)} · stop ${price(t.initial_stop)} · score ${Math.round(t.score)} · not an order`;
}

export function exitText(t: ShadowTradeData, e: ShadowExitData, last: boolean): string {
  const parts = [`Shadow ${e.label} · ${exitSide(t)} ${PCT(e.fraction)} at ${price(e.price)} · ${formatR(e.r)}`];
  if (e.note) parts.push(e.note);
  if (last && t.status === "closed" && t.result_r !== null) parts.push(`result ${resultText(t)}`);
  return parts.join(" · ");
}

/** A closed trade's result: "+1.40 R · +0.000021 BTC"; "open" while it runs. */
export function resultText(t: ShadowTradeData): string {
  if (t.status !== "closed" || t.result_r === null) return "open";
  const btc = t.result_btc === null ? "" : ` · ${formatPnlBtc(t.result_btc, 6)}`;
  return `${formatR(t.result_r)}${btc}`;
}

export type Tone = "gain" | "loss" | "flat" | "open";

export function resultTone(t: ShadowTradeData): Tone {
  if (t.status !== "closed" || t.result_r === null) return "open";
  return t.result_r > 0 ? "gain" : t.result_r < 0 ? "loss" : "flat";
}

/** The exits in a row of the Detail page: "partial 50 % at 46,580.0 (+2.00 R) · trail …". */
export function exitsText(t: ShadowTradeData): string {
  if (t.exits.length === 0) return "–";
  return t.exits.map((e) => `${e.label} ${PCT(e.fraction)} at ${price(e.price)} (${formatR(e.r)})`).join(" · ");
}

/** The day's levels in one line: "4 defended levels: 1 entered, 2 skipped, 1 expired"; the sweep
 * reclaims (#204) after them: "· 2 sweeps: 1 entered, 1 expired". */
export function signalsSummary(day: ShadowDay): string {
  if (day.signals.length === 0) return "No defended level detected this day.";
  const defended = day.signals.filter((s) => !isSweep(s));
  const sweeps = day.signals.filter(isSweep);
  const parts: string[] = [];
  if (defended.length > 0 || sweeps.length === 0) parts.push(counted(defended, "defended level", "defended levels"));
  if (sweeps.length > 0) parts.push(counted(sweeps, "sweep", "sweeps"));
  return parts.join(" · ");
}

function counted(signals: ShadowSignalData[], one: string, many: string): string {
  const n = signals.length;
  const counts = new Map<ShadowSignalStatus, number>();
  for (const s of signals) counts.set(s.status, (counts.get(s.status) ?? 0) + 1);
  const order: ShadowSignalStatus[] = ["new", "entered", "skipped", "expired", "invalidated"];
  const parts = order.filter((s) => counts.has(s)).map((s) => `${counts.get(s)} ${s}`);
  return `${n} ${n === 1 ? one : many}: ${parts.join(", ")}`;
}
