import { describe, expect, it } from "vitest";
import type { ShadowLiveData, ShadowLiveMark } from "../schema";
import { FlowStore, parseFlowMessage } from "./flow";
import type { Print } from "./prints";
import {
  applyLive,
  heartbeat,
  liveEntries,
  liveLabel,
  liveLaneMarks,
  liveShort,
  mergeEntries,
  NO_LIVE,
  withLiveTape,
  type LiveState,
} from "./shadowLive";
import { FADE_FLOOR, isAbsorbed, isIceberg, NO_TAPE_SHADOW, placeLane, queuedWhilePaused, REDUCED_OPACITY, type StripEntry } from "./shadowMarks";

// #201: the detector's live marks as `monitor/shadow_live.py` sends them (`shadow/live.py`'s
// words), around 46,344 on 2026-12-20.
const at = (hms: string) => `2026-12-20T${hms}.000Z`;
const ms = (hms: string) => Date.parse(at(hms));

function mark(over: Partial<ShadowLiveMark>): ShadowLiveMark {
  return {
    id: "x",
    mark: "iceberg",
    time: at("17:32:00"),
    since: at("17:31:50"),
    kind: "resistance",
    price: 46_500,
    low: 46_500,
    high: 46_500,
    direction: null,
    refills: null,
    tests: null,
    sizes: [],
    volume: null,
    absorbed: null,
    ratio: null,
    level_names: [],
    text: "",
    ...over,
  };
}

const ICEBERG = mark({
  id: "I-a-1",
  refills: 3,
  sizes: [182_000, 64_000, 171_000, 60_000, 175_000, 58_000, 170_000],
  text: "iceberg? asks at 46,500.0 hit and refilled 3 times: 182k -> 64k -> 171k -> 60k -> 175k -> 58k -> 170k USD",
});
const ABSORPTION = mark({
  id: "A-b-1",
  mark: "absorption",
  kind: "support",
  price: 46_344,
  low: 46_330.1,
  high: 46_357.9,
  since: at("17:31:56"),
  volume: 1_210_000,
  absorbed: 540_000,
  ratio: 2.1,
  text: "absorption: 1.21M USD sold into 46,344.0 in 5 s (2.1x the average), 540k absorbed; the bids held (lowest 46,340.5)",
});
const TEST = mark({
  id: "L-support-1-463440",
  mark: "level test",
  since: at("17:31:58"),
  kind: "support",
  price: 46_344,
  low: 46_330.1,
  high: 46_357.9,
  tests: 1,
  level_names: ["open -1.5 %"],
  text: "support 46,344.0 (open -1.5 %): 1 rejected test (17:31:30); 2 and a flow sign make a defended level",
});
const AREA = mark({
  id: "B-s-1",
  mark: "breakout area",
  kind: "support",
  price: 46_450,
  low: 46_450,
  high: 46_470,
  direction: "up",
  volume: 120_000,
  ratio: 0.32,
  text:
    "breakout area 46,450.0-46,470.0 up (shadow trade s-1 open): a 30 s candle reaching 46,450.0 with a range of 20 USD " +
    "(1.5x the average 13), 380k USD volume (1.5x) and buyers ahead confirms it; this candle so far 120k USD, delta +40,000 USD on its side",
});

function data(marks: ShadowLiveMark[], over: Partial<ShadowLiveData> = {}): ShadowLiveData {
  return { checked_at: at("17:32:01"), second: at("17:32:00"), flow_age: 0.3, enabled: true, marks, ...over };
}

/** The state after messages at the given server times (each `[hms, marks]`), received at `local`. */
function after(...messages: [string, ShadowLiveMark[], Partial<ShadowLiveData>?][]): LiveState {
  return messages.reduce<LiveState>((s, [hms, marks, over]) => applyLive(s, data(marks, { checked_at: at(hms), ...over }), ms(hms), 0), NO_LIVE);
}

function print(id: string, time: string, price: number, side: "buy" | "sell"): Print {
  return { id, key: id, time: at(time), at: ms(time), side, block: false, first: price, last: price, btc: 1, usd: price, fills: [] };
}

