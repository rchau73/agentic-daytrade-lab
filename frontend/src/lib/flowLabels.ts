// The owner's flow labels (#326): while a trade plays back, L labels the moment (flow for the
// trade, turning against, absorption against, a spike only, turning in favour, other) with a short
// note. They are the reference the bot's flow state (#325) is trained on and judged against.
//
// - The API (`/api/flow-labels`): GET the trade's labels for the review's window once; POST saves
//   one (with an `id`, changes its label and note); DELETE removes one. The writes go through the
//   manual desk's guard (the session token and the page's Origin), with `ManualApi.request`.
// - One store per reviewed trade (`FlowLabels`), read with useSyncExternalStore: the labels, the
//   form (new or editing), what is being saved and the last error.
// - The pure parts (the body, the flags, the log lines, upsert / remove) are unit-tested.
import type { FlowLabel, FlowLabelInput, FlowLabelKind, FlowLabelList, TradeReview } from "../schema";
import { ManualApi, type Fetcher } from "./manualDesk";
import { toTime } from "./messages";
import { clock, ZONE_LABEL } from "./time";

export const FLOW_LABELS_API = "/api/flow-labels";
/** The longest note (as the server's `FLOW_LABEL_NOTE_MAX`). */
export const NOTE_MAX = 200;

/** The six labels, in the form's order: the words the form shows and the flag's short text. */
export const FLOW_LABEL_KINDS: readonly { kind: FlowLabelKind; text: string; flag: string }[] = [
  { kind: "flow_for", text: "Flow for the trade", flag: "For" },
  { kind: "turning_against", text: "Flow turning against: should exit", flag: "Exit" },
  { kind: "absorption_against", text: "Absorption against", flag: "Absorb" },
  { kind: "spike_hold", text: "Spike only: hold", flag: "Spike" },
  { kind: "turning_in_favour", text: "Flow turning in favour: should add", flag: "Add" },
  { kind: "other", text: "Other", flag: "Other" },
];

/** #371: the stamp bar's seven market kinds (keys 1–7), as a trade's review shows them. */
const MARKET_KIND_WORDS: readonly { kind: FlowLabelKind; text: string; flag: string }[] = [
  { kind: "turn_up", text: "Real turn ↑", flag: "Turn ↑" },
  { kind: "turn_down", text: "Real turn ↓", flag: "Turn ↓" },
  { kind: "noise", text: "Noise", flag: "Noise" },
  { kind: "would_enter_long", text: "I'd enter long", flag: "Long" },
  { kind: "would_enter_short", text: "I'd enter short", flag: "Short" },
  { kind: "would_exit", text: "I'd exit", flag: "Exit?" },
  { kind: "shakeout_trap", text: "Shake-out / trap", flag: "Trap" },
];

function words(kind: FlowLabelKind) {
  return FLOW_LABEL_KINDS.find((k) => k.kind === kind) ?? MARKET_KIND_WORDS.find((k) => k.kind === kind);
}

export function kindText(kind: FlowLabelKind): string {
  return words(kind)?.text ?? kind;
}

export function flagText(kind: FlowLabelKind): string {
  return `⚑ ${words(kind)?.flag ?? kind}`;
}

/** Why the trade cannot be labelled, or null: a label records the trade's direction. */
export function cannotLabel(review: TradeReview): string | null {
  if (review.side === null) return "the trade's direction is unknown";
  return null;
}

/** The POST body: the trade, its direction, the playback time `t` (UTC seconds → ISO) and the
 * label; with `id`, the label edited (its time stays the saved one). The note is trimmed. */
export function labelBody(
  review: TradeReview,
  t: number,
  kind: FlowLabelKind,
  note: string,
  id: string | null = null,
): FlowLabelInput | null {
  if (review.side === null || !Number.isFinite(t)) return null;
  return {
    id,
    trade: review.trade_id,
    direction: review.side,
    t: new Date(t * 1000).toISOString(),
    label: kind,
    note: note.trim().slice(0, NOTE_MAX),
    source: "review",
    judged: "hindsight",
    anchor: null,
    snapshot: null,
    stale: false,
  };
}

/** The labels with `label` in (replacing the one with its id), oldest `t` first. */
export function upsert(labels: readonly FlowLabel[], label: FlowLabel): FlowLabel[] {
  return sortLabels([...labels.filter((x) => x.id !== label.id), label]);
}

export function withoutLabel(labels: readonly FlowLabel[], id: string): FlowLabel[] {
  return labels.filter((x) => x.id !== id);
}

export function sortLabels(labels: readonly FlowLabel[]): FlowLabel[] {
  return [...labels].sort((a, b) => toTime(a.t) - toTime(b.t) || a.created_at.localeCompare(b.created_at));
}

/** A flag on a chart's time axis: at the label's exact time (UTC seconds), its short text. */
export interface FlowFlag {
  id: string;
  time: number;
  text: string;
}

export function flowFlags(labels: readonly FlowLabel[]): FlowFlag[] {
  return labels.map((x) => ({ id: x.id, time: toTime(x.t), text: flagText(x.label) }));
}

