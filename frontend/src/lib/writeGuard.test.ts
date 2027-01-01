// #370: the test-mode switch and the cases write behind the monitor's guard, as the manual desk
// does: every POST, PUT and DELETE carries the page's session token. A mocked fetch: nothing leaves.
import { describe, expect, it } from "vitest";
import { deleteCase, saveCase, CaseSaveError } from "./cases";
import { ManualApi, SESSION_API, TOKEN_HEADER, type Fetcher } from "./manualDesk";
import { fetchPreview, resetWidths, saveWidths } from "./rangeSettings";
import { MODE_API, saveMode } from "./tradingMode";
import type { CaseInput } from "../schema";

interface Call {
  url: string;
  init?: RequestInit;
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** A fake monitor: token "t1", "t2"... per session; the writes answer `answers` in turn. */
function fakeMonitor(answers: Response[]) {
  const calls: Call[] = [];
  let sessions = 0;
  const fetcher: Fetcher = async (url, init) => {
    calls.push({ url, init });
    if (url === SESSION_API) return json(200, { token: `t${++sessions}` });
    return answers.shift() ?? json(500, { detail: "no answer queued" });
  };
  const writes = () => calls.filter((c) => c.url !== SESSION_API);
  return { api: new ManualApi(fetcher), writes };
}

const token = (call: Call | undefined) => (call?.init?.headers as Record<string, string> | undefined)?.[TOKEN_HEADER];

const INPUT: CaseInput = { tf: "30s", candle: "2026-12-20T03:08:30Z", side: "long", entry: 46_250, stop: 46_129, target: 46_666.5, note: "a sweep" };
const VIEW = { mode: "test", source: "file", changed_at: "2026-12-28T12:00:00+00:00", by: "monitor top bar", problem: null, writable: true };

const RANGE = { quiet: 0.1, normal: 0.2, high: 0.3 };

describe("the trading mode's write (#370)", () => {
  it("posts the mode with the session token", async () => {
    const monitor = fakeMonitor([json(200, VIEW)]);
    expect(await saveMode("test", monitor.api)).toEqual(VIEW);
    const [post] = monitor.writes();
    expect(post?.url).toBe(MODE_API);
    expect(post?.init?.method).toBe("POST");
    expect(token(post)).toBe("t1");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ mode: "test" });
  });

  it("a refusal throws the monitor's words, after one new token", async () => {
    const no = () => json(403, { detail: "refused: no valid session token" });
    const monitor = fakeMonitor([no(), no()]);
    await expect(saveMode("test", monitor.api)).rejects.toThrow("refused: no valid session token");
    expect(monitor.writes().map(token)).toEqual(["t1", "t2"]);
  });
});

describe("the wall ranges' writes (#382)", () => {
  it("the preview, the save and the reset carry the session token", async () => {
    const monitor = fakeMonitor([json(200, { day: "x" }), json(200, VIEW), json(200, VIEW)]);
    const widths = { call: RANGE, put: RANGE };
    await fetchPreview(widths, undefined, monitor.api);
    await saveWidths(widths, monitor.api);
    await resetWidths(monitor.api);
    const writes = monitor.writes();
    expect(writes.map((c) => `${c.init?.method} ${c.url}`)).toEqual([
      "POST /api/settings/ranges/preview",
      "PUT /api/settings/ranges",
      "DELETE /api/settings/ranges",
    ]);
    expect(writes.map(token)).toEqual(["t1", "t1", "t1"]);
    expect(JSON.parse(String(writes[1]?.init?.body))).toEqual(widths);
  });

  it("a refusal throws the monitor's words, after one new token", async () => {
    const no = () => json(403, { detail: "refused: no valid session token" });
    const monitor = fakeMonitor([no(), no()]);
    await expect(saveWidths({ call: RANGE, put: RANGE }, monitor.api)).rejects.toThrow("refused: no valid session token");
    expect(monitor.writes().map(token)).toEqual(["t1", "t2"]);
  });
});

describe("the cases' writes (#370)", () => {
  it("POST, PUT and DELETE carry the session token", async () => {
    const saved = { ...INPUT, id: "c-1", created_at: "x", updated_at: "x" };
    const monitor = fakeMonitor([json(201, saved), json(200, saved), new Response(null, { status: 204 })]);
    expect(await saveCase(null, INPUT, monitor.api)).toEqual(saved);
    expect(await saveCase("c-1", INPUT, monitor.api)).toEqual(saved);
    await deleteCase("c-1", monitor.api);
    const writes = monitor.writes();
    expect(writes.map((c) => `${c.init?.method} ${c.url}`)).toEqual(["POST /api/cases", "PUT /api/cases/c-1", "DELETE /api/cases/c-1"]);
    expect(writes.map(token)).toEqual(["t1", "t1", "t1"]);
  });

  it("a 422 keeps the problems by field; a 403 says the monitor refused", async () => {
    const problems = [{ field: "stop", message: "a long's stop is below its entry" }];
    const refusal = { detail: { message: "Refused, nothing was written", problems } };
    const monitor = fakeMonitor([json(422, refusal)]);
    const error = await saveCase(null, INPUT, monitor.api).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(CaseSaveError);
    expect((error as CaseSaveError).problems).toEqual(problems);
    const no = () => json(403, { detail: "refused: not the monitor's own page (Origin)" });
    const guarded = fakeMonitor([no(), no()]);
    await expect(deleteCase("c-1", guarded.api)).rejects.toThrow("Not saved: refused: not the monitor's own page (Origin).");
  });

  it("deleting a case already gone is no error", async () => {
    const monitor = fakeMonitor([json(404, { detail: "no such case" })]);
    await expect(deleteCase("c-1", monitor.api)).resolves.toBeUndefined();
  });
});
