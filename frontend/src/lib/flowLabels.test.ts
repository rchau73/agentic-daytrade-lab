// #326: the flow labels' logic and store, against a mocked fetch: no network.
import { describe, expect, it } from "vitest";
import type { FlowLabel, TradeReview } from "../schema";
import {
  answerText,
  cannotLabel,
  FLOW_LABEL_KINDS,
  FLOW_LABELS_API,
  FlowLabels,
  flowFlags,
  labelBody,
  labelLine,
  NOTE_MAX,
  upsert,
  withoutLabel,
} from "./flowLabels";
import { SESSION_API, TOKEN_HEADER, type Fetcher } from "./manualDesk";
import { toTime } from "./messages";

const REVIEW: TradeReview = {
  asset: "BTC",
  trade_id: "5994544",
  found: true,
  side: "sell",
  mode: "counted",
  rule: null,
  reason: null,
  decided_at: null,
  first_fill: "2026-12-27T09:10:00.000Z",
  last_fill: "2026-12-27T09:30:00.000Z",
  closed_at: "2026-12-27T09:30:01.000Z",
  events: [],
  targets: [],
  days_read: ["2026-12-27"],
  as_of: "2026-12-27T12:00:00.000Z",
  flow_states: [],
  taken_over_at: null,
  taken_over_price: null,
  taken_over_reason: null,
};
const WINDOW = { from: toTime("2026-12-27T08:10:00Z"), to: toTime("2026-12-27T10:00:01Z") };
const T = toTime("2026-12-27T09:22:33Z"); // 06:22:33 BRT

function label(over: Partial<FlowLabel> = {}): FlowLabel {
  return {
    id: "20261227-0123456789ab",
    trade: "5994544",
    direction: "sell",
    t: "2026-12-27T09:22:33.000Z",
    label: "absorption_against",
    note: "sellers hit, price up",
    created_at: "2026-12-27T12:00:00.000Z",
    updated_at: "2026-12-27T12:00:00.000Z",
    source: "review",
    judged: "hindsight",
    anchor: null,
    snapshot: null,
    stale: false,
    case: null,
    ...over,
  };
}

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

interface Call {
  url: string;
  init?: RequestInit;
}

/** A fake monitor: a session token, then each other call answered in turn. */
function fakeMonitor(answers: ((call: Call) => Response)[]) {
  const calls: Call[] = [];
  const fetcher: Fetcher = async (url, init) => {
    calls.push({ url, init });
    if (url === SESSION_API) return json(200, { token: "t1" });
    const next = answers.shift();
    if (!next) throw new Error(`unexpected ${url}`);
    return next({ url, init });
  };
  return { fetcher, calls: () => calls.filter((c) => c.url !== SESSION_API) };
}

describe("the pure parts", () => {
  it("builds the body: the trade, its direction, t in UTC, the label and the trimmed note", () => {
    expect(labelBody(REVIEW, T, "absorption_against", "  sellers hit, price up ")).toEqual({
      id: null,
      trade: "5994544",
      direction: "sell",
      t: "2026-12-27T09:22:33.000Z",
      label: "absorption_against",
      note: "sellers hit, price up",
      // #371's fields: a review's label, judged in hindsight, no stamp bar's extras
      source: "review",
      judged: "hindsight",
      anchor: null,
      snapshot: null,
      stale: false,
    });
    expect(labelBody(REVIEW, T, "other", "x".repeat(300))?.note).toHaveLength(NOTE_MAX);
    expect(labelBody(REVIEW, T, "other", "", "20261227-0123456789ab")?.id).toBe("20261227-0123456789ab");
  });

  it("refuses a trade without a direction", () => {
    const unknown = { ...REVIEW, side: null };
    expect(cannotLabel(unknown)).toMatch(/direction/);
    expect(labelBody(unknown, T, "other", "")).toBeNull();
    expect(cannotLabel(REVIEW)).toBeNull();
  });

  it("has the six labels of the issue, in order", () => {
    expect(FLOW_LABEL_KINDS.map((k) => k.text)).toEqual([
      "Flow for the trade",
      "Flow turning against: should exit",
      "Absorption against",
      "Spike only: hold",
      "Flow turning in favour: should add",
      "Other",
    ]);
  });

  it("keeps the labels oldest first through upsert and delete", () => {
    const later = label({ id: "20261227-bbbbbbbbbbbb", t: "2026-12-27T09:25:00.000Z", label: "turning_against" });
    const first = label();
    let list = upsert([], later);
    list = upsert(list, first);
    expect(list.map((x) => x.id)).toEqual([first.id, later.id]);
    list = upsert(list, { ...first, label: "spike_hold" });
    expect(list).toHaveLength(2);
    expect(list[0]?.label).toBe("spike_hold");
    expect(withoutLabel(list, first.id).map((x) => x.id)).toEqual([later.id]);
  });

  it("flags each label at its exact time, and words it for the log in BRT", () => {
    expect(flowFlags([label()])).toEqual([{ id: "20261227-0123456789ab", time: T, text: "⚑ Absorb" }]);
    expect(labelLine(label())).toBe("06:22:33 ⚑ Absorption against: sellers hit, price up");
    expect(labelLine(label({ note: "" }))).toBe("06:22:33 ⚑ Absorption against");
  });

  it("words the answers", () => {
    expect(answerText("saved", 200, null)).toBe("Flow label saved.");
    expect(answerText("saved", 403, "refused: no valid session token")).toMatch(/reload the page/);
    expect(answerText("deleted", 0, "offline")).toMatch(/did not answer \(offline\)/);
    expect(answerText("saved", 422, null)).toBe("Not saved (422).");
  });
});

