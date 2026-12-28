// The manual desk on the page (#270): the API client for #269's POSTs, and one store the two
// charts, the toolbar, the panels, the toasts and the Auto switch share (the armed button, the
// moves in flight, the toasts). Read with useSyncExternalStore, as the other stores.
//
// Every POST under /api/manual/ and /api/bot/ carries `X-ADL-Token` (from GET
// /api/manual/session, one per page load) and the browser's own `Origin`; a 403 asks for a new
// token once and tries again. The answer is the bot's `ManualResult`: 200 done, 409 refused or
// expired, 502 the exchange failed, 202 no answer within 2 s (the state will tell).
//
// Taking over a bot trade (PRD E9): `takeOver` sends the owner's reason with it; after a move, a
// cancel or Flatten on a taken-over trade the desk asks for an optional reason (`ask`), sent
// after the change (`giveReason`) or dropped (`skipReason`): it never holds the action back.
import type { ManualResult, ManualSession, ManualStateData, TakeoverChange, TakeoverReason, TradeSide } from "../schema";
import type { ReasonAsk } from "./takeover";
import {
  answerToast,
  fillToasts,
  onTick,
  priceText,
  reconcileMoves,
  settleMove,
  startMove,
  entryKind,
  kindWord,
  type Answer,
  type Moves,
  type ToastText,
} from "./manual";

export const SESSION_API = "/api/manual/session";
export const TOKEN_HEADER = "X-ADL-Token";
/** A toast stays this long. */
export const TOAST_MS = 6000;
/** At most this many toasts at once (the oldest go first). */
export const MAX_TOASTS = 5;

export type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;

/** A guarded request's answer: its status (0: no answer), its JSON body and the `detail` words. */
export interface GuardedAnswer {
  http: number;
  json: unknown;
  detail: string | null;
}

export class ManualApi {
  private token: Promise<string> | null = null;

  constructor(private readonly fetcher: Fetcher = (input, init) => fetch(input, init)) {}

  private session(): Promise<string> {
    this.token ??= this.fetcher(SESSION_API)
      .then(async (response) => {
        if (!response.ok) throw new Error(`GET ${SESSION_API}: ${response.status}`);
        return ((await response.json()) as ManualSession).token;
      })
      .catch((error: unknown) => {
        this.token = null;
        throw error;
      });
    return this.token;
  }