describe("each live mark", () => {
  it("an iceberg: ◇ with its count and sizes, on its row", () => {
    expect(liveShort(ICEBERG)).toBe("iceberg? asks ×3 · 182k→64k→171k→60k→175k→58k→170k");
    expect(liveLabel(ICEBERG)).toBe(
      "Iceberg? asks at 46,500.0 hit and refilled 3 times: 182k → 64k → 171k → 60k → 175k → 58k → 170k USD, at 46,500.0",
    );
    const [m] = liveLaneMarks(after(["17:32:01", [ICEBERG]]), ms("17:32:01"));
    expect(m).toMatchObject({ id: "live:I-a-1", kind: "live", glyph: "◇", price: 46_500, opacity: 1 });
    const lane = placeLane([m!], [46_520, 46_510, 46_500, 46_490], (p) => Math.floor(p / 10) * 10);
    expect(lane.cells.get(46_500)?.mark.id).toBe("live:I-a-1");
  });

  it("absorption anywhere: ▣ with the volume, the absorbed and the ratio", () => {
    expect(liveShort(ABSORPTION)).toBe("1.21M sold in · 540k absorbed · 2.1×");
    expect(liveLabel(ABSORPTION)).toBe(
      "Absorbed: 1.21M USD sold into 46,344.0 in 5 s (2.1x the average), 540k absorbed; the bids held (lowest 46,340.5), at 46,344.0",
    );
    expect(liveShort({ ...ABSORPTION, kind: "resistance", ratio: null })).toBe("1.21M bought in · 540k absorbed");
  });

  it("a level being tested: ┆ \"S? 46,344 · 1 test\"", () => {
    expect(liveShort(TEST)).toBe("S? 46,344 · 1 test");
    expect(liveShort({ ...TEST, kind: "resistance", tests: 2 })).toBe("R? 46,344 · 2 tests");
    expect(liveLabel(TEST)).toBe("Support being tested at 46,344.0 (open -1.5 %): 1 rejected test, not defended yet");
    expect(liveLaneMarks(after(["17:32:01", [TEST]]), ms("17:32:01"))[0]?.glyph).toBe("┆");
  });

  it("the breakout area: its zone and direction, the volume it needs against the forming candle's", () => {
    expect(liveShort(AREA)).toBe("breakout area 46,450–46,470 · needs 380k · 120k so far");
    expect(liveLabel(AREA)).toBe(
      "Breakout area up from 46,450.0 to 46,470.0: a 30 s candle needs 380k USD volume; this candle 120k USD so far (0.3× the average)",
    );
    const [m] = liveLaneMarks(after(["17:32:01", [AREA]]), ms("17:32:01"));
    expect(m).toMatchObject({ glyph: "⇡", area: { low: 46_450, high: 46_470 } });
    expect(liveLaneMarks(after(["17:32:01", [{ ...AREA, direction: "down" }]]), ms("17:32:01"))[0]?.glyph).toBe("⇣");
    // its rows carry ┊; the label takes the partial's row
    const lane = placeLane([m!], [46_480, 46_470, 46_460, 46_450, 46_440], (p) => Math.floor(p / 10) * 10);
    expect([...lane.area.keys()]).toEqual([46_470, 46_460, 46_450]);
    expect(lane.cells.get(46_450)?.mark.id).toBe("live:B-s-1");
  });

  it("gives way to the journaled marks on a contested row", () => {
    const live = liveLaneMarks(after(["17:32:01", [ABSORPTION]]), ms("17:32:01"))[0]!;
    const level = { id: "a:level", kind: "level" as const, price: 46_344, glyph: "┃", text: "S", label: "S", opacity: 1 };
    const lane = placeLane([live, level], [46_360, 46_350, 46_340, 46_330], (p) => Math.floor(p / 10) * 10);
    expect(lane.cells.get(46_340)?.mark.id).toBe("a:level");
    expect(lane.cells.get(46_340 + 10)?.mark.id).toBe("live:A-b-1");
  });
});

