// The Cockpit's stamp bar (#371, design "A · The stamp bar", approved 2026-12-28): label a flow
// moment in under 2 s while watching the Overview. L arms the bar; 1–7 stamp the current second
// (the flow stream's server time) with a snapshot of what the Flow card and the DOM showed; U
// undoes within 10 s; N adds a one-line reason. Now and then, at a calm second, it asks "What is
// this?" (at most once every 15 min, dismissable, a setting turns it off): those answers are
// saved with `source: "ask"`, against selection bias.
//
// - Stored in the flow labels' day files (`POST /api/flow-labels`, through the manual desk's
//   guard with `ManualApi`); "I'd enter long / short" also makes a ★ case, server side, linked by
//   id. The coverage chip reads `GET /api/flow-labels/coverage` on load and after each write.
// - Labels only: nothing here sends, moves or cancels an order, and no order route is called.
// - The pure parts (keys, the flow's condition, the snapshot, the body, the ask's timing, the
//   words) are unit-tested; `StampBar` is the store, read with useSyncExternalStore.
import type {
  EntryGateData,
  FlowLabel,
  FlowLabelAnchor,
  FlowLabelCoverage,
  FlowLabelInput,
  FlowLabelKind,
  FlowLabelSession,
  FlowLabelSnapshot,
  FlowLabelSource,
  OpenTradeData,
  TradeSide,
} from "../schema";
import { meter } from "./aggression";
import { inBand, type FlowBand } from "./cockpitTape";
import type { FlowStore } from "./flow";
import { gateSide } from "./flowCard";
import { FLOW_LABELS_API, NOTE_MAX } from "./flowLabels";
import { ManualApi, type Fetcher } from "./manualDesk";
import { summarize, WINDOW_MS } from "./tape";
import { clock, ZONE_LABEL } from "./time";

export const COVERAGE_API = `${FLOW_LABELS_API}/coverage`;
/** Undo stays offered this long after a stamp (the handoff: 10 s). */
export const UNDO_MS = 10_000;
/** C10's flow limit: older than this, the stamp is saved marked stale. */
export const STALE_S = 1.5;
/** Older than this (or the stream lost), nothing is saved: the owner's decision 2. */
export const LOST_S = 10;
/** At most one "What is this?" every this long (the owner's decision 6). */
export const ASK_EVERY_MS = 15 * 60_000;
/** Once due, each calm second asks with this chance, so the ask lands at a random second. */
export const ASK_CHANCE = 1 / 60;
/** An unanswered ask goes away after this long (as if dismissed). */
export const ASK_OPEN_MS = 60_000;
/** The coverage target per session (the owner's decision 5). */
export const SESSION_TARGET = 30;
/** The DOM levels each side the snapshot sums. */
export const DOM_LEVELS = 10;
/** The DOM's activity is counted over this many seconds of the flow stream. */
export const DOM_ACTIVITY_S = 5;
/** The labels of this page the bar lists. */
export const RECENT_MAX = 20;

export interface StampKind {
  kind: FlowLabelKind;
  key: string;
  text: string;
  /** The button's title. */
  hint: string;
  /** The button's border colour (a Tailwind class). */
  tone: string;
}

/** The seven kinds, keys 1–7 (the owner's decision 1: a real turn holds 5 minutes). */
export const STAMP_KINDS: readonly StampKind[] = [
  { kind: "turn_up", key: "1", text: "Real turn ↑", hint: "A turn up that you expect to hold 5 minutes", tone: "border-up-text" },
  { kind: "turn_down", key: "2", text: "Real turn ↓", hint: "A turn down that you expect to hold 5 minutes", tone: "border-down-text" },
  { kind: "noise", key: "3", text: "Noise", hint: "Nothing to act on: a spike or chop", tone: "border-muted" },
  { kind: "would_enter_long", key: "4", text: "I'd enter long", hint: "You would buy here: also saves a ★ case (no order is sent)", tone: "border-info" },
  { kind: "would_enter_short", key: "5", text: "I'd enter short", hint: "You would sell here: also saves a ★ case (no order is sent)", tone: "border-info" },
  { kind: "would_exit", key: "6", text: "I'd exit", hint: "You would close the open position here (no order is sent)", tone: "border-warn" },
  { kind: "shakeout_trap", key: "7", text: "Shake-out / trap", hint: "A move made to shake traders out or trap them, then reversed", tone: "border-warn" },
];

