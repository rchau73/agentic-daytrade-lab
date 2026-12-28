// #371: the stamp bar's logic and store, against a mocked fetch: no network, and no order route.
import { describe, expect, it } from "vitest";
import type { FlowLabel, FlowLabelCoverage, FlowLabelInput, FlowMessage, OpenTradeData, TapeTrade } from "../schema";
import { FlowStore } from "./flow";
import { FLOW_LABELS_API } from "./flowLabels";
import { SESSION_API, TOKEN_HEADER, type Fetcher } from "./manualDesk";
import {
  ASK_CHANCE,
  ASK_EVERY_MS,
  ASK_OPEN_MS,
  askDue,
  attachedTrade,
  COVERAGE_API,
  coverageChip,
  flowCondition,
  isCalm,
  loadStampSettings,
  noisePct,
  reasonBody,
  savedText,
  sessionOf,
  snapshotOf,
  STAMP_KINDS,
  STAMP_SETTINGS_KEY,
  StampBar,
  stampBody,
  stampKey,
  UNDO_MS,
  type StampContext,
} from "./stampBar";

const T = Date.parse("2026-12-28T13:59:30.400Z"); // 10:59:30 BRT
const iso = (ms: number) => new Date(ms).toISOString();

function print(id: string, btc: number, side: "buy" | "sell", at = T, price = 98_620): TapeTrade {
  return { id, seq: 0, time: iso(at), price, amount: btc * price, amount_btc: btc, side, large: false, block: false };
}

function flowWith(): FlowStore {
  const flow = new FlowStore();
  const trades: FlowMessage = { v: 1, type: "trade", asset: "BTC", ts: iso(T), data: { trades: [print("a", 3, "buy"), print("b", 1, "sell", T - 1000), print("c", 0.5, "sell", T - 2000), print("d", 0.2, "buy", T - 3000)] } };
  const book: FlowMessage = {
    v: 1,
    type: "book",
    asset: "BTC",
    ts: iso(T),
    data: { snapshot: true, tick_size: 0.5, bids: [[98_619.5, 30], [98_619, 10]], asks: [[98_620, 10], [98_620.5, 10], [98_621, 5]], added: [], pulled: [] },
  };
  // a second later: a bid level added, an ask level pulled, both inside the top 10
  const moved: FlowMessage = {
    v: 1,
    type: "book",
    asset: "BTC",
    ts: iso(T),
    data: { snapshot: false, tick_size: 0.5, bids: [[98_618.5, 5]], asks: [[98_620.5, 0]], added: [[98_618.5, 5]], pulled: [[98_620.5, 0]] },
  };
  flow.apply(trades);
  flow.apply(book);
  flow.apply(moved);
  return flow;
}

const SNAP = snapshotOf({ flow: flowWith(), minBtc: 0, halfLife: 15, bigMin: 1, band: { min: 0.1, max: 1 }, gate: { version: "v", min_ratio: 1.2, min_net_usd: 0, half_life_s: 15 }, flowAgeS: 0.4 });
const CTX: StampContext = { serverMs: T, condition: "live", snapshot: SNAP, trade: null };

function key(k: string, over: Partial<{ ctrlKey: boolean; metaKey: boolean; altKey: boolean; target: unknown }> = {}) {
  return { key: k, ctrlKey: false, metaKey: false, altKey: false, target: null, ...over } as Parameters<typeof stampKey>[0];
}

function saved(body: FlowLabelInput, over: Partial<FlowLabel> = {}): FlowLabel {
  return {
    id: "20261228-0123456789ab",
    trade: body.trade,
    direction: body.direction,
    t: body.t,
    label: body.label,
    note: body.note,
    created_at: iso(T),
    updated_at: iso(T),
    source: body.source,
    judged: body.judged,
    anchor: body.anchor,
    snapshot: body.snapshot,
    stale: body.stale,
    case: null,
    ...over,
  };
}

