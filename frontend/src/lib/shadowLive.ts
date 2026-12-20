// The shadow detector's live marks (#201, a follow-up of #182 and #197): what `/ws/flow`'s
// `shadow` message carries about once a second, drawn in the DOM's Shadow lane, the tapes' S
// column and the event strip. Pure, so it is unit-tested without a page.
//
// Each message is the whole current set (`ShadowLiveData.marks`), so the page keeps:
// - the last message and when it came (the heartbeat: "last checked 2 s ago", stale, off);
// - the marks that left the set, with the server's time of the first message without them: a mark
//   whose id disappears fades over 5 s (handoff "Fading"), then is gone;
// - every mark seen since the page opened, in its latest form, for the strip and the tapes (the
//   strip keeps what the lane let go; a reload starts it again, as nothing live is journaled).
//
// How long a mark stays (handoff "The marks"): an event (iceberg, absorption) lingers 10 s from
// the end of the second it last describes, then fades over 5 s, as a flow sign; a state (a level
// being tested, the breakout area) stays while it is in the set. Leaving the set fades either
// one from then, over 5 s, unless it was fading already and is fainter that way. No detection
// happens here (ADR 0008): the numbers and words are the detector's.
import type { ShadowLiveData, ShadowLiveKind, ShadowLiveMark } from "../schema";
import { price } from "./journal";
import { levelPrice } from "./shadow";
import { LEVEL_TIMING, opacityAt, SIGN_TIMING, type LaneMark, type StripEntry, type TapeShadow } from "./shadowMarks";

/** The heartbeat is stale when the last check is older than this (ms, the page's clock). */
export const LIVE_STALE_MS = 5_000;
/** ... or when the flow second the detector read is older than this (s, `flow_age`). */
export const FLOW_STALE_S = 5;
/** The marks kept for the strip and the tapes, newest first by when each began. */
export const LIVE_HISTORY = 60;

const ms = (iso: string) => Date.parse(iso);
/** A flow second lasts this long: an event's linger starts when its second ends. */
const SECOND_MS = 1_000;

export interface LiveGone {
  mark: ShadowLiveMark;
  /** The server's time of the first message without it (ms). */
  at: number;
}

export interface LiveState {
  /** The last `shadow` message's data, null before the first. */
  data: ShadowLiveData | null;
  /** When it came, by the page's monotonic clock (ms): the heartbeat ages from here. */
  receivedAt: number;
  /** Its envelope's time (ms, the server's clock). */
  serverAt: number;
  /** The marks that left the set and are still fading, by id. */
  gone: ReadonlyMap<string, LiveGone>;
  /** Every mark seen (latest form), by id, at most `LIVE_HISTORY`. */
  history: ReadonlyMap<string, ShadowLiveMark>;
}

export const NO_LIVE: LiveState = { data: null, receivedAt: 0, serverAt: 0, gone: new Map(), history: new Map() };

const isEvent = (kind: ShadowLiveKind) => kind === "iceberg" || kind === "absorption";

/** `prev` with a new message: the ids no longer in it start fading at `serverAt`; an id that comes
 * back stops fading; a faded one is dropped. */
export function applyLive(prev: LiveState, data: ShadowLiveData, serverAt: number, receivedAt: number): LiveState {
  const now = new Set(data.marks.map((m) => m.id));
  const gone = new Map<string, LiveGone>();
  for (const [id, g] of prev.gone) {
    if (!now.has(id) && serverAt - g.at < LEVEL_TIMING.fade) gone.set(id, g);
  }
  for (const m of prev.data?.marks ?? []) if (!now.has(m.id) && !gone.has(m.id)) gone.set(m.id, { mark: m, at: serverAt });
  const all = new Map(prev.history);
  for (const m of data.marks) all.set(m.id, m);
  const history =
    all.size <= LIVE_HISTORY
      ? all
      : new Map([...all.values()].sort((a, b) => ms(b.since) - ms(a.since)).slice(0, LIVE_HISTORY).map((m) => [m.id, m]));
  return { data, receivedAt, serverAt, gone, history };
}

// --- the heartbeat -----------------------------------------------------------------------------

export type HeartbeatState = "waiting" | "off" | "stale" | "quiet" | "live";

export interface Heartbeat {
  state: HeartbeatState;
  /** Seconds since the detector last checked, null before the first message. */
  age: number | null;
  /** The lane header's words after "Shadow". */
  text: string;
}

/** The detector's heartbeat at `now` (the page's monotonic clock): "waiting" before the first
 * message, "off" when the detector or its per-second marks are off, "stale" when the last check is
 * older than 5 s (or the flow it read is), else "quiet" (no mark) or "live". The check's age is
 * the time since the message came plus how old `checked_at` was then, so the two clocks never
 * meet. */