export function stampKind(kind: FlowLabelKind): StampKind | undefined {
  return STAMP_KINDS.find((k) => k.kind === kind);
}

/** The four sessions in BRT (the owner's decision 5), as the server counts them. */
export const SESSIONS: readonly { session: FlowLabelSession; name: string; hours: string }[] = [
  { session: "asia", name: "Asia", hours: "21–05" },
  { session: "europe", name: "Europe", hours: "05–10" },
  { session: "us", name: "US", hours: "10–18" },
  { session: "late_us", name: "Late US", hours: "18–21" },
];

/** The session of a moment (UTC ms): Asia 00–08 UTC, Europe 08–13, US 13–21, late US 21–24. */
export function sessionOf(ms: number): FlowLabelSession {
  const hour = new Date(ms).getUTCHours();
  if (hour < 8) return "asia";
  if (hour < 13) return "europe";
  if (hour < 21) return "us";
  return "late_us";
}

// --- keys --------------------------------------------------------------------------------------

export type StampKey =
  | { action: "arm" }
  | { action: "undo" }
  | { action: "reason" }
  | { action: "dismiss" }
  | { action: "stamp"; kind: FlowLabelKind };

interface KeyLike {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  altKey: boolean;
  defaultPrevented?: boolean;
  target: EventTarget | null;
}

/** What a key does on the Cockpit, or null: keys typed in a field, with a modifier (Shift
 * aside), already handled, or in a dialog are left alone. */
