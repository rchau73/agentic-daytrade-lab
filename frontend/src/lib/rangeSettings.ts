// The Settings page (#166): the wall ranges' half-widths per side (call, put) and day type.
//
// The server validates the widths, computes the preview (each ranked wall's range with the widths
// typed, for today's day type) and writes the file the walls recorder rereads each minute
// (ADR 0008: no trading arithmetic in the browser). This file only reads what the owner types,
// calls the API and turns its answers into the page's words.
import type {
  DayType,
  RangeChange,
  RangeProblem,
  RangeSettingsView,
  RangeSide,
  RangesPreview,
  RangeWidthsData,
  SideRangeWidths,
  WidthSource,
} from "../schema";
import { ManualApi, type GuardedAnswer } from "./manualDesk";
import { clock, dayTime, ZONE_LABEL } from "./time";

export const SIDES: readonly RangeSide[] = ["call", "put"];
export const DAY_TYPES: readonly DayType[] = ["quiet", "normal", "high"];
export const API = "/api/settings/ranges";

export const SIDE_LABEL: Record<RangeSide, string> = { call: "▲ Call ranges", put: "▼ Put ranges" };
export const DAY_LABEL: Record<DayType, string> = { quiet: "Quiet", normal: "Normal", high: "High" };
export const DAY_HINT: Record<DayType, string> = {
  quiet: "Saturday, Sunday, holidays",
  normal: "every other day",
  high: "Friday, month's last business day, options expiry",
};

/** What Save does, said before the owner presses it (handoff: consequences, not "Are you sure?"). */
export const SAVE_CONSEQUENCE =
  "Applies from the next minute to new wall rows; ranges already recorded and open trades keep theirs.";

/** The six inputs as typed: text, so a half-typed "0." is kept as it is. */
export type WidthsText = Record<RangeSide, Record<DayType, string>>;

/** A width as the page shows it: "0.10", "0.125". */
export function widthText(value: number): string {
  const fixed = value.toFixed(2);
  return Number(fixed) === value ? fixed : String(value);
}

export function toText(widths: SideRangeWidths): WidthsText {
  const side = (w: RangeWidthsData) => ({ quiet: widthText(w.quiet), normal: widthText(w.normal), high: widthText(w.high) });
  return { call: side(widths.call), put: side(widths.put) };
}

/** A typed width as a number, or null when it is not one ("0,15" is read as 0.15). */
export function parseWidth(text: string): number | null {
  const clean = text.trim().replace(",", ".");
  if (!/^\d*\.?\d+$/.test(clean)) return null;
  const value = Number(clean);
  return Number.isFinite(value) ? value : null;
}

/** The six widths when each is a number, else null (and `notNumbers` names the inputs). */
export function parseAll(text: WidthsText): SideRangeWidths | null {
  const side = (s: RangeSide): RangeWidthsData | null => {
    const quiet = parseWidth(text[s].quiet);
    const normal = parseWidth(text[s].normal);
    const high = parseWidth(text[s].high);
    return quiet === null || normal === null || high === null ? null : { quiet, normal, high };
  };
  const call = side("call");
  const put = side("put");
  return call === null || put === null ? null : { call, put };
}

/** The inputs that are not numbers, "call-normal". */
export function notNumbers(text: WidthsText): string[] {
  return SIDES.flatMap((side) => DAY_TYPES.filter((day) => parseWidth(text[side][day]) === null).map((day) => `${side}-${day}`));
}

export function sameWidths(a: SideRangeWidths, b: SideRangeWidths): boolean {
  return SIDES.every((side) => DAY_TYPES.every((day) => a[side][day] === b[side][day]));
}

/** The server's refusal of one input (its day type), or of a side's order (quiet ≤ normal ≤ high). */
export function problemFor(problems: readonly RangeProblem[], side: RangeSide, field: DayType | "order"): RangeProblem | null {
  return problems.find((p) => p.side === side && p.field === field) ?? null;
}

/** A refusal in the page's words: "call normal 3 % is not above 0 and at most 2 %" → "Refused: …". */
export function refusalText(problem: RangeProblem): string {
  if (problem.field === "order") return `${sideWord(problem.side)}: each day type must be at most the next (quiet ≤ normal ≤ high).`;
  return `${sideWord(problem.side)} ${problem.field}: above 0 and at most 2 %.`;
}

function sideWord(side: RangeSide): string {
  return side === "call" ? "Call" : "Put";
}

// --- the source and the history -----------------------------------------------------------------

/** Where the active widths come from: "file, changed 19/12 11:00 BRT by Settings page". */
export function sourceText(view: Pick<RangeSettingsView, "source" | "changed_at" | "by">): string {
  if (view.source === "env") return "the env widths (ADL_WALL_HALF_WIDTH_PCT_*, else the defaults): no settings file";
  const when = view.changed_at ? `, changed ${dayTime(view.changed_at)} ${ZONE_LABEL}` : "";
  const who = view.by ? ` by ${view.by}` : "";
  return `the settings file${when}${who}`;
}

function sourceWord(source: WidthSource): string {
  return source === "file" ? "file" : "env";
}