export function heartbeat(live: LiveState, now: number): Heartbeat {
  const data = live.data;
  if (!data) return { state: "waiting", age: null, text: "waiting for the detector's first check" };
  const ageMs = Math.max(0, now - live.receivedAt) + Math.max(0, live.serverAt - ms(data.checked_at));
  const age = Math.floor(ageMs / 1000);
  const checked = `last checked ${age} s ago`;
  if (!data.enabled) return { state: "off", age, text: "detector off" };
  if (ageMs > LIVE_STALE_MS) return { state: "stale", age, text: `stale · ${checked}` };
  if (data.flow_age === null) return { state: "stale", age, text: `stale · no flow read yet · ${checked}` };
  if (data.flow_age > FLOW_STALE_S) {
    return { state: "stale", age, text: `stale · flow ${Math.round(data.flow_age)} s old · ${checked}` };
  }
  if (data.marks.length === 0) return { state: "quiet", age, text: `quiet · ${checked}` };
  return { state: "live", age, text: `live · ${checked}` };
}

// --- words -------------------------------------------------------------------------------------

/** USD the detector's way: "1.21M", "182k", "640". */
export function usdShort(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${Math.round(value / 1_000)}k`;
  return `${Math.round(value)}`;
}

const side = (m: ShadowLiveMark) => (m.kind === "support" ? "bids" : "asks");
const letter = (m: ShadowLiveMark) => (m.kind === "support" ? "S" : "R");
const ratioText = (r: number | null) => (r === null ? "" : `${r.toLocaleString("en-US", { maximumFractionDigits: 1 })}×`);

/** The detector's words, arrows as →, its first letter capital. */
export function liveWords(m: ShadowLiveMark): string {
  const text = m.text.replace(/ -> /g, " → ").replace(/^absorption:\s*/, "");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The volume a breakout candle needs, as the detector wrote it ("380k"), or null. */
export function breakoutNeeds(m: ShadowLiveMark): string | null {
  return /([\d.,]+[kM]?) USD volume \(/.exec(m.text)?.[1] ?? null;
}

const GLYPH: Record<ShadowLiveKind, string> = { iceberg: "◇", absorption: "▣", "level test": "┆", "breakout area": "⇡" };

export function liveGlyph(m: ShadowLiveMark): string {
  if (m.mark === "breakout area") return m.direction === "down" ? "⇣" : "⇡";
  return GLYPH[m.mark];
}

/** The lane's short form: "iceberg? asks ×3 · 182k→64k→171k", "1.21M sold in · 540k absorbed ·
 * 2.1×", "S? 46,344 · 1 test", "breakout area 46,450–46,470 · needs 380k · 120k so far". */
export function liveShort(m: ShadowLiveMark): string {
  switch (m.mark) {
    case "iceberg": {
      const sizes = m.sizes.length ? ` · ${m.sizes.map(usdShort).join("→")}` : "";
      return `iceberg? ${side(m)} ×${m.refills ?? 0}${sizes}`;
    }
    case "absorption": {
      const verb = m.kind === "support" ? "sold" : "bought";
      const parts = [
        m.volume !== null ? `${usdShort(m.volume)} ${verb} in` : null,
        m.absorbed !== null ? `${usdShort(m.absorbed)} absorbed` : null,
        m.ratio !== null ? ratioText(m.ratio) : null,
      ].filter(Boolean);
      return parts.length ? parts.join(" · ") : liveWords(m);
    }
    case "level test": {
      const n = m.tests ?? 0;
      return `${letter(m)}? ${levelPrice(m.price)} · ${n} test${n === 1 ? "" : "s"}`;
    }
    case "breakout area": {
      const needs = breakoutNeeds(m);
      const so = m.volume !== null ? `${usdShort(m.volume)} so far` : null;
      return [`breakout area ${levelPrice(m.low)}–${levelPrice(m.high)}`, needs ? `needs ${needs}` : null, so]
        .filter(Boolean)
        .join(" · ");
    }
  }
}

/** The strip's title of a live mark. */
export function liveTitle(m: ShadowLiveMark): string {
  switch (m.mark) {
    case "iceberg":
      return "Iceberg?";
    case "absorption":
      return "Absorbed";
    case "level test":
      return m.kind === "support" ? "Support tested" : "Resistance tested";
    case "breakout area":
      return m.direction === "down" ? "Breakout area down" : "Breakout area up";
  }
}

/** What a screen reader hears of a live mark, with its exact price. */
export function liveLabel(m: ShadowLiveMark): string {
  switch (m.mark) {
    case "iceberg":
      return `${liveWords(m)}, at ${price(m.price)}`;
    case "absorption":
      return `Absorbed: ${liveWords(m)}, at ${price(m.price)}`;
    case "level test": {
      const n = m.tests ?? 0;
      const names = m.level_names.length ? ` (${m.level_names.join(", ")})` : "";
      return `${m.kind === "support" ? "Support" : "Resistance"} being tested at ${price(m.price)}${names}: ${n} rejected test${n === 1 ? "" : "s"}, not defended yet`;
    }
    case "breakout area": {
      const needs = breakoutNeeds(m);
      const so = m.volume !== null ? `; this candle ${usdShort(m.volume)} USD so far${m.ratio !== null ? ` (${ratioText(m.ratio)} the average)` : ""}` : "";
      return `Breakout area ${m.direction ?? "up"} from ${price(m.low)} to ${price(m.high)}${needs ? `: a 30 s candle needs ${needs} USD volume` : ""}${so}`;
    }
  }
}

// --- the lane ----------------------------------------------------------------------------------

/** A live mark's opacity at `now` (the server's clock) while in the set: an event lingers 10 s
 * from its second's end, then fades 5 s; a state stays. */
function presentOpacity(m: ShadowLiveMark, now: number, reduced: boolean): number {
  return isEvent(m.mark) ? opacityAt(ms(m.time) + SECOND_MS, SIGN_TIMING, now, reduced) : 1;
}

function laneMark(m: ShadowLiveMark, opacity: number): LaneMark {
  return {
    id: `live:${m.id}`,
    kind: "live",
    price: m.price,
    glyph: liveGlyph(m),
    text: liveShort(m),
    label: liveLabel(m),
    opacity,
    area: m.mark === "breakout area" ? { low: m.low, high: m.high } : undefined,
  };
}

/** The live marks the lane shows at `now` (the server's clock), the fading ones included. */
export function liveLaneMarks(live: LiveState, now: number, reduced = false): LaneMark[] {
  const out: LaneMark[] = [];
  for (const m of live.data?.marks ?? []) {
    const o = presentOpacity(m, now, reduced);
    if (o > 0) out.push(laneMark(m, o));
  }
  for (const { mark, at } of live.gone.values()) {
    const o = Math.min(presentOpacity(mark, now, reduced), opacityAt(at, LEVEL_TIMING, now, reduced));
    if (o > 0) out.push(laneMark(mark, o));
  }
  return out;
}

// --- the strip and the tapes -------------------------------------------------------------------

/** The strip's entries of the live marks seen, one each, at the time each began. */
export function liveEntries(live: LiveState): StripEntry[] {
  return [...live.history.values()].map((m) => ({
    id: `live:${m.id}`,
    time: m.since,
    glyph: liveGlyph(m),
    title: liveTitle(m),
    price: m.price,
    evidence: liveWords(m),
    announce: false,
  }));
}

/** The day's entries and the live ones, newest first, at most `max` (entries of one time keep
 * their order: a defended level before its signs). */
export function mergeEntries(day: readonly StripEntry[], live: readonly StripEntry[], max: number): StripEntry[] {
  return [...day, ...live].sort((a, b) => ms(b.time) - ms(a.time)).slice(0, max);
}

/** `tape` with the live absorptions' (▣) and icebergs' (◇) prints. */
export function withLiveTape(tape: TapeShadow, live: LiveState): TapeShadow {
  if (live.history.size === 0) return tape;
  const absorbed = [...tape.absorbed];
  const icebergs = [...(tape.icebergs ?? [])];
  for (const m of live.history.values()) {
    const into = m.kind === "support" ? ("sell" as const) : ("buy" as const);
    const from = ms(m.since);
    const to = ms(m.time) + SECOND_MS;
    if (m.mark === "absorption") absorbed.push({ id: `live:${m.id}`, from, to, low: m.low, high: m.high, side: into });
    else if (m.mark === "iceberg") icebergs.push({ id: `live:${m.id}`, from, to, price: m.price, side: into });
  }
  return { ...tape, absorbed, icebergs };
}

// --- reading the message -----------------------------------------------------------------------

const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const numOrNull = (v: unknown) => v === null || num(v);
const KINDS = new Set(["iceberg", "absorption", "breakout area", "level test"]);

function isMark(m: unknown): m is ShadowLiveMark {
  if (typeof m !== "object" || m === null) return false;
  const r = m as Record<string, unknown>;
  return (
    typeof r.id === "string" &&
    typeof r.mark === "string" &&
    KINDS.has(r.mark) &&
    typeof r.time === "string" &&
    typeof r.since === "string" &&
    (r.kind === "support" || r.kind === "resistance") &&
    num(r.price) &&
    num(r.low) &&
    num(r.high) &&
    (r.direction === null || r.direction === "up" || r.direction === "down") &&
    ["refills", "tests", "volume", "absorbed", "ratio"].every((k) => numOrNull(r[k])) &&
    Array.isArray(r.sizes) &&
    r.sizes.every(num) &&
    Array.isArray(r.level_names) &&
    r.level_names.every((n) => typeof n === "string") &&
    typeof r.text === "string"
  );
}

/** True when `d` is a `shadow` message's data. */
export function isShadowLive(d: Record<string, unknown>): d is Record<string, unknown> & ShadowLiveData {
  return (
    typeof d.checked_at === "string" &&
    (d.second === null || typeof d.second === "string") &&
    numOrNull(d.flow_age) &&
    typeof d.enabled === "boolean" &&
    Array.isArray(d.marks) &&
    d.marks.every(isMark)
  );
}