export function stampKey(event: KeyLike): StampKey | null {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return null;
  const target = event.target as { tagName?: unknown; isContentEditable?: unknown; closest?: unknown } | null;
  if (target && typeof target.tagName === "string") {
    if (target.isContentEditable === true || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return null;
    if (typeof target.closest === "function" && (target.closest as (s: string) => Element | null).call(target, "dialog")) return null;
  }
  const found = STAMP_KINDS.find((k) => k.key === event.key);
  if (found) return { action: "stamp", kind: found.kind };
  switch (event.key) {
    case "l":
    case "L":
      return { action: "arm" };
    case "u":
    case "U":
      return { action: "undo" };
    case "n":
    case "N":
      return { action: "reason" };
    case "Escape":
      return { action: "dismiss" };
    default:
      return null;
  }
}

// --- the flow's condition and the snapshot ----------------------------------------------------

export type FlowCondition = "live" | "stale" | "lost";

/** live: the flow at most 1.5 s old; stale: 1.5–10 s (saved marked stale); lost: older, unknown, or
 * the stream lost (nothing saved). */
export function flowCondition(ageS: number | null, streamLost: boolean): FlowCondition {
  if (streamLost || ageS === null || !Number.isFinite(ageS) || ageS > LOST_S) return "lost";
  return ageS > STALE_S ? "stale" : "live";
}

export interface SnapshotInputs {
  flow: FlowStore;
  /** The aggression meter's lower filter and half-life, as the Flow card shows it. */
  minBtc: number;
  halfLife: number;
  bigMin: number;
  /** The flow tape's band (min <= size < max BTC). */
  band: FlowBand;
  gate: EntryGateData | null;
  flowAgeS: number | null;
}

const finite = (v: number | null | undefined): number | null => (v !== null && v !== undefined && Number.isFinite(v) ? v : null);

function top(levels: readonly [number, number][], bids: boolean): [number, number][] {
  return [...levels].sort((a, b) => (bids ? b[0] - a[0] : a[0] - b[0])).slice(0, DOM_LEVELS);
}

const sum = (levels: readonly [number, number][]) => levels.reduce((total, [, btc]) => total + btc, 0);

/** The flow tape over the last 5 min: the orders in the band (aggregated, blocks left out). */
function bandSummary(f: FlowStore, band: FlowBand): { buy: number; sell: number } {
  let buy = 0;
  let sell = 0;
  for (const p of f.prints) {
    if (p.at < f.serverNow - WINDOW_MS) break;
    if (p.block || !inBand(p.btc, band)) continue;
    if (p.side === "buy") buy += p.btc;
    else sell += p.btc;
  }
  return { buy, sell };
}

/** What the Flow card and the DOM show now. Anything the page does not have is null, never 0:
 * no flow message yet, no book, no gate read. */
export function snapshotOf(s: SnapshotInputs): FlowLabelSnapshot {
  const f = s.flow;
  const none: FlowLabelSnapshot = {
    price: null,
    flow_age_s: finite(s.flowAgeS),
    aggression_buy_btc: null,
    aggression_sell_btc: null,
    gate_min_ratio: null,
    gate_side: null,
    big_min_btc: null,
    big_buy_btc: null,
    big_sell_btc: null,
    big_net_btc: null,
    flow_tape_min_btc: null,
    flow_tape_max_btc: null,
    flow_tape_buy_btc: null,
    flow_tape_sell_btc: null,
    flow_tape_net_btc: null,
    dom_bid_btc: null,
    dom_ask_btc: null,
    dom_imbalance: null,
    dom_added_per_s: null,
    dom_pulled_per_s: null,
    spread: null,
  };
  if (!f.connected) return none;
  const m = meter(f.prints, s.minBtc, s.halfLife, f.serverNow);
  const gm = s.gate ? meter(f.prints, 0, s.gate.half_life_s, f.serverNow) : null;
  const big = summarize(f.prints, s.bigMin, f.serverNow, true);
  const tape = bandSummary(f, s.band);
  const out: FlowLabelSnapshot = {
    ...none,
    price: finite(f.lastFill?.price),
    aggression_buy_btc: finite(m.buy),
    aggression_sell_btc: finite(m.sell),
    gate_min_ratio: s.gate ? finite(s.gate.min_ratio) : null,
    gate_side: s.gate && gm ? gateSide(gm, s.gate.min_ratio) : null,
    big_min_btc: finite(s.bigMin),
    big_buy_btc: finite(big.buy),
    big_sell_btc: finite(big.sell),
    big_net_btc: finite(big.net),
    flow_tape_min_btc: finite(s.band.min),
    flow_tape_max_btc: finite(s.band.max),
    flow_tape_buy_btc: finite(tape.buy),
    flow_tape_sell_btc: finite(tape.sell),
    flow_tape_net_btc: finite(tape.buy - tape.sell),
  };
  if (f.hasBook && f.bids.size > 0 && f.asks.size > 0) {
    const bids = top(f.levels("bid"), true);
    const asks = top(f.levels("ask"), false);
    const bid = sum(bids);
    const ask = sum(asks);
    const best = { bid: f.bestBid(), ask: f.bestAsk() };
    out.dom_bid_btc = bid;
    out.dom_ask_btc = ask;
    out.dom_imbalance = bid + ask > 0 ? (bid - ask) / (bid + ask) : null;
    out.spread = best.bid !== null && best.ask !== null ? best.ask - best.bid : null;
    // the DOM's activity: levels added / pulled within the top 10 each side, per second, last 5 s
    const low = bids.at(-1)?.[0] ?? -Infinity;
    const high = asks.at(-1)?.[0] ?? Infinity;
    const recent = f.flags.filter((x) => f.serverNow - x.at < DOM_ACTIVITY_S * 1000 && x.price >= low && x.price <= high);
    out.dom_added_per_s = recent.filter((x) => x.kind === "added").length / DOM_ACTIVITY_S;
    out.dom_pulled_per_s = recent.filter((x) => x.kind === "pulled").length / DOM_ACTIVITY_S;
  }
  return out;
}

/** The open bot trade a stamp attaches to (the owner's decision 3): one with a position (building
 * or open), with a trade number; null when flat or only watching. */
export function attachedTrade(open: OpenTradeData | null | undefined): { trade: string; direction: TradeSide } | null {
  if (!open || open.status === "watching" || !/^\d{1,20}$/.test(open.trade_id)) return null;
  return { trade: open.trade_id, direction: open.side };
}

export interface StampContext {
  /** The flow stream's server time of the stamped second (ms), 0 before the first message. */
  serverMs: number;
  condition: FlowCondition;
  snapshot: FlowLabelSnapshot;
  trade: { trade: string; direction: TradeSide } | null;
  anchor?: FlowLabelAnchor | null;
}

/** The POST body of a stamp, or null when the flow is lost (nothing is saved). */
export function stampBody(ctx: StampContext, kind: FlowLabelKind, source: FlowLabelSource = "live"): FlowLabelInput | null {
  if (ctx.condition === "lost" || !(ctx.serverMs > 0)) return null;
  return {
    id: null,
    trade: ctx.trade?.trade ?? null,
    direction: ctx.trade?.direction ?? null,
    t: new Date(ctx.serverMs).toISOString(),
    label: kind,
    note: "",
    source,
    judged: "live",
    anchor: ctx.anchor ?? null,
    snapshot: ctx.snapshot,
    stale: ctx.condition === "stale",
  };
}

/** The same label with its reason: the edit body (`id`, the note; the rest as saved). */
export function reasonBody(label: FlowLabel, note: string): FlowLabelInput {
  return {
    id: label.id,
    trade: label.trade,
    direction: label.direction,
    t: label.t,
    label: label.label,
    note: note.trim().slice(0, NOTE_MAX),
    source: label.source,
    judged: label.judged,
    anchor: label.anchor,
    snapshot: label.snapshot,
    stale: label.stale,
  };
}

// --- the random ask ---------------------------------------------------------------------------

export interface AskState {
  /** The page's monotonic clock (ms). */
  now: number;
  /** When the last ask showed (or the page started): at most one every 15 min. */
  lastAskAt: number;
  enabled: boolean;
  armed: boolean;
  /** An ask already shows. */
  asking: boolean;
  /** The flow is live and calm: the entries' gate is read and not met. */
  calm: boolean;
}

/** Whether to ask now: on, the bar not armed, nothing asking, 15 min since the last, a calm
 * second, and the dice (`rand` in [0, 1)) say so. */
export function askDue(s: AskState, rand: number): boolean {
  if (!s.enabled || s.armed || s.asking || !s.calm) return false;
  if (s.now - s.lastAskAt < ASK_EVERY_MS) return false;
  return rand < ASK_CHANCE;
}

/** A calm second: the flow live, the gate read and met by neither side. */
export function isCalm(condition: FlowCondition, snapshot: FlowLabelSnapshot): boolean {
  return condition === "live" && snapshot.gate_min_ratio !== null && snapshot.gate_side === null && snapshot.aggression_buy_btc !== null;
}

// --- the settings, on this device ---------------------------------------------------------------

export const STAMP_SETTINGS_KEY = "adl.monitor.stampBar.v1";

export interface StampSettings {
  /** The random "What is this?" ask (the owner's decision 6: on). */
  ask: boolean;
}

export const DEFAULT_STAMP_SETTINGS: StampSettings = { ask: true };

export function loadStampSettings(storage: Pick<Storage, "getItem"> | undefined): StampSettings {
  const out = { ...DEFAULT_STAMP_SETTINGS };
  let saved: unknown;
  try {
    saved = JSON.parse(storage?.getItem(STAMP_SETTINGS_KEY) ?? "null");
  } catch {
    return out;
  }
  if (typeof saved === "object" && saved !== null && typeof (saved as Record<string, unknown>).ask === "boolean") {
    out.ask = (saved as { ask: boolean }).ask;
  }
  return out;
}

export function saveStampSettings(storage: Pick<Storage, "setItem"> | undefined, s: StampSettings): void {
  try {
    storage?.setItem(STAMP_SETTINGS_KEY, JSON.stringify(s));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}

// --- the words ----------------------------------------------------------------------------------

const price = (v: number | null) => (v === null ? null : v.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }));

