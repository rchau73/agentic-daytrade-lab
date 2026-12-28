// "I'd take this" (#203): the owner tags a candle on any chart as a case, with a side, an
// optional plan (entry, stop, target) and a note. Saved by the monitor in the cases journal on
// this machine (`/api/cases`), never sent anywhere else and never read by the bot; the analyst
// studies them each night (the Research page).
//
// Pure, so it is unit-tested without a canvas: the form's prefill and checks (the server checks
// the same and has the last word), the ★ markers and their tooltips, the API calls.
import type { SeriesMarker, UTCTimestamp } from "lightweight-charts";
import type {
  CandleData,
  CaseData,
  CaseField,
  CaseInput,
  CaseList,
  CaseProblem,
  CaseRefusal,
  CaseSide,
  Timeframe,
  WallsData,
} from "../schema";
import { formatPrice } from "../chart/chartData";
import { ManualApi, type GuardedAnswer } from "./manualDesk";
import { dayTime, ZONE_LABEL } from "./time";
import { tokens } from "./tokens";

export const STEP: Record<Timeframe, number> = { "30s": 30, "5m": 300, "15m": 900, "1h": 3600 };
export const TF_NAME: Record<Timeframe, string> = { "30s": "30 s", "5m": "5 min", "15m": "15 min", "1h": "1 h" };
/** BTC-PERPETUAL's tick: the prefilled stop sits one tick beyond the candle's extreme. */
export const TICK = 0.5;
/** The analyst replays a case with at least this stop (the harness's minimum, in bp). */
export const MIN_STOP_BP = 25;
export const NOTE_MAX = 500;
export const SIDE_WORDS: Record<CaseSide, string> = { long: "▲ Long", short: "▼ Short" };

type Time = UTCTimestamp;

// --- when and where a case is drawn -------------------------------------------------------------

/** The case's moment, UTC seconds: the close of the candle it tagged. */
export function caseMoment(c: Pick<CaseData, "tf" | "candle">): number {
  return Math.floor(Date.parse(c.candle) / 1000) + STEP[c.tf];
}

/** The bar of a chart (`step` seconds) that holds the moment's last second: on the chart it was
 * tagged on, its own candle; on the 30 s chart the bar that closes at the moment; on the 5 min,
 * 15 min and 1 h charts the candle that holds it. */
export function caseBar(c: Pick<CaseData, "tf" | "candle">, step: number): number {
  const last = caseMoment(c) - 1;
  return last - (((last % step) + step) % step);
}

export function caseMarkerId(c: Pick<CaseData, "id">): string {
  return `case-${c.id}`;
}

/** A small ★ at each case's bar, under the bar for a long (▲), over it for a short (▼), in the
 * `case` colour; only for bars the chart has (`bars`: their times; null: all). */
export function caseMarkers(
  cases: readonly CaseData[],
  step: number,
  bars: ReadonlySet<number> | null,
): SeriesMarker<Time>[] {
  const out: SeriesMarker<Time>[] = [];
  for (const c of cases) {
    const time = caseBar(c, step);
    if (bars && !bars.has(time)) continue;
    const long = c.side === "long";
    out.push({
      id: caseMarkerId(c),
      time: time as Time,
      position: long ? "belowBar" : "aboveBar",
      shape: long ? "arrowUp" : "arrowDown",
      color: tokens.case,
      text: "★",
      size: 1,
    });
  }
  return out;
}

/** "My case · ▲ Long · the 30 s candle of 20/12 00:08:30 BRT · entry 46,250.0 · stop 46,129.0 ·
 * target 46,666.5 · “exactly the type…”": hovering a ★. */
