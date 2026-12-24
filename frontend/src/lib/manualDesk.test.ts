// #270: the manual desk's API client and store, against a mocked fetch: no order leaves the test.
import { describe, expect, it, vi } from "vitest";
import { manualOrder, manualState } from "./fixtures";
import { ManualApi, ManualDesk, SESSION_API, TOAST_MS, type DeskClock, type Fetcher } from "./manualDesk";
import type { ManualResult } from "../schema";

interface Call {
  url: string;
  init?: RequestInit;
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function result(status: ManualResult["status"], over: Partial<ManualResult> = {}): ManualResult {
  return { id: "c1", kind: "order", status, ok: status === "done", reason: null, label: null, at: "2026-12-24T04:10:00Z", ...over };
}

const HTTP: Record<ManualResult["status"], number> = { done: 200, refused: 409, expired: 409, error: 502, pending: 202 };

/** A fake monitor: tokens "t1", "t2"... per session call; every POST answers `answers` in turn. */
function fakeMonitor(answers: ((call: Call) => Response)[] = []) {
  const calls: Call[] = [];
  let sessions = 0;
  const fetcher: Fetcher = async (url, init) => {
    calls.push({ url, init });
    if (url === SESSION_API) return json(200, { token: `t${++sessions}` });
    const next = answers.shift();
    return next ? next({ url, init }) : json(200, result("done"));
  };
  const posts = () => calls.filter((c) => c.url !== SESSION_API);
  return { fetcher, calls, posts };
}

function header(call: Call | undefined, name: string): string | undefined {
  return (call?.init?.headers as Record<string, string> | undefined)?.[name];
}

function body(call: Call | undefined): unknown {
  return call?.init?.body ? JSON.parse(String(call.init.body)) : undefined;
}

function clock(): DeskClock & { t: number; timers: { fn: () => void; at: number }[]; advance: (ms: number) => void } {
  const c = {
    t: 0,
    timers: [] as { fn: () => void; at: number }[],
    now: () => c.t,
    setTimeout: (fn: () => void, ms: number) => c.timers.push({ fn, at: c.t + ms }),
    advance: (ms: number) => {
      c.t += ms;
      const due = c.timers.filter((x) => x.at <= c.t);
      c.timers = c.timers.filter((x) => x.at > c.t);
      for (const x of due) x.fn();
    },
  };
  return c;
}

describe("ManualApi", () => {
  it("every POST carries the session's token; one session per page", async () => {
    const m = fakeMonitor();
    const api = new ManualApi(m.fetcher);
    await api.order("buy", 47_100, false);
    await api.flatten();
    expect(m.calls.filter((c) => c.url === SESSION_API)).toHaveLength(1);
    expect(m.posts().map((c) => [c.url, c.init?.method, header(c, "X-ADL-Token")])).toEqual([
      ["/api/manual/order", "POST", "t1"],
      ["/api/manual/flatten", "POST", "t1"],
    ]);
    expect(body(m.posts()[0])).toEqual({ side: "buy", price: 47_100, market: false });
    expect(body(m.posts()[1])).toBeUndefined();
  });

  it("each route's body", async () => {
    const m = fakeMonitor();
    const api = new ManualApi(m.fetcher);
    await api.move("adl-r1-m1-1-stop", 47_020);
    await api.cancel("adl-r1-m1-1");
    await api.auto(false);
    await api.order("sell", null, true);
    expect(m.posts().map((c) => [c.url, body(c)])).toEqual([
      ["/api/manual/move", { order: "adl-r1-m1-1-stop", price: 47_020 }],
      ["/api/manual/cancel", { order: "adl-r1-m1-1" }],
      ["/api/bot/auto", { on: false }],
      ["/api/manual/order", { side: "sell", price: null, market: true }],
    ]);
  });

  it("a 403 (the monitor restarted: the token is gone) asks for a new token once", async () => {
    const m = fakeMonitor([() => json(403, { detail: "bad token" }), () => json(200, result("done"))]);
    const answer = await new ManualApi(m.fetcher).flatten();
    expect(answer.result?.status).toBe("done");
    expect(m.posts().map((c) => header(c, "X-ADL-Token"))).toEqual(["t1", "t2"]);
  });

  it("a second 403 is the answer, with its detail", async () => {
    const m = fakeMonitor([() => json(403, { detail: "bad origin" }), () => json(403, { detail: "bad origin" })]);
    const answer = await new ManualApi(m.fetcher).flatten();
    expect(answer).toEqual({ http: 403, result: null, detail: "bad origin" });
  });

  it.each(["done", "refused", "expired", "error", "pending"] as const)("the result %s comes back as is", async (status) => {
    const m = fakeMonitor([() => json(HTTP[status], result(status, { reason: status === "refused" ? "the bot has a trade open" : null }))]);
    const answer = await new ManualApi(m.fetcher).order("buy", 47_100, false);
    expect(answer.http).toBe(HTTP[status]);
    expect(answer.result?.status).toBe(status);
  });

  it("a network failure is http 0, never a throw", async () => {
    const api = new ManualApi(() => Promise.reject(new Error("offline")));
    expect(await api.flatten()).toEqual({ http: 0, result: null, detail: "offline" });
  });
});

describe("ManualDesk", () => {
  it("Scenario: Shift + click above the price: a buy at 47,100 is sent, with a toast and its price", async () => {
    const m = fakeMonitor([() => json(200, result("done", { label: "adl-r1-m1-1" }))]);
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock());
    desk.sync(manualState());
    await desk.order("buy", 47_100);
    expect(body(m.posts()[0])).toEqual({ side: "buy", price: 47_100, market: false });
    expect(desk.snapshot().toasts.map((t) => t.text)).toEqual(["Buy-stop 47,100 · 1 slice: done"]);
  });

  it("an armed button is spent by its click", async () => {
    const desk = new ManualDesk(new ManualApi(fakeMonitor().fetcher), clock());
    desk.sync(manualState());
    desk.arm("sell");
    expect(desk.snapshot().armed).toBe("sell");
    const sent = desk.order("sell", 47_100);
    expect(desk.snapshot().armed).toBeNull();
    await sent;
  });

  it("a refusal is a toast with the reason", async () => {
    const m = fakeMonitor([() => json(409, result("refused", { reason: "the bot has a trade open" }))]);
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock());
    desk.sync(manualState());
    await desk.order("buy", 46_900);
    expect(desk.snapshot().toasts[0]).toMatchObject({ tone: "warn", text: "Buy limit 46,900 · 1 slice: the bot has a trade open" });
  });