/** "Real turn ↑ saved · 10:59:30 BRT · 98,620.0 · gate met buy · marked stale · trade #5994544 · ★ case". */
export function savedText(label: FlowLabel): string {
  const parts = [`${stampKind(label.label)?.text ?? label.label} saved`, `${clock(label.t)} ${ZONE_LABEL}`];
  const p = price(label.snapshot?.price ?? null);
  if (p) parts.push(p);
  if (label.snapshot?.gate_min_ratio != null) parts.push(label.snapshot.gate_side ? `gate met ${label.snapshot.gate_side}` : "gate not met");
  if (label.stale) parts.push("marked stale");
  if (label.trade) parts.push(`trade #${label.trade}`);
  if (label.case) parts.push("★ case");
  if (label.source === "ask") parts.push("answer to the ask");
  if (label.note) parts.push(`“${label.note}”`);
  return parts.join(" · ");
}

/** "Asia 12 · Europe 5 · US 3 · Late US 0 · of ~30", or the reason there is none. */
export function coverageChip(c: FlowLabelCoverage | null): string {
  if (!c) return "—";
  return `${SESSIONS.map((s) => `${s.name} ${sessionCount(c, s.session)}`).join(" · ")} · of ~${SESSION_TARGET}`;
}

export function sessionCount(c: FlowLabelCoverage, session: FlowLabelSession): number {
  return c.sessions.find((s) => s.session === session)?.count ?? 0;
}