describe("FlowLabels", () => {
  it("reads only the review's window, then labels a moment with the session token", async () => {
    const saved = label();
    const m = fakeMonitor([
      () => json(200, { asset: "BTC", trade: "5994544", labels: [], days_read: ["2026-12-27"], writable: true }),
      () => json(200, saved),
    ]);
    const store = new FlowLabels(REVIEW, WINDOW, m.fetcher);
    await store.load();
    const [get] = m.calls();
    const url = new URL(get?.url ?? "", "http://x");
    expect(url.pathname).toBe(FLOW_LABELS_API);
    expect(Object.fromEntries(url.searchParams)).toEqual({
      trade: "5994544",
      from: "2026-12-27T08:10:00.000Z",
      to: "2026-12-27T10:00:01.000Z",
    });
    expect(store.snap.loaded).toBe(true);

    store.open(T);
    store.change({ kind: "absorption_against", note: "sellers hit, price up" });
    expect(await store.save()).toBe(true);
    const post = m.calls()[1];
    expect(post?.init?.method).toBe("POST");
    expect((post?.init?.headers as Record<string, string>)[TOKEN_HEADER]).toBe("t1");
    expect(JSON.parse(String(post?.init?.body))).toMatchObject({ t: "2026-12-27T09:22:33.000Z", label: "absorption_against" });
    expect(store.snap.labels).toEqual([saved]);
    expect(store.snap.form).toBeNull();
    expect(store.snap.status).toBe("Flow label saved.");
  });

  it("edits a label (its id sent) and deletes it", async () => {
    const saved = label();
    const m = fakeMonitor([
      () => json(200, { asset: "BTC", trade: "5994544", labels: [saved], days_read: ["2026-12-27"], writable: true }),
      () => json(200, { ...saved, label: "spike_hold" }),
      () => json(204, null),
    ]);
    const store = new FlowLabels(REVIEW, WINDOW, m.fetcher);
    await store.load();
    store.edit(saved.id);
    expect(store.snap.form).toEqual({ id: saved.id, t: T, kind: "absorption_against", note: "sellers hit, price up" });
    store.change({ kind: "spike_hold" });
    await store.save();
    expect(JSON.parse(String(m.calls()[1]?.init?.body)).id).toBe(saved.id);
    expect(store.snap.labels[0]?.label).toBe("spike_hold");
    expect(await store.remove(saved.id)).toBe(true);
    const del = m.calls()[2];
    expect([del?.init?.method, del?.url]).toEqual(["DELETE", `${FLOW_LABELS_API}/${saved.id}`]);
    expect(store.snap.labels).toEqual([]);
  });

  it("keeps the form and says why when the monitor refuses", async () => {
    const m = fakeMonitor([
      () => json(422, { detail: "t: a moment in the future" }),
    ]);
    const store = new FlowLabels(REVIEW, WINDOW, m.fetcher);
    store.open(T);
    expect(await store.save()).toBe(false);
    expect(store.snap.form).not.toBeNull();
    expect(store.snap.status).toBe("Not saved (422: t: a moment in the future).");
    expect(store.snap.labels).toEqual([]);
  });

  it("says when the labels cannot be read, without inventing any", async () => {
    const m = fakeMonitor([() => json(500, {})]);
    const store = new FlowLabels(REVIEW, WINDOW, m.fetcher);
    const warn = console.warn;
    console.warn = () => {};
    try {
      await store.load();
    } finally {
      console.warn = warn;
    }
    expect(store.snap.loaded).toBe(false);
    expect(store.snap.labels).toEqual([]);
    expect(store.snap.status).toMatch(/Could not read the flow labels/);
  });
});