/** One change in a line: "put quiet 0.10 → 0.15 %", or "back to the env widths". */
export function changeText(change: RangeChange): string {
  const parts: string[] = [];
  for (const side of SIDES) {
    for (const day of DAY_TYPES) {
      const before = change.old[side][day];
      const after = change.new[side][day];
      if (before !== after) parts.push(`${side} ${day} ${widthText(before)} → ${widthText(after)} %`);
    }
  }
  const values = parts.length > 0 ? parts.join(", ") : "no width changed";
  if (change.new_source === "env" && change.old_source === "file") return `back to the env widths (${values})`;
  return `${values} (${sourceWord(change.old_source)} → ${sourceWord(change.new_source)})`;
}

export function changeTime(change: RangeChange): string {
  return `${dayTime(change.at)} ${ZONE_LABEL}`;
}

// --- the preview --------------------------------------------------------------------------------

/** "Today 2026-12-19 (UTC) is a quiet day: call ± 0.10 %, put ± 0.15 %." */
export function previewTitle(preview: RangesPreview): string {
  const pct = (side: RangeSide) => {
    const value = side === "call" ? preview.call_pct : preview.put_pct;
    return value === null ? `${side} refused` : `${side} ± ${widthText(value)} %`;
  };
  return `Today ${preview.day} (UTC) is a ${preview.day_type} day: ${pct("call")}, ${pct("put")}.`;
}

export function previewWalls(preview: RangesPreview): string {
  if (preview.walls_at === null) return "No wall row today yet: the ranges show once the walls recorder writes today's first row.";
  return `For the walls of ${clock(preview.walls_at)} ${ZONE_LABEL}, the latest row.`;
}

/** A range "45,931.0–46,069.0". */
export function rangeText(low: number | null, high: number | null): string {
  if (low === null || high === null) return "–";
  const f = (v: number) => v.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return `${f(low)}–${f(high)}`;
}

/** The defaults Reset brings back, in words: "quiet 0.10, normal 0.20, high 0.30 %". */
export function widthsLine(widths: RangeWidthsData): string {
  return `quiet ${widthText(widths.quiet)}, normal ${widthText(widths.normal)}, high ${widthText(widths.high)} %`;
}

export function resetConsequence(defaults: SideRangeWidths): string {
  const same = DAY_TYPES.every((d) => defaults.call[d] === defaults.put[d]);
  const values = same
    ? `${widthsLine(defaults.call)} on both sides`
    : `call ${widthsLine(defaults.call)}; put ${widthsLine(defaults.put)}`;
  return `Removes the settings file: the env widths apply again (${values}) from the next minute. Ranges already recorded and open trades keep theirs.`;
}

// --- the API ------------------------------------------------------------------------------------

/** A refused save: the server's reason, and its problems when it named them. */
export class Refused extends Error {
  constructor(
    message: string,
    readonly problems: RangeProblem[],
  ) {
    super(message);
  }
}

async function answer<T>(response: Response, what: string): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  const detail: unknown = await response
    .json()
    .then((body: { detail?: unknown }) => body.detail)
    .catch(() => null);
  if (response.status === 422 && detail && typeof detail === "object" && "problems" in detail) {
    const refusal = detail as { message: string; problems: RangeProblem[] };
    throw new Refused(refusal.message, refusal.problems);
  }
  if (typeof detail === "string") throw new Refused(detail, []);
  throw new Error(`${what}: ${response.status}`);
}

export async function fetchSettings(signal?: AbortSignal): Promise<RangeSettingsView> {
  return answer<RangeSettingsView>(await fetch(API, { signal }), `GET ${API}`);
}

/** The answer of a write sent through `ManualApi.request` (#382: it carries the page's session
 * token): the body when 2xx; a `Refused` for a 422 with the server's problems, or for any other
 * refusal with the monitor's words (a 403 included); else an Error. */
function guardedAnswer<T>(sent: GuardedAnswer, what: string): T {
  if (sent.http >= 200 && sent.http < 300) return sent.json as T;
  const body = sent.json as { detail?: unknown } | null;
  const detail = body && typeof body === "object" ? body.detail : null;
  if (sent.http === 422 && detail && typeof detail === "object" && "problems" in detail) {
    const refusal = detail as { message: string; problems: RangeProblem[] };
    throw new Refused(refusal.message, refusal.problems);
  }
  if (sent.detail !== null) throw new Refused(sent.detail, []);
  throw new Error(`${what}: ${sent.http === 0 ? "no answer" : sent.http}`);
}

/** The preview is a POST, so it is guarded too. `ManualApi.request` takes no signal: a preview
 * aborted meanwhile is thrown away when its answer arrives. */
export async function fetchPreview(
  widths: SideRangeWidths,
  signal?: AbortSignal,
  api: ManualApi = new ManualApi(),
): Promise<RangesPreview> {
  const sent = await api.request("POST", `${API}/preview`, widths);
  signal?.throwIfAborted();
  return guardedAnswer<RangesPreview>(sent, `POST ${API}/preview`);
}

export async function saveWidths(widths: SideRangeWidths, api: ManualApi = new ManualApi()): Promise<RangeSettingsView> {
  return guardedAnswer<RangeSettingsView>(await api.request("PUT", API, widths), `PUT ${API}`);
}

export async function resetWidths(api: ManualApi = new ManualApi()): Promise<RangeSettingsView> {
  return guardedAnswer<RangeSettingsView>(await api.request("DELETE", API), `DELETE ${API}`);
}