/** The share of Noise in the labels, % (the model needs plain moments too: target ≥ 25 %). */
export function noisePct(c: FlowLabelCoverage): number | null {
  if (c.total === 0) return null;
  const noise = c.kinds.find((k) => k.label === "noise")?.count ?? 0;
  return Math.round((noise / c.total) * 100);
}

/** The coverage's shape, checked before the chip reads it (an older monitor has no route). */
export function isCoverage(value: unknown): value is FlowLabelCoverage {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.total === "number" && typeof v.live === "number" && Array.isArray(v.sessions) && Array.isArray(v.kinds);
}

/** A failed write in words. */
export function failText(what: string, http: number, detail: string | null): string {
  if (http === 0) return `${what}: the monitor did not answer${detail ? ` (${detail})` : ""}.`;
  if (http === 403) return `${what}: refused by the monitor (${detail ?? "no session"}); reload the page.`;
  return `${what} (${http}${detail ? `: ${detail}` : ""}).`;
}

// --- the store ------------------------------------------------------------------------------------

export interface Toast {
  label: FlowLabel;
  /** When it was saved (the page's monotonic clock, ms): Undo for 10 s. */
  at: number;
}

export interface Ask {
  /** The context at the second the ask showed: its answer labels that second. */
  ctx: StampContext;
  at: number;
}

export interface StampSnapshot {
  armed: boolean;
  busy: boolean;
  toast: Toast | null;
  reasonOpen: boolean;
  /** The last failure or refusal in words, or null. */
  status: string | null;
  /** This page's labels, newest first. */
  recent: readonly FlowLabel[];
  coverage: FlowLabelCoverage | null;
  ask: Ask | null;
  /** When the last ask showed, or the page started (null until the first check). */
  lastAskAt: number | null;
  settings: StampSettings;
}

type Listener = () => void;

/** The bar's state. Its writes go to `/api/flow-labels` only: never an order route. */
export class StampBar {
  snap: StampSnapshot;
  private readonly listeners = new Set<Listener>();
  private readonly api: ManualApi;

  constructor(
    private readonly fetcher: Fetcher = (input, init) => fetch(input, init),
    private readonly storage: Pick<Storage, "getItem" | "setItem"> | undefined = undefined,
    /** The page's start (monotonic ms) for the first ask's 15 min; null: the first check's time. */
    startedAt: number | null = null,
    /** Told when a label with a ★ case was saved or undone, so the charts reload the cases. */
    private readonly onCase: () => void = () => {},
  ) {
    this.api = new ManualApi(fetcher);
    this.snap = {
      armed: false,
      busy: false,
      toast: null,
      reasonOpen: false,
      status: null,
      recent: [],
      coverage: null,
      ask: null,
      lastAskAt: startedAt,
      settings: loadStampSettings(storage),
    };
  }

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  async loadCoverage(signal?: AbortSignal): Promise<void> {
    try {
      const response = await this.fetcher(COVERAGE_API, { signal });
      if (!response.ok) throw new Error(`GET ${COVERAGE_API}: ${response.status}`);
      const body = (await response.json()) as unknown;
      if (!isCoverage(body)) throw new Error(`GET ${COVERAGE_API}: not a coverage`);
      this.set({ coverage: body });
    } catch (error: unknown) {
      if (signal?.aborted) return;
      console.warn(error);
    }
  }

  toggle(): void {
    this.set({ armed: !this.snap.armed, reasonOpen: false });
  }

  setAsk(on: boolean): void {
    const settings = { ...this.snap.settings, ask: on };
    saveStampSettings(this.storage, settings);
    this.set({ settings, ask: on ? this.snap.ask : null });
  }