  /** `method` `path` with the session's token (#326: the flow labels' writes reuse it); never
   * throws: a network failure is http 0, with the error's words in `detail`. A 403 asks for a new
   * token once and tries again (a monitor restart forgets the tokens). */
  async request(method: string, path: string, body?: object, retry = true): Promise<GuardedAnswer> {
    let response: Response;
    try {
      const token = await this.session();
      response = await this.fetcher(path, {
        method,
        headers: { "Content-Type": "application/json", [TOKEN_HEADER]: token },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error: unknown) {
      return { http: 0, json: null, detail: error instanceof Error ? error.message : String(error) };
    }
    if (response.status === 403 && retry) {
      this.token = null;
      return this.request(method, path, body, false);
    }
    const json = (await response.json().catch(() => null)) as unknown;
    const raw = json && typeof json === "object" && "detail" in json ? json.detail : null;
    return { http: response.status, json, detail: typeof raw === "string" ? raw : null };
  }

  /** POST `body` to `path` with the session's token; never throws: a network failure is http 0. */
  async post(path: string, body?: object): Promise<Answer> {
    const answer = await this.request("POST", path, body);
    const json = answer.json as Partial<ManualResult> | null;
    const result = json && typeof json.status === "string" && typeof json.id === "string" ? (json as ManualResult) : null;
    return { http: answer.http, result, detail: answer.detail };
  }

  order(side: TradeSide, price: number | null, market: boolean): Promise<Answer> {
    return this.post("/api/manual/order", { side, price, market });
  }

  move(order: string, price: number): Promise<Answer> {
    return this.post("/api/manual/move", { order, price });
  }

  cancel(order: string): Promise<Answer> {
    return this.post("/api/manual/cancel", { order });
  }

  flatten(): Promise<Answer> {
    return this.post("/api/manual/flatten");
  }

  auto(on: boolean): Promise<Answer> {
    return this.post("/api/bot/auto", { on });
  }

  takeOver(reason: TakeoverReason, note: string | null): Promise<Answer> {
    return this.post("/api/bot/take-over", { reason, note });
  }

  reason(change: TakeoverChange, order: string | null, reason: TakeoverReason, note: string | null): Promise<Answer> {
    return this.post("/api/bot/take-over/reason", { change, order, reason, note });
  }
}

export interface Toast extends ToastText {
  id: number;
}

export interface DeskSnapshot {
  /** The Buy or Sell button armed the next click on the chart; Esc disarms. */
  armed: TradeSide | null;
  moves: Moves;
  /** Entries whose cancel the bot confirmed: hidden with their bracket until the state drops them. */
  cancelled: ReadonlySet<string>;
  /** The POSTs in flight, by kind ("order", "flatten", "auto"...). */
  busy: ReadonlySet<string>;
  toasts: readonly Toast[];
  /** A change just made to a taken-over trade: its optional reason may follow (PRD E9). */
  ask: ReasonAsk | null;
  revision: number;
}

export interface DeskClock {
  now: () => number;
  setTimeout: (fn: () => void, ms: number) => unknown;
}

const realClock: DeskClock = {
  now: () => performance.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
};

type Listener = () => void;

export class ManualDesk {
  private snap: DeskSnapshot = {
    armed: null,
    moves: new Map(),
    cancelled: new Set(),
    busy: new Set(),
    toasts: [],
    ask: null,
    revision: 0,
  };
  private listeners = new Set<Listener>();
  private state: ManualStateData | null = null;
  private nextToast = 1;

  constructor(
    private readonly api: ManualApi = new ManualApi(),
    private readonly clock: DeskClock = realClock,
  ) {}

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  snapshot = (): DeskSnapshot => this.snap;

  private set(change: Partial<Omit<DeskSnapshot, "revision">>): void {
    this.snap = { ...this.snap, ...change, revision: this.snap.revision + 1 };
    for (const listener of this.listeners) listener();
  }

  /** A new `manual_state`: moves confirmed or gone are dropped, fills become toasts. */
  sync(state: ManualStateData | null): void {
    if (state === this.state) return;
    const prev = this.state;
    this.state = state;
    const orders = state?.orders ?? [];
    const moves = reconcileMoves(this.snap.moves, orders, this.clock.now());
    const labels = new Set(orders.map((o) => o.entry_label));
    const cancelled = new Set([...this.snap.cancelled].filter((label) => labels.has(label)));
    this.set({ moves, cancelled });
    for (const toast of fillToasts(prev, state)) this.toast(toast);
  }

  toast(text: ToastText): void {
    const toast = { ...text, id: this.nextToast++ };
    this.set({ toasts: [...this.snap.toasts, toast].slice(-MAX_TOASTS) });
    this.clock.setTimeout(() => this.dismiss(toast.id), TOAST_MS);
  }

  dismiss(id: number): void {
    if (!this.snap.toasts.some((t) => t.id === id)) return;
    this.set({ toasts: this.snap.toasts.filter((t) => t.id !== id) });
  }

  arm(side: TradeSide | null): void {
    if (side === this.snap.armed) return;
    this.set({ armed: side });
  }

  private async run(kind: string, what: string, send: () => Promise<Answer>): Promise<Answer> {
    this.set({ busy: new Set([...this.snap.busy, kind]) });
    const answer = await send();
    const busy = new Set(this.snap.busy);
    busy.delete(kind);
    this.set({ busy });
    this.toast(answerToast(what, answer));
    return answer;
  }

  /** One slice: at `price` (its type from the last price), or at market. A click spends the
   * armed button. */
  order(side: TradeSide, price: number | null, market = false): Promise<Answer> {
    this.arm(null);
    const last = this.state?.last_price ?? null;
    const at = price === null ? null : onTick(price);
    const what =
      market || at === null
        ? `${side === "buy" ? "Buy" : "Sell"} at market · 1 slice`
        : `${capital(last === null ? side : kindWord(side, entryKind(side, at, last)))} ${priceText(at)} · 1 slice`;
    return this.run("order", what, () => this.api.order(side, market ? null : at, market));
  }

  /** The drag-to-move contract: the line shows "pending" at `to` until the bot answers; refused,
   * it goes back to `from` with the reason. */
  async move(label: string, from: number, to: number): Promise<Answer> {
    const price = onTick(to);
    this.set({ moves: startMove(this.snap.moves, label, from, price, this.clock.now()) });
    const answer = await this.run(`move:${label}`, `Move ${describe(this.state, label)} to ${priceText(price)}`, () =>
      this.api.move(label, price),
    );
    const settled = settleMove(this.snap.moves, label, answer, this.clock.now());
    // the state may have shown the new price before the answer came
    this.set({ moves: reconcileMoves(settled, this.state?.orders ?? [], this.clock.now()) });
    this.askWhy(answer, "move", label, `Moved ${describe(this.state, label)} to ${priceText(price)}`);
    return answer;
  }

  /** The X on a pending entry: the entry and its bracket go. */
  async cancel(label: string): Promise<Answer> {
    const what = `Cancel ${describe(this.state, label)}`;
    const answer = await this.run(`cancel:${label}`, what, () => this.api.cancel(label));
    if (answer.result?.status === "done") this.set({ cancelled: new Set([...this.snap.cancelled, label]) });
    this.askWhy(answer, "cancel", label, `Cancelled ${describe(this.state, label)}`);
    return answer;
  }

  async flatten(): Promise<Answer> {
    this.arm(null);
    const answer = await this.run("flatten", "Flatten", () => this.api.flatten());
    this.askWhy(answer, "flatten", null, "Flattened the taken-over trade");
    return answer;
  }

  /** The open bot trade becomes the owner's (PRD E9), with the reason the confirmation asked. */
  takeOver(reason: TakeoverReason, note: string | null): Promise<Answer> {
    const trade = this.state?.bot_orders?.trade_id;
    return this.run("takeover", `Take over trade${trade ? ` #${trade}` : ""}`, () => this.api.takeOver(reason, note));
  }

  /** A change on a taken-over trade went through: ask for its optional reason. */
  private askWhy(answer: Answer, change: TakeoverChange, order: string | null, what: string): void {
    if (answer.result?.status !== "done" || !this.state?.taken_over) return;
    this.set({ ask: { change, order, what } });
  }

  /** The optional reason for the last change, sent after it; the prompt closes either way. */
  async giveReason(reason: TakeoverReason, note: string | null): Promise<Answer | null> {
    const ask = this.snap.ask;
    if (!ask) return null;
    this.set({ ask: null });
    return this.run("reason", `Reason for "${ask.what}"`, () => this.api.reason(ask.change, ask.order, reason, note));
  }

  skipReason(): void {
    if (this.snap.ask) this.set({ ask: null });
  }

  setAuto(on: boolean): Promise<Answer> {
    return this.run("auto", on ? "Auto trading on" : "Auto trading off", () => this.api.auto(on));
  }
}

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function describe(state: ManualStateData | null, label: string): string {
  const order = state?.orders.find((o) => o.label === label);
  if (!order) return label;
  const role = order.role === "entry" ? "entry" : order.role;
  return `${role} ${order.slice} (${priceText(order.price)})`;
}