  it("Scenario: drag a stop: the move is sent, pending while in flight, kept once confirmed", async () => {
    const STOP = "adl-r1-m1-1-stop";
    let release: (r: Response) => void = () => {};
    const m = fakeMonitor();
    const slow: Fetcher = (url, init) => {
      if (url !== "/api/manual/move") return m.fetcher(url, init);
      m.calls.push({ url, init });
      return new Promise<Response>((resolve) => (release = resolve));
    };
    const c = clock();
    const desk = new ManualDesk(new ManualApi(slow), c);
    const at = (price: number) => manualState({ orders: [manualOrder({ label: STOP, role: "stop", price })] });
    desk.sync(at(47_050));
    const sent = desk.move(STOP, 47_050, 47_020);
    expect(desk.snapshot().moves.get(STOP)).toMatchObject({ to: 47_020, status: "pending" });
    expect(desk.snapshot().busy.has(`move:${STOP}`)).toBe(true);
    await vi.waitFor(() => expect(m.calls.some((x) => x.url === "/api/manual/move")).toBe(true));
    release(json(200, result("done")));
    await sent;
    expect(body(m.calls.find((x) => x.url === "/api/manual/move"))).toEqual({ order: STOP, price: 47_020 });
    expect(desk.snapshot().moves.get(STOP)?.status).toBe("done");
    desk.sync(at(47_020));
    expect(desk.snapshot().moves.size).toBe(0);
  });

  it("a refused move goes back, with the reason in a toast", async () => {
    const STOP = "adl-r1-m1-1-stop";
    const reason = "refused: a long's stop at 47,010 is at or above the last price";
    const m = fakeMonitor([() => json(409, result("refused", { reason }))]);
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock());
    desk.sync(manualState({ orders: [manualOrder({ label: STOP, role: "stop", price: 47_050 })] }));
    await desk.move(STOP, 47_050, 47_010);
    expect(desk.snapshot().moves.get(STOP)).toMatchObject({ status: "refused", reason });
    expect(desk.snapshot().toasts.at(-1)?.text).toBe(`Move stop 1 (47,050) to 47,010: ${reason}`);
  });

  it("Scenario: the X cancels: its line, stop and target disappear", async () => {
    const entry = manualOrder();
    const stop = manualOrder({ label: "adl-r1-m1-1-stop", role: "stop", price: 47_050 });
    const m = fakeMonitor([() => json(200, result("done"))]);
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock());
    desk.sync(manualState({ orders: [entry, stop] }));
    await desk.cancel(entry.label);
    expect(body(m.posts()[0])).toEqual({ order: entry.label });
    expect([...desk.snapshot().cancelled]).toEqual([entry.label]);
    desk.sync(manualState({ orders: [] }));
    expect(desk.snapshot().cancelled.size).toBe(0);
  });

  it("the Auto switch: off is one POST, at once", async () => {
    const m = fakeMonitor([() => json(200, result("done", { kind: "auto" }))]);
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock());
    await desk.setAuto(false);
    expect(m.posts().map((c) => [c.url, body(c)])).toEqual([["/api/bot/auto", { on: false }]]);
    expect(desk.snapshot().toasts[0]?.text).toBe("Auto trading off: done");
  });

  it("fills become toasts; toasts go after a while", () => {
    const c = clock();
    const desk = new ManualDesk(new ManualApi(fakeMonitor().fetcher), c);
    desk.sync(manualState({ orders: [manualOrder()] }));
    const trade = { trade_id: "m1", side: "buy" as const, opened_at: "", slices: 1, filled: 200, open: 200, average_entry: 47_100, unrealized_pnl_btc: 0, unrealized_pnl_usd: 0 };
    desk.sync(manualState({ trade }));
    expect(desk.snapshot().toasts.map((t) => t.text)).toEqual(["Entry 1 filled · buy-stop 47,100"]);
    c.advance(TOAST_MS);
    expect(desk.snapshot().toasts).toEqual([]);
  });
});