  /** Stamps the second of `ctx` (keys 1–7, or an answer to the ask); the saved label, or null. */
  async stamp(kind: FlowLabelKind, ctx: StampContext, now: number, source: FlowLabelSource = "live"): Promise<FlowLabel | null> {
    if (this.snap.busy) return null;
    const body = stampBody(ctx, kind, source);
    if (!body) {
      this.set({ status: "Not saved: the flow stream is lost (C10). A label needs the flow of its second." });
      return null;
    }
    this.set({ busy: true, status: null, reasonOpen: false });
    const answer = await this.api.request("POST", FLOW_LABELS_API, body);
    const saved = answer.http === 200 ? (answer.json as FlowLabel) : null;
    if (!saved) {
      this.set({ busy: false, status: failText("Not saved", answer.http, answer.detail) });
      return null;
    }
    this.set({ busy: false, toast: { label: saved, at: now }, recent: [saved, ...this.snap.recent].slice(0, RECENT_MAX) });
    if (saved.case) this.onCase();
    void this.loadCoverage();
    return saved;
  }

  /** Shows "What is this?" when it is due (the page calls this about once a second). */
  maybeAsk(state: Omit<AskState, "lastAskAt" | "enabled" | "armed" | "asking">, ctx: StampContext, rand: number): void {
    const s = this.snap;
    if (s.lastAskAt === null) {
      this.set({ lastAskAt: state.now }); // the first 15 min start now
      return;
    }
    if (s.ask && state.now - s.ask.at >= ASK_OPEN_MS) {
      this.set({ ask: null }); // unanswered: it goes away
      return;
    }
    const due = askDue({ ...state, lastAskAt: s.lastAskAt, enabled: s.settings.ask, armed: s.armed, asking: s.ask !== null }, rand);
    if (due) this.set({ ask: { ctx, at: state.now }, lastAskAt: state.now });
  }

  async answer(kind: FlowLabelKind, now: number): Promise<FlowLabel | null> {
    const ask = this.snap.ask;
    if (!ask) return null;
    this.set({ ask: null });
    return this.stamp(kind, ask.ctx, now, "ask");
  }

  dismissAsk(): void {
    this.set({ ask: null });
  }

  canUndo(now: number): boolean {
    const t = this.snap.toast;
    return t !== null && now - t.at < UNDO_MS;
  }

  /** Undo (U, 10 s): deletes the label (and its ★ case, server side). */
  async undo(now: number): Promise<boolean> {
    const toast = this.snap.toast;
    if (!toast || !this.canUndo(now)) return false;
    return this.remove(toast.label.id);
  }

  async remove(id: string): Promise<boolean> {
    if (this.snap.busy) return false;
    const label = this.snap.recent.find((x) => x.id === id);
    this.set({ busy: true });
    const answer = await this.api.request("DELETE", `${FLOW_LABELS_API}/${encodeURIComponent(id)}`);
    const ok = answer.http === 204 || answer.http === 404; // 404: already gone
    if (!ok) {
      this.set({ busy: false, status: failText("Not deleted", answer.http, answer.detail) });
      return false;
    }
    const toast = this.snap.toast?.label.id === id ? null : this.snap.toast;
    this.set({ busy: false, toast, reasonOpen: toast ? this.snap.reasonOpen : false, recent: this.snap.recent.filter((x) => x.id !== id), status: null });
    if (label?.case) this.onCase();
    void this.loadCoverage();
    return true;
  }

  openReason(): void {
    if (this.snap.toast) this.set({ reasonOpen: true });
  }

  closeReason(): void {
    this.set({ reasonOpen: false });
  }

  /** N: the last stamp's one-line reason. */
  async saveReason(note: string): Promise<boolean> {
    const toast = this.snap.toast;
    if (!toast || this.snap.busy) return false;
    this.set({ busy: true });
    const answer = await this.api.request("POST", FLOW_LABELS_API, reasonBody(toast.label, note));
    const saved = answer.http === 200 ? (answer.json as FlowLabel) : null;
    if (!saved) {
      this.set({ busy: false, status: failText("Reason not saved", answer.http, answer.detail) });
      return false;
    }
    this.set({
      busy: false,
      reasonOpen: false,
      toast: { ...toast, label: saved },
      recent: this.snap.recent.map((x) => (x.id === saved.id ? saved : x)),
    });
    return true;
  }

  private set(change: Partial<StampSnapshot>): void {
    this.snap = { ...this.snap, ...change };
    for (const listener of this.listeners) listener();
  }
}