/** "06:22:33 ⚑ Absorption against: sellers hit, price up", for the event log and a screen reader. */
export function labelLine(label: FlowLabel): string {
  return `${clock(label.t)} ⚑ ${kindText(label.label)}${label.note ? `: ${label.note}` : ""}`;
}

/** The status line after a save or a delete, or a failure in words. */
export function answerText(action: "saved" | "deleted", http: number, detail: string | null): string {
  if (http >= 200 && http < 300) return `Flow label ${action}.`;
  if (http === 0) return `Not ${action}: the monitor did not answer${detail ? ` (${detail})` : ""}.`;
  if (http === 403) return `Not ${action}: refused by the monitor (${detail ?? "no session"}); reload the page.`;
  return `Not ${action} (${http}${detail ? `: ${detail}` : ""}).`;
}

/** The form: a new label at the playback time, or one being edited. */
export interface LabelForm {
  id: string | null;
  t: number;
  kind: FlowLabelKind;
  note: string;
}

export interface FlowLabelsSnapshot {
  labels: readonly FlowLabel[];
  /** Read once for the review; false while loading or when it failed. */
  loaded: boolean;
  writable: boolean;
  form: LabelForm | null;
  busy: boolean;
  /** The last save, delete or load in words ("Flow label saved."), or null. */
  status: string | null;
}

type Listener = () => void;

/** One reviewed trade's labels. Nothing here places an order: the endpoint never does either. */
export class FlowLabels {
  snap: FlowLabelsSnapshot = { labels: [], loaded: false, writable: true, form: null, busy: false, status: null };
  private readonly listeners = new Set<Listener>();
  private readonly api: ManualApi;

  constructor(
    readonly review: TradeReview,
    readonly window: { from: number; to: number },
    private readonly fetcher: Fetcher = (input, init) => fetch(input, init),
  ) {
    this.api = new ManualApi(fetcher);
  }

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** GET the trade's labels in the review's window (the server reads only those days). */
  async load(signal?: AbortSignal): Promise<void> {
    const params = new URLSearchParams({
      trade: this.review.trade_id,
      from: new Date(this.window.from * 1000).toISOString(),
      to: new Date(this.window.to * 1000).toISOString(),
    });
    try {
      const response = await this.fetcher(`${FLOW_LABELS_API}?${params.toString()}`, { signal });
      if (!response.ok) throw new Error(`GET ${FLOW_LABELS_API}: ${response.status}`);
      const list = (await response.json()) as FlowLabelList;
      this.set({ labels: sortLabels(list.labels), loaded: true, writable: list.writable });
    } catch (error: unknown) {
      if (signal?.aborted) return;
      console.warn(error);
      this.set({ status: `Could not read the flow labels (${error instanceof Error ? error.message : String(error)}).` });
    }
  }

  /** Opens the form for a new label at `t` (key L). */
  open(t: number): void {
    this.set({ form: { id: null, t, kind: "flow_for", note: "" }, status: null });
  }

  edit(id: string): void {
    const label = this.snap.labels.find((x) => x.id === id);
    if (label) this.set({ form: { id, t: toTime(label.t), kind: label.label, note: label.note }, status: null });
  }

  change(form: Partial<Omit<LabelForm, "id" | "t">>): void {
    if (this.snap.form) this.set({ form: { ...this.snap.form, ...form } });
  }

  close(): void {
    this.set({ form: null });
  }

  /** Saves the form; true when saved (the form closes, the flag appears). */
  async save(): Promise<boolean> {
    const form = this.snap.form;
    if (!form || this.snap.busy) return false;
    const body = labelBody(this.review, form.t, form.kind, form.note, form.id);
    if (!body) {
      this.set({ status: `Not saved: ${cannotLabel(this.review) ?? "no playback time"}.` });
      return false;
    }
    this.set({ busy: true });
    const answer = await this.api.request("POST", FLOW_LABELS_API, body);
    const saved = answer.http === 200 ? (answer.json as FlowLabel) : null;
    if (saved) this.set({ labels: upsert(this.snap.labels, saved), form: null, busy: false, status: answerText("saved", 200, null) });
    else this.set({ busy: false, status: answerText("saved", answer.http, answer.detail) });
    return saved !== null;
  }

  async remove(id: string): Promise<boolean> {
    if (this.snap.busy) return false;
    this.set({ busy: true });
    const answer = await this.api.request("DELETE", `${FLOW_LABELS_API}/${encodeURIComponent(id)}`);
    const ok = answer.http === 204 || answer.http === 404; // 404: already gone
    const form = this.snap.form?.id === id ? null : this.snap.form;
    if (ok) this.set({ labels: withoutLabel(this.snap.labels, id), form, busy: false, status: answerText("deleted", 204, null) });
    else this.set({ busy: false, status: answerText("deleted", answer.http, answer.detail) });
    return ok;
  }

  private set(change: Partial<FlowLabelsSnapshot>): void {
    this.snap = { ...this.snap, ...change };
    for (const listener of this.listeners) listener();
  }
}

/** "Flow labels (BRT)", the log's heading. */
export const LOG_TITLE = `Your flow labels (${ZONE_LABEL})`;