const COVERAGE: FlowLabelCoverage = {
  asset: "BTC",
  days: 30,
  first_day: "2026-11-29",
  last_day: "2026-12-28",
  total: 20,
  live: 18,
  sessions: [
    { session: "asia", count: 12 },
    { session: "europe", count: 5 },
    { session: "us", count: 3 },
    { session: "late_us", count: 0 },
  ],
  kinds: [
    { label: "noise", count: 2 },
    { label: "turn_up", count: 18 },
  ],
  writable: true,
};

interface Call {
  url: string;
  init?: RequestInit;
}

/** A fake monitor that answers the flow labels' routes and records every call. */
function fakeMonitor(caseId: string | null = null) {
  const calls: Call[] = [];
  const fetcher: Fetcher = async (url, init) => {
    calls.push({ url, init });
    const reply = (status: number, body: unknown) => new Response(status === 204 ? null : JSON.stringify(body), { status });
    if (url === SESSION_API) return reply(200, { token: "t1" });
    if (url === COVERAGE_API) return reply(200, COVERAGE);
    if (url === FLOW_LABELS_API && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as FlowLabelInput;
      const enter = body.label === "would_enter_long" || body.label === "would_enter_short";
      return reply(200, saved(body, { id: body.id ?? "20261228-0123456789ab", case: enter ? caseId : null }));
    }
    if (url.startsWith(`${FLOW_LABELS_API}/`) && init?.method === "DELETE") return reply(204, null);
    throw new Error(`unexpected ${init?.method ?? "GET"} ${url}`);
  };
  const writes = () => calls.filter((c) => c.url !== SESSION_API && c.url !== COVERAGE_API);
  /** No order route: only the session, the coverage and the flow labels were ever asked. */
  const noOrder = () => calls.every((c) => c.url === SESSION_API || c.url.startsWith(FLOW_LABELS_API));
  return { fetcher, calls, writes, noOrder };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("the keys", () => {
  it("maps 1–7 to the seven kinds, 7 the shake-out", () => {
    expect(STAMP_KINDS.map((k) => k.key)).toEqual(["1", "2", "3", "4", "5", "6", "7"]);
    expect(stampKey(key("7"))).toEqual({ action: "stamp", kind: "shakeout_trap" });
    expect(stampKey(key("4"))).toEqual({ action: "stamp", kind: "would_enter_long" });
    expect(STAMP_KINDS.find((k) => k.kind === "turn_up")?.hint).toMatch(/hold 5 minutes/);
  });

  it("arms with L, undoes with U, a reason with N, Escape dismisses", () => {
    expect(stampKey(key("l"))).toEqual({ action: "arm" });
    expect(stampKey(key("U"))).toEqual({ action: "undo" });
    expect(stampKey(key("n"))).toEqual({ action: "reason" });
    expect(stampKey(key("Escape"))).toEqual({ action: "dismiss" });
    expect(stampKey(key("8"))).toBeNull();
  });

  it("ignores keys in a field, with a modifier, or in a dialog", () => {
    expect(stampKey(key("1", { target: { tagName: "INPUT" } }))).toBeNull();
    expect(stampKey(key("1", { target: { tagName: "TEXTAREA" } }))).toBeNull();
    expect(stampKey(key("1", { target: { tagName: "DIV", isContentEditable: true } }))).toBeNull();
    expect(stampKey(key("1", { target: { tagName: "DIV", closest: () => ({}) } }))).toBeNull();
    expect(stampKey(key("1", { ctrlKey: true }))).toBeNull();
    expect(stampKey(key("l", { metaKey: true }))).toBeNull();
    expect(stampKey(key("1", { altKey: true }))).toBeNull();
    expect(stampKey(key("1", { target: { tagName: "BUTTON", closest: () => null } }))).toEqual({ action: "stamp", kind: "turn_up" });
  });
});

describe("the flow's condition and the body", () => {
  it("is live up to 1 s, stale to 10 s, lost after or when the stream is lost", () => {
    expect(flowCondition(0.4, false)).toBe("live");
    expect(flowCondition(2.8, false)).toBe("stale");
    expect(flowCondition(10.5, false)).toBe("lost");
    expect(flowCondition(null, false)).toBe("lost");
    expect(flowCondition(0.2, true)).toBe("lost");
  });

  it("saves nothing when the flow is lost, marks a stale stamp", () => {
    expect(stampBody({ ...CTX, condition: "lost" }, "noise")).toBeNull();
    expect(stampBody({ ...CTX, serverMs: 0 }, "noise")).toBeNull();
    expect(stampBody({ ...CTX, condition: "stale" }, "noise")?.stale).toBe(true);
    const body = stampBody(CTX, "shakeout_trap");
    expect(body).toMatchObject({ t: "2026-12-28T13:59:30.400Z", label: "shakeout_trap", source: "live", judged: "live", stale: false, trade: null, direction: null });
    expect(stampBody(CTX, "noise", "ask")?.source).toBe("ask");
  });

  it("attaches to the open bot trade, not to one only watching", () => {
    const open = { trade_id: "5994544", side: "buy", status: "open" } as OpenTradeData;
    expect(attachedTrade(open)).toEqual({ trade: "5994544", direction: "buy" });
    expect(attachedTrade({ ...open, status: "watching" })).toBeNull();
    expect(attachedTrade({ ...open, trade_id: "S-1" })).toBeNull();
    expect(attachedTrade(null)).toBeNull();
    const body = stampBody({ ...CTX, trade: attachedTrade(open) }, "would_exit");
    expect([body?.trade, body?.direction]).toEqual(["5994544", "buy"]);
  });

  it("snapshots what the Flow card and the DOM show; what is missing is null, never 0", () => {
    expect(SNAP.price).toBe(98_620);
    expect(SNAP.flow_age_s).toBe(0.4);
    expect(SNAP.aggression_buy_btc).toBeGreaterThan(SNAP.aggression_sell_btc ?? 0);
    expect(SNAP.gate_side).toBe("buy");
    // #371's breakout hypothesis: the big players and the flow tape apart, and the DOM's activity
    expect([SNAP.big_min_btc, SNAP.big_buy_btc, SNAP.big_sell_btc, SNAP.big_net_btc]).toEqual([1, 3, 1, 2]);
    expect([SNAP.flow_tape_min_btc, SNAP.flow_tape_max_btc, SNAP.flow_tape_buy_btc, SNAP.flow_tape_sell_btc]).toEqual([0.1, 1, 0.2, 0.5]);
    expect(SNAP.flow_tape_net_btc).toBeCloseTo(-0.3);
    expect([SNAP.dom_bid_btc, SNAP.dom_ask_btc, SNAP.spread]).toEqual([45, 15, 0.5]);
    expect(SNAP.dom_imbalance).toBeCloseTo(0.5);
    expect([SNAP.dom_added_per_s, SNAP.dom_pulled_per_s]).toEqual([0.2, 0.2]);
    const empty = snapshotOf({ flow: new FlowStore(), minBtc: 0, halfLife: 15, bigMin: 1, band: { min: 0.1, max: 1 }, gate: null, flowAgeS: null });
    expect(Object.values(empty).every((v) => v === null)).toBe(true);
    const noGate = snapshotOf({ flow: flowWith(), minBtc: 0, halfLife: 15, bigMin: 1, band: { min: 0.1, max: 1 }, gate: null, flowAgeS: 0.4 });
    expect([noGate.gate_min_ratio, noGate.gate_side]).toEqual([null, null]);
  });

  it("keeps everything but the note when a reason is added", () => {
    const label = saved(stampBody(CTX, "turn_up") as FlowLabelInput);
    expect(reasonBody(label, "  sell wall pulled ")).toMatchObject({ id: label.id, note: "sell wall pulled", snapshot: SNAP, source: "live" });
  });
});

describe("the sessions and the words", () => {
  it("splits the day as the owner decided (BRT): Asia 21–05, Europe 05–10, US 10–18, late US 18–21", () => {
    expect(sessionOf(Date.parse("2026-12-28T00:00:00Z"))).toBe("asia"); // 21:00 BRT
    expect(sessionOf(Date.parse("2026-12-28T08:00:00Z"))).toBe("europe"); // 05:00 BRT
    expect(sessionOf(Date.parse("2026-12-28T13:00:00Z"))).toBe("us"); // 10:00 BRT
    expect(sessionOf(Date.parse("2026-12-28T21:00:00Z"))).toBe("late_us"); // 18:00 BRT
  });

  it("says the coverage and the share of noise", () => {
    expect(coverageChip(COVERAGE)).toBe("Asia 12 · Europe 5 · US 3 · Late US 0 · of ~30");
    expect(coverageChip(null)).toBe("—");
    expect(noisePct(COVERAGE)).toBe(10);
    expect(noisePct({ ...COVERAGE, total: 0, kinds: [] })).toBeNull();
  });

  it("says what was saved, in BRT", () => {
    const label = saved(stampBody({ ...CTX, condition: "stale" }, "would_enter_long") as FlowLabelInput, { case: "c-1", trade: "1" });
    expect(savedText(label)).toBe("I'd enter long saved · 10:59:30 BRT · 98,620.0 · gate met buy · marked stale · trade #1 · ★ case");
  });
});

describe("the random ask", () => {
  const base = { now: ASK_EVERY_MS, lastAskAt: 0, enabled: true, armed: false, asking: false, calm: true };

  it("asks at most once every 15 min, at a calm second, when on and the bar is not armed", () => {
    expect(askDue(base, 0)).toBe(true);
    expect(askDue(base, ASK_CHANCE)).toBe(false); // the dice
    expect(askDue({ ...base, now: ASK_EVERY_MS - 1 }, 0)).toBe(false);
    expect(askDue({ ...base, calm: false }, 0)).toBe(false);
    expect(askDue({ ...base, armed: true }, 0)).toBe(false);
    expect(askDue({ ...base, enabled: false }, 0)).toBe(false);
    expect(askDue({ ...base, asking: true }, 0)).toBe(false);
  });

  it("is calm when the flow is live and the gate is read and not met", () => {
    expect(isCalm("live", { ...SNAP, gate_side: null })).toBe(true);
    expect(isCalm("live", SNAP)).toBe(false); // the gate is met
    expect(isCalm("stale", { ...SNAP, gate_side: null })).toBe(false);
    expect(isCalm("live", { ...SNAP, gate_side: null, gate_min_ratio: null })).toBe(false);
  });

  it("shows one prompt, saves its answer as an ask, and not again for 15 min", async () => {
    const m = fakeMonitor();
    const bar = new StampBar(m.fetcher, undefined, 0);
    bar.maybeAsk({ now: ASK_EVERY_MS, calm: true }, CTX, 0);
    expect(bar.snap.ask?.ctx).toBe(CTX);
    const answer = await bar.answer("noise", ASK_EVERY_MS + 2000);
    expect(answer?.source).toBe("ask");
    const [post] = m.writes();
    expect(JSON.parse(String(post?.init?.body))).toMatchObject({ label: "noise", source: "ask", judged: "live", t: iso(T) });
    expect(bar.snap.ask).toBeNull();
    bar.maybeAsk({ now: 2 * ASK_EVERY_MS - 1, calm: true }, CTX, 0);
    expect(bar.snap.ask).toBeNull();
    bar.maybeAsk({ now: 2 * ASK_EVERY_MS, calm: true }, CTX, 0);
    expect(bar.snap.ask).not.toBeNull();
    bar.dismissAsk();
    expect(bar.snap.ask).toBeNull();
    expect(m.noOrder()).toBe(true);
  });

  it("starts its first 15 min at the first check, and an unanswered ask goes away", () => {
    const bar = new StampBar(fakeMonitor().fetcher);
    bar.maybeAsk({ now: 5000, calm: true }, CTX, 0);
    expect(bar.snap.ask).toBeNull();
    bar.maybeAsk({ now: 5000 + ASK_EVERY_MS, calm: true }, CTX, 0);
    expect(bar.snap.ask).not.toBeNull();
    bar.maybeAsk({ now: 5000 + ASK_EVERY_MS + ASK_OPEN_MS, calm: true }, CTX, 0);
    expect(bar.snap.ask).toBeNull();
  });

  it("is turned off by a setting kept on this device", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    const bar = new StampBar(fakeMonitor().fetcher, storage, 0);
    expect(bar.snap.settings.ask).toBe(true); // the owner's decision: on
    bar.setAsk(false);
    expect(JSON.parse(store.get(STAMP_SETTINGS_KEY) ?? "{}")).toEqual({ ask: false });
    bar.maybeAsk({ now: ASK_EVERY_MS, calm: true }, CTX, 0);
    expect(bar.snap.ask).toBeNull();
    expect(loadStampSettings(storage).ask).toBe(false);
    expect(loadStampSettings({ getItem: () => "{bad" }).ask).toBe(true);
  });
});