describe("lingering and fading by id", () => {
  it("an event lingers 10 s from its second's end, then fades 5 s, while in the set", () => {
    const state = after(["17:32:01", [ICEBERG]]);
    expect(liveLaneMarks(state, ms("17:32:10"))[0]?.opacity).toBe(1);
    expect(liveLaneMarks(state, ms("17:32:13") + 500)[0]?.opacity).toBeCloseTo(1 - 0.5 * (1 - FADE_FLOOR));
    expect(liveLaneMarks(state, ms("17:32:16"))).toEqual([]);
  });

  it("a state stays at full strength while in the set", () => {
    const state = after(["17:32:01", [TEST]]);
    expect(liveLaneMarks(state, ms("17:40:00"))[0]?.opacity).toBe(1);
  });

  it("a mark whose id disappears fades over 5 s from the first message without it, then is gone", () => {
    const state = after(["17:32:01", [TEST, AREA]], ["17:32:02", [AREA]]);
    expect(state.gone.has(TEST.id)).toBe(true);
    const fading = (t: number) => liveLaneMarks(state, t).find((m) => m.id === `live:${TEST.id}`)?.opacity;
    expect(fading(ms("17:32:02"))).toBe(1);
    expect(fading(ms("17:32:04") + 500)).toBeCloseTo(1 - 0.5 * (1 - FADE_FLOOR));
    expect(fading(ms("17:32:07"))).toBeUndefined();
    // the next message after the fade drops it
    const later = applyLive(state, data([AREA]), ms("17:32:08"), 0);
    expect(later.gone.size).toBe(0);
    // it stays in the history, for the strip
    expect(later.history.has(TEST.id)).toBe(true);
  });

  it("a gone event already fading keeps the fainter of its two fades", () => {
    const state = after(["17:32:01", [ICEBERG]], ["17:32:13", []]);
    // its own fade at 17:32:13 is 0.4 in; the leave fade has just begun
    expect(liveLaneMarks(state, ms("17:32:13"))[0]?.opacity).toBeCloseTo(1 - 0.4 * (1 - FADE_FLOOR));
  });

  it("an id that comes back stops fading", () => {
    const state = after(["17:32:01", [TEST]], ["17:32:02", []], ["17:32:03", [TEST]]);
    expect(state.gone.size).toBe(0);
    expect(liveLaneMarks(state, ms("17:32:09"))).toHaveLength(1);
  });

  it("drops to 50 % in one step under reduced motion", () => {
    const state = after(["17:32:01", [TEST]], ["17:32:02", []]);
    expect(liveLaneMarks(state, ms("17:32:03"), true)[0]?.opacity).toBe(REDUCED_OPACITY);
  });

  it("the detector turned off: every mark fades", () => {
    const state = after(["17:32:01", [TEST, AREA]], ["17:32:02", [], { enabled: false }]);
    expect(liveLaneMarks(state, ms("17:32:03")).map((m) => m.id).sort()).toEqual([`live:${AREA.id}`, `live:${TEST.id}`]);
  });
});

describe("the heartbeat", () => {
  it("waits for the first check", () => {
    expect(heartbeat(NO_LIVE, 1_000)).toEqual({ state: "waiting", age: null, text: "waiting for the detector's first check" });
  });

  it("is quiet with no mark and live with some: \"last checked N s ago\"", () => {
    const quiet = applyLive(NO_LIVE, data([]), ms("17:32:01"), 10_000);
    expect(heartbeat(quiet, 12_400)).toEqual({ state: "quiet", age: 2, text: "quiet · last checked 2 s ago" });
    const live = applyLive(NO_LIVE, data([TEST]), ms("17:32:01"), 10_000);
    expect(heartbeat(live, 10_000).text).toBe("live · last checked 0 s ago");
  });

  it("is stale (amber) when the last check is older than 5 s, by the page's clock", () => {
    const state = applyLive(NO_LIVE, data([]), ms("17:32:01"), 10_000);
    expect(heartbeat(state, 15_000).state).toBe("quiet");
    expect(heartbeat(state, 15_100)).toEqual({ state: "stale", age: 5, text: "stale · last checked 5 s ago" });
    // a check already old when it was sent counts too
    const old = applyLive(NO_LIVE, data([], { checked_at: at("17:31:55") }), ms("17:32:01"), 10_000);
    expect(heartbeat(old, 10_000).state).toBe("stale");
  });

  it("is stale when the flow the detector read is old, or none was read", () => {
    const state = applyLive(NO_LIVE, data([], { flow_age: 12.4 }), ms("17:32:01"), 0);
    expect(heartbeat(state, 0).text).toBe("stale · flow 12 s old · last checked 0 s ago");
    const none = applyLive(NO_LIVE, data([], { flow_age: null, second: null }), ms("17:32:01"), 0);
    expect(heartbeat(none, 0).text).toBe("stale · no flow read yet · last checked 0 s ago");
  });

  it("says \"detector off\" when enabled is false", () => {
    const state = applyLive(NO_LIVE, data([], { enabled: false }), ms("17:32:01"), 0);
    expect(heartbeat(state, 60_000)).toMatchObject({ state: "off", text: "detector off" });
  });
});