export function caseTooltip(c: CaseData): string {
  const plan = [
    c.entry !== null && `entry ${formatPrice(c.entry)}`,
    c.stop !== null && `stop ${formatPrice(c.stop)}`,
    c.target !== null && `target ${formatPrice(c.target)}`,
  ].filter(Boolean);
  return [
    `My case · ${SIDE_WORDS[c.side]} · ${candleWords(c.tf, c.candle)}`,
    ...plan,
    c.note && `“${c.note}”`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** "the 30 s candle of 20/12 00:08:30 BRT". */
export function candleWords(tf: Timeframe, candle: string): string {
  return `the ${TF_NAME[tf]} candle of ${dayTime(candle, true)} ${ZONE_LABEL}`;
}

export function caseTooltips(cases: readonly CaseData[]): Map<string, string> {
  return new Map(cases.map((c) => [caseMarkerId(c), caseTooltip(c)]));
}

// --- the form -----------------------------------------------------------------------------------

/** What the form holds: the prices as typed (text), so a half-typed number stays as it is. */
export interface CaseDraft {
  tf: Timeframe;
  candle: string;
  side: CaseSide;
  entry: string;
  stop: string;
  target: string;
  note: string;
}

export type DraftProblem = { field: CaseField; message: string };

function priceText(value: number | null): string {
  return value === null ? "" : value.toFixed(1);
}

/** The walls row known at a time (the latest computed at or before it); null: none. */
export function wallsAt(walls: readonly WallsData[], at: number): WallsData | null {
  let found: WallsData | null = null;
  for (const row of walls) {
    if (Date.parse(row.computed_at) / 1000 <= at) found = row;
    else break;
  }
  return found;
}

/** The next wall in the trade's direction: the nearest strike above the price for a long, below
 * it for a short, of either side's ranked walls; null: none known. */
export function nextWall(side: CaseSide, price: number, row: WallsData | null): number | null {
  if (!row) return null;
  const strikes = [...row.call, ...row.put].map((w) => w.wall);
  const beyond = strikes.filter((s) => (side === "long" ? s > price : s < price));
  if (beyond.length === 0) return null;
  return side === "long" ? Math.min(...beyond) : Math.max(...beyond);
}

/** The prices the form starts with: the candle's close, one tick beyond its extreme (its low for
 * a long), the next wall. */
export function prefill(
  side: CaseSide,
  candle: Pick<CandleData, "start" | "close" | "high" | "low" | "tf">,
  walls: readonly WallsData[],
): Pick<CaseDraft, "entry" | "stop" | "target"> {
  const stop = side === "long" ? candle.low - TICK : candle.high + TICK;
  const moment = Math.floor(Date.parse(candle.start) / 1000) + STEP[candle.tf];
  const target = nextWall(side, candle.close, wallsAt(walls, moment));
  return { entry: priceText(candle.close), stop: priceText(stop), target: priceText(target) };
}

/** A new case's draft for a candle on a chart. */
export function newDraft(
  side: CaseSide,
  candle: Pick<CandleData, "start" | "close" | "high" | "low" | "tf">,
  walls: readonly WallsData[],
): CaseDraft {
  return { tf: candle.tf, candle: candle.start, side, ...prefill(side, candle, walls), note: "" };
}

/** A saved case's draft, to edit it. */
export function draftOf(c: CaseData): CaseDraft {
  return {
    tf: c.tf,
    candle: c.candle,
    side: c.side,
    entry: priceText(c.entry),
    stop: priceText(c.stop),
    target: priceText(c.target),
    note: c.note,
  };
}

/** A price as typed: null when empty, NaN when not a number ("46,250.5" and "46250,5" read). */
export function parsePrice(text: string): number | null {
  const clean = text.trim().replace(/\s/g, "");
  if (clean === "") return null;
  const normal = /^\d{1,3}(,\d{3})+(\.\d+)?$/.test(clean) ? clean.replace(/,/g, "") : clean.replace(",", ".");
  return /^\d+(\.\d+)?$/.test(normal) ? Number(normal) : Number.NaN;
}

/** Why the draft cannot be saved, by field; the server checks the same (and has the last word). */
export function draftProblems(d: CaseDraft): DraftProblem[] {
  const out: DraftProblem[] = [];
  const prices = { entry: parsePrice(d.entry), stop: parsePrice(d.stop), target: parsePrice(d.target) };
  for (const field of ["entry", "stop", "target"] as const) {
    const value = prices[field];
    if (value !== null && !(Number.isFinite(value) && value > 0)) {
      out.push({ field, message: "Enter a price, like 46250.5." });
    }
  }
  if (out.length) return out;
  const { entry, stop, target } = prices;
  const long = d.side === "long";
  if (entry !== null && stop !== null && (long ? stop >= entry : stop <= entry)) {
    out.push({ field: "stop", message: `A ${d.side}'s stop is ${long ? "below" : "above"} its entry.` });
  }
  if (entry !== null && target !== null && (long ? target <= entry : target >= entry)) {
    out.push({ field: "target", message: `A ${d.side}'s target is ${long ? "above" : "below"} its entry.` });
  }
  if (d.note.length > NOTE_MAX) out.push({ field: "note", message: `At most ${NOTE_MAX} characters.` });
  return out;
}

/** "Stop 26 bp from the entry, target 3.4 R." and, under 25 bp, that the analyst widens it. */
export function planWords(d: CaseDraft): string {
  const entry = parsePrice(d.entry);
  const stop = parsePrice(d.stop);
  const target = parsePrice(d.target);
  if (entry === null || stop === null || !Number.isFinite(entry) || !Number.isFinite(stop) || entry <= 0) {
    return "";
  }
  const risk = Math.abs(entry - stop);
  const bp = (risk / entry) * 1e4;
  const parts = [`Stop ${bp.toFixed(1)} bp from the entry`];
  if (target !== null && Number.isFinite(target) && risk > 0) {
    parts.push(`target ${(Math.abs(target - entry) / risk).toFixed(1)} R`);
  }
  let text = `${parts.join(", ")}.`;
  if (bp < MIN_STOP_BP) text += ` The analyst replays it with the ${MIN_STOP_BP} bp minimum stop.`;
  return text;
}

export function toInput(d: CaseDraft): CaseInput {
  return {
    tf: d.tf,
    candle: d.candle,
    side: d.side,
    entry: parsePrice(d.entry),
    stop: parsePrice(d.stop),
    target: parsePrice(d.target),
    note: d.note.trim(),
  };
}

/** "20/12 00:08:30 BRT": a candle's start in the owner's zone. */
export function candleTime(iso: string): string {
  return `${dayTime(iso, true)} ${ZONE_LABEL}`;
}

// --- the API ------------------------------------------------------------------------------------

/** A write the server refused: its message, and the problems by field when it said them. */
export class CaseSaveError extends Error {
  constructor(
    message: string,
    readonly problems: CaseProblem[] = [],
  ) {
    super(message);
  }
}

export async function fetchCases(signal?: AbortSignal): Promise<CaseList> {
  const response = await fetch("/api/cases", { signal });
  if (!response.ok) throw new Error(`GET /api/cases: ${response.status}`);
  return (await response.json()) as CaseList;
}

function refused(answer: GuardedAnswer, what: string): CaseSaveError {
  const json = answer.json;
  const detail: unknown = json && typeof json === "object" && "detail" in json ? json.detail : null;
  if (answer.http === 422 && detail && typeof detail === "object" && "problems" in detail) {
    const refusal = detail as CaseRefusal;
    return new CaseSaveError(refusal.message, refusal.problems);
  }
  if (typeof detail === "string") return new CaseSaveError(`Not saved: ${detail}.`);
  if (answer.http === 0) return new CaseSaveError(`${what}: no answer (${answer.detail ?? "network"}). Nothing was written.`);
  return new CaseSaveError(`${what}: ${answer.http}. Nothing was written.`);
}

const ok = (answer: GuardedAnswer): boolean => answer.http >= 200 && answer.http < 300;

/** Save a new case (`id` null) or change one. The writes carry the page's session token, behind
 * the monitor's write guard (#370), as the manual desk's do. */
export async function saveCase(id: string | null, input: CaseInput, api: ManualApi = new ManualApi()): Promise<CaseData> {
  const url = id === null ? "/api/cases" : `/api/cases/${encodeURIComponent(id)}`;
  const method = id === null ? "POST" : "PUT";
  const answer = await api.request(method, url, input);
  if (!ok(answer)) throw refused(answer, `${method} ${url}`);
  return answer.json as CaseData;
}

export async function deleteCase(id: string, api: ManualApi = new ManualApi()): Promise<void> {
  const url = `/api/cases/${encodeURIComponent(id)}`;
  const answer = await api.request("DELETE", url);
  if (!ok(answer) && answer.http !== 404) throw refused(answer, `DELETE ${url}`);
}