describe("the store", () => {
  it("a shake-out is labelled: saved with the snapshot through the guard, no order route called", async () => {
    const m = fakeMonitor();
    const bar = new StampBar(m.fetcher, undefined, 0);
    const label = await bar.stamp("shakeout_trap", CTX, 1000);
    expect(label?.label).toBe("shakeout_trap");
    const [post] = m.writes();
    expect([post?.url, post?.init?.method]).toEqual([FLOW_LABELS_API, "POST"]);
    expect((post?.init?.headers as Record<string, string>)[TOKEN_HEADER]).toBe("t1");
    expect(JSON.parse(String(post?.init?.body)).snapshot).toEqual(SNAP);
    expect(bar.snap.toast?.label.id).toBe(label?.id);
    expect(bar.snap.recent).toHaveLength(1);
    await settle();
    expect(m.calls.some((c) => c.url === COVERAGE_API)).toBe(true); // the chip refreshes
    expect(m.noOrder()).toBe(true);
  });

  it("I'd enter becomes a case: the charts reload the cases, Undo takes both back", async () => {
    const m = fakeMonitor("c-20261228-140000-a1b2");
    let reloads = 0;
    const bar = new StampBar(m.fetcher, undefined, 0, () => (reloads += 1));
    const label = await bar.stamp("would_enter_long", CTX, 1000);
    expect(label?.case).toBe("c-20261228-140000-a1b2");
    expect(reloads).toBe(1);
    expect(await bar.undo(1000 + UNDO_MS - 1)).toBe(true);
    const del = m.writes().at(-1);
    expect([del?.init?.method, del?.url]).toEqual(["DELETE", `${FLOW_LABELS_API}/${label?.id}`]);
    expect(bar.snap.toast).toBeNull();
    expect(bar.snap.recent).toEqual([]);
    expect(reloads).toBe(2);
    expect(m.noOrder()).toBe(true);
  });

  it("offers Undo for 10 s only", async () => {
    const m = fakeMonitor();
    const bar = new StampBar(m.fetcher, undefined, 0);
    await bar.stamp("noise", CTX, 1000);
    expect(bar.canUndo(1000 + UNDO_MS)).toBe(false);
    expect(await bar.undo(1000 + UNDO_MS)).toBe(false);
    expect(m.writes()).toHaveLength(1);
  });

  it("refuses a lost flow without a request, and adds a reason to the last stamp", async () => {
    const m = fakeMonitor();
    const bar = new StampBar(m.fetcher, undefined, 0);
    expect(await bar.stamp("noise", { ...CTX, condition: "lost" }, 0)).toBeNull();
    expect(bar.snap.status).toMatch(/lost/);
    expect(m.writes()).toEqual([]);
    await bar.stamp("turn_down", CTX, 0);
    bar.openReason();
    expect(bar.snap.reasonOpen).toBe(true);
    expect(await bar.saveReason("sell wall at 98,650 pulled")).toBe(true);
    const edit = JSON.parse(String(m.writes().at(-1)?.init?.body)) as FlowLabelInput;
    expect([edit.id, edit.note, edit.label]).toEqual(["20261228-0123456789ab", "sell wall at 98,650 pulled", "turn_down"]);
    expect(bar.snap.toast?.label.note).toBe("sell wall at 98,650 pulled");
    expect(bar.snap.reasonOpen).toBe(false);
  });

  it("arms and closes with L", () => {
    const bar = new StampBar(fakeMonitor().fetcher);
    expect(bar.snap.armed).toBe(false);
    bar.toggle();
    expect(bar.snap.armed).toBe(true);
  });
});