describe("the strip and the pause", () => {
  it("lists each live mark seen once, at the time it began, merged newest first with the day's", () => {
    const state = after(["17:32:01", [ICEBERG, TEST]], ["17:32:02", [ICEBERG]]);
    const live = liveEntries(state);
    expect(live.map((e) => [e.id, e.title, e.glyph])).toEqual([
      ["live:I-a-1", "Iceberg?", "◇"],
      ["live:L-support-1-463440", "Support tested", "┆"],
    ]);
    const level: StripEntry = { id: "a:level", time: at("17:31:55"), glyph: "┃", title: "Support defended", price: 46_344, evidence: "", announce: true };
    expect(mergeEntries([level], live, 20).map((e) => e.id)).toEqual(["live:L-support-1-463440", "a:level", "live:I-a-1"]);
    expect(mergeEntries([level], live, 2)).toHaveLength(2);
  });

  it("queues the live marks that come while paused", () => {
    const before = liveEntries(after(["17:32:01", [TEST]]));
    const known = new Set(before.map((e) => e.id));
    const now = liveEntries(after(["17:32:01", [TEST]], ["17:32:02", [TEST, ICEBERG]]));
    expect([...queuedWhilePaused(now, known)]).toEqual(["live:I-a-1"]);
  });
});

describe("the tapes", () => {
  it("marks ▣ on the sells of a live absorption and ◇ on the buys that hit an iceberg", () => {
    const tape = withLiveTape(NO_TAPE_SHADOW, after(["17:32:01", [ICEBERG, ABSORPTION]]));
    expect(isAbsorbed(print("in", "17:31:58", 46_340, "sell"), tape)).toBe(true);
    expect(isAbsorbed(print("early", "17:31:50", 46_340, "sell"), tape)).toBe(false);
    expect(isIceberg(print("hit", "17:31:55", 46_500, "buy"), tape)).toBe(true);
    expect(isIceberg(print("side", "17:31:55", 46_500, "sell"), tape)).toBe(false);
    expect(isIceberg(print("off", "17:31:55", 46_510, "buy"), tape)).toBe(false);
  });
});

describe("the flow store", () => {
  const message = (marks: ShadowLiveMark[], ts: string, over: Partial<ShadowLiveData> = {}) =>
    JSON.stringify({ v: 1, type: "shadow", asset: "BTC", ts: at(ts), data: data(marks, over) });

  it("reads a shadow message and keeps its marks, with when it came", () => {
    let clock = 500;
    const store = new FlowStore(undefined, () => clock);
    const parsed = parseFlowMessage(message([ICEBERG, ABSORPTION, TEST, AREA], "17:32:01"));
    expect(parsed.ok).toBe(true);
    if (parsed.ok) store.apply(parsed.message);
    expect(store.live.data?.marks).toHaveLength(4);
    expect(store.live.receivedAt).toBe(500);
    clock = 2_500;
    const next = parseFlowMessage(message([AREA], "17:32:02"));
    if (next.ok) store.apply(next.message);
    expect([...store.live.gone.keys()].sort()).toEqual([ABSORPTION.id, ICEBERG.id, TEST.id].sort());
    expect(store.serverNow).toBe(ms("17:32:02"));
  });

  it("refuses a malformed shadow message", () => {
    const bad = JSON.stringify({ v: 1, type: "shadow", asset: "BTC", ts: at("17:32:01"), data: { ...data([]), marks: [{ id: 1 }] } });
    expect(parseFlowMessage(bad)).toMatchObject({ ok: false, reason: "malformed" });
  });
});
