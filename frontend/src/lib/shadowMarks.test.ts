import { afterEach, describe, expect, it, vi } from "vitest";
import type { ShadowDay } from "../schema";
import { bucketOf } from "./book";
import type { Flag } from "./flow";
import type { Print } from "./prints";
import { shadowSignal, shadowTrade, sweepSignal } from "./shadow.fixture";
import { clock } from "./time";
import {
  breakoutWord,
  FADE_FLOOR,
  isAbsorbed,
  laneMarks,
  levelText,
  NO_SEEN,
  offLadder,
  opacityAt,
  placeLane,
  queuedWhilePaused,
  REDUCED_OPACITY,
  selectionText,
  SIGN_TIMING,
  signShort,
  STRIP_MAX,
  stripEntries,
  tapeShadow,
  track,
  withTurns,
  type LaneMark,
} from "./shadowMarks";

// The handoff's example (#182): a support at 46,344 tested twice, score 80, new, with the three
// flow signs, its rejection candle 17:32:00–17:32:30 UTC (14:32 BRT), read 3 s after its close.
const at = (hms: string) => `2026-12-20T${hms}.000Z`;
const ms = (hms: string) => Date.parse(at(hms));

const ABSORPTION = "absorption: 1.21M USD sold into 46,344.0 (2.1x the 30 s average), 540k absorbed, no new low";
const REFILL = "DOM refill: bids at 46,344.0 182k -> 64k -> 171k USD";
const DELTA = "delta turning: sellers 96k USD, then buyers 41k USD in the last 10 s";

const SUPPORT = shadowSignal({
  id: "a",
  time: at("17:32:30"),
  status: "new",
  level: 46_344,
  level_names: ["open -1.5 %"],
  tests: 2,
  test_times: [at("17:21:30"), at("17:31:30")],
  score: 80,
  signs: [
    { name: "absorption", text: ABSORPTION, points: 25 },
    { name: "dom refill", text: REFILL, points: 20 },
    { name: "delta turning", text: DELTA, points: 15 },
  ],
  rejection_start: at("17:32:00"),
  trigger: 46_371.5,
  stop: 46_333,
  target: 46_500,
});

function day(over: Partial<ShadowDay> = {}): ShadowDay {
  return {
    asset: "BTC",
    day: "2026-12-20",
    journal_found: true,
    signals: [SUPPORT],
    trades: [],
    as_of: at("17:32:33"),
    touch_pct: 0.03,
    delta_turn_seconds: 10,
    absorption_volume_ratio: 1.5,
    decisions: [],
    ...over,
  };
}

/** A ladder at group 10: 46,400 down to 46,210, 20 rows. */
const PRICES = Array.from({ length: 20 }, (_, i) => 46_400 - 10 * i);
const rowOf = (price: number) => bucketOf(price, 10, "bid", 0.5);

function print(id: string, time: string, price: number, side: "buy" | "sell" = "sell"): Print {
  return { id, key: id, time: at(time), at: ms(time), side, block: false, first: price, last: price, btc: 1, usd: price, fills: [] };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("the lane's words", () => {
  it("names a defended level with its tests, score and status", () => {
    expect(levelText(SUPPORT)).toBe("S 46,344 · 2 tests · 80 · new");
  });

  it("names a sweep reclaim (#204) with its glyph, how far it swept, score and status", () => {
    expect(levelText(sweepSignal())).toBe("⤴ sweep 98,540 · 2.0 bp · 60 · entered");
    expect(levelText(sweepSignal({ kind: "resistance", status: "new" }))).toBe("⤵ sweep 98,540 · 2.0 bp · 60 · new");
  });

  it("reads the breakout word in a sweep ladder's note too", () => {
    expect(breakoutWord("exit 4 at X5 call wall 47,000 range 46,906.0; no breakout (range 1.1x): the runner exits")).toBe("none");
    expect(breakoutWord("breakout confirmed (range 2x)")).toBe("confirmed");
    expect(breakoutWord("exit 1 at X1 EMA 9 46,400.0")).toBeNull();
  });

  it("shortens the detector's flow signs, keeping its numbers", () => {
    const [absorption, refill, delta] = SUPPORT.signs;
    expect(signShort(absorption!)).toBe("1.21M sold in · 540k absorbed");
    expect(signShort(refill!)).toBe("refill 182k→64k→171k");
    expect(signShort(delta!)).toBe("delta turned · buyers +41k");
    // words it does not read as expected stay the detector's
    expect(signShort({ name: "absorption", text: "absorption: something else", points: 1 })).toBe("something else");
  });
});

describe("linger and fade", () => {
  it("lingers, fades linearly to 15 %, then is gone; one step under reduced motion", () => {
    expect(opacityAt(null, SIGN_TIMING, 1e12)).toBe(1);
    expect(opacityAt(0, SIGN_TIMING, 9_999)).toBe(1);
    expect(opacityAt(0, SIGN_TIMING, 10_000)).toBe(1);
    expect(opacityAt(0, SIGN_TIMING, 12_500)).toBeCloseTo(1 - 0.5 * (1 - FADE_FLOOR));
    expect(opacityAt(0, SIGN_TIMING, 14_999)).toBeCloseTo(FADE_FLOOR, 3);
    expect(opacityAt(0, SIGN_TIMING, 15_000)).toBe(0);
    expect(opacityAt(0, SIGN_TIMING, 12_500, true)).toBe(REDUCED_OPACITY);
  });

  it("a flow sign shows 10 s from its read, fades over 5 s and is gone at 15 s by the server's clock", () => {
    vi.useFakeTimers();
    vi.setSystemTime(ms("17:32:33")); // the server's clock: the read's time
    const seen = track(NO_SEEN, day());
    const absorbed = () => laneMarks(day(), seen, [], Date.now()).find((m) => m.id === "a:sign:absorption");
    expect(absorbed()?.opacity).toBe(1);
    vi.advanceTimersByTime(9_000);
    expect(absorbed()?.opacity).toBe(1);
    vi.advanceTimersByTime(3_500); // 12.5 s: half way through the fade
    expect(absorbed()?.opacity).toBeCloseTo(0.575);
    vi.advanceTimersByTime(2_500); // 15 s
    expect(absorbed()).toBeUndefined();
    // and it is still in the strip
    expect(stripEntries(day()).map((e) => e.title)).toContain("Absorbed");
    // the level stays while it is new
    expect(laneMarks(day(), seen, [], Date.now()).find((m) => m.kind === "level")?.opacity).toBe(1);
  });

  it("a level fades over 5 s from the read that shows it ended; one first seen ended is not shown", () => {
    const first = track(NO_SEEN, day());
    const ended = day({ signals: [{ ...SUPPORT, status: "expired" }], as_of: at("17:34:03") });
    const seen = track(first, ended);
    const level = (now: number) => laneMarks(ended, seen, [], now).find((m) => m.kind === "level");
    expect(level(ms("17:34:03"))?.opacity).toBe(1);
    expect(level(ms("17:34:05") + 500)?.opacity).toBeCloseTo(1 - 0.5 * (1 - FADE_FLOOR));
    expect(level(ms("17:34:08"))).toBeUndefined();
    // a reload that finds it already expired: strip only
    expect(laneMarks(ended, track(NO_SEEN, ended), [], ms("17:34:03")).find((m) => m.kind === "level")).toBeUndefined();
  });

  it("a detection first read long after its time (a reload) is history: strip only", () => {
    const late = day({ as_of: at("17:40:00") });
    const marks = laneMarks(late, track(NO_SEEN, late), [], ms("17:40:00"));
    expect(marks.filter((m) => m.kind === "sign")).toEqual([]);
    expect(marks.find((m) => m.kind === "level")?.text).toBe("S 46,344 · 2 tests · 80 · new"); // still new
  });

  it("the trade's prices stay while the signal waits for its entry, then the open trade's stop and target", () => {
    const seen = track(NO_SEEN, day());
    const waiting = laneMarks(day(), seen, [], ms("17:32:33")).filter((m) => ["trigger", "stop", "target"].includes(m.kind));
    expect(waiting.map((m) => `${m.glyph} ${m.text}`)).toEqual(["▲ trigger 46,371.5", "✕ stop 46,333.0", "◎ target 46,500"]);
    const entered = day({
      signals: [{ ...SUPPORT, status: "entered" }],
      trades: [shadowTrade({ id: "a", status: "open", entry: 46_371.5, entry_time: at("17:33:00"), stop: 46_371.5, target: 46_500, exits: [], result_r: null, result_btc: null })],
      as_of: at("17:33:03"),
    });
    const later = laneMarks(entered, track(seen, entered), [], ms("17:33:03"));
    expect(later.filter((m) => ["trigger", "stop", "target"].includes(m.kind)).map((m) => m.text)).toEqual(["stop 46,371.5", "target 46,500"]);
    const entry = later.find((m) => m.id === "a:entry");
    expect(entry && `${entry.glyph} ${entry.text}`).toBe("▲ entered 46,371.5");
    // a trade event: 8 s + 4 s
    expect(laneMarks(entered, track(seen, entered), [], ms("17:33:15")).find((m) => m.id === "a:entry")).toBeUndefined();
  });

  it("the monitor's pulled/added flags show 3 s, fade over 2 s", () => {
    const flag: Flag = { side: "ask", price: 46_380, kind: "pulled", at: 1_000 };
    const marks = (now: number) => laneMarks(null, NO_SEEN, [flag], now);
    expect(marks(3_999)[0]).toMatchObject({ glyph: "⚑", text: "pulled", opacity: 1 });
    expect(marks(5_000)[0]?.opacity).toBeCloseTo(1 - 0.5 * (1 - FADE_FLOOR));
    expect(marks(6_000)).toEqual([]);
  });
});

describe("placing the marks on the ladder", () => {
  it("puts the level's label on its row, its bracket on the tolerance's rows, the signs near it", () => {
    const marks = laneMarks(day(), track(NO_SEEN, day()), [], ms("17:32:33"));
    const lane = placeLane(marks, PRICES, rowOf);
    expect(lane.cells.get(46_340)?.mark.text).toBe("S 46,344 · 2 tests · 80 · new");
    // 46,344 ± 0.03 % (13.9): 46,330.1–46,357.9, the rows 46,330 to 46,350
    expect([...lane.zone.keys()].sort()).toEqual([46_330, 46_340, 46_350]);
    // the three signs at 46,344 take the nearest free rows; the stop (46,333) took 46,330
    const byRow = new Map([...lane.cells].map(([row, cell]) => [cell.mark.id, row]));
    expect(byRow.get("a:stop")).toBe(46_330);
    expect(byRow.get("a:sign:absorption")).toBe(46_350);
    expect(byRow.get("a:sign:dom refill")).toBe(46_360); // 46,370 has the trigger
    expect(byRow.get("a:sign:delta turning")).toBe(46_320);
    expect(lane.cells.get(46_350)?.moved).toBe(true);
  });

  it("one mark per row: beyond 2 rows away a row shows +N", () => {
    const mark = (id: string): LaneMark => ({ id, kind: "sign", price: 46_300, glyph: "▣", text: id, label: id, opacity: 1 });
    const lane = placeLane(["a", "b", "c", "d", "e", "f", "g"].map(mark), PRICES, rowOf);
    expect(lane.cells.size).toBe(5);
    expect(lane.cells.get(46_300)).toMatchObject({ extra: 2 });
  });

  it("a mark off the ladder is not placed, and a selection off it says where", () => {
    const off: LaneMark = { id: "x", kind: "sign", price: 46_650, glyph: "▣", text: "x", label: "x", opacity: 1 };
    expect(placeLane([off], PRICES, rowOf).cells.size).toBe(0);
    expect(offLadder(46_650, PRICES, rowOf)).toBe("above");
    expect(offLadder(46_100, PRICES, rowOf)).toBe("below");
    expect(offLadder(46_344, PRICES, rowOf)).toBeNull();
  });
});

describe("the event strip", () => {
  const trade = shadowTrade({
    id: "a",
    side: "buy",
    entry: 46_371.5,
    entry_time: at("17:33:00"),
    exits: [
      { time: at("17:40:00"), label: "partial", price: 46_420, fraction: 0.5, r: 2, note: "breakout confirmed (range 1.8x, volume 2.0x, delta +): the runner trails" },
      { time: at("17:55:00"), label: "trail", price: 46_400, fraction: 0.5, r: 1.2, note: null },
    ],
    result_r: 1.6,
  });

  it("lists one entry per mark, newest first, the level read before its signs", () => {
    const entries = stripEntries(day({ signals: [{ ...SUPPORT, status: "entered" }], trades: [trade] }));
    expect(entries.map((e) => `${e.glyph} ${e.title}`)).toEqual([
      "▼ Shadow exit +1.20 R",
      "⇡ Breakout confirmed",
      "▼ Shadow partial +2.00 R",
      "▲ Shadow entry",
      "┃ Support defended",
      "▣ Absorbed",
      "◆ DOM refill",
      "↺ Delta turned",
    ]);
    const level = entries.find((e) => e.id === "a:level")!;
    expect(level.evidence).toBe(
      "open −1.5 % · 2 rejected tests (14:21:30, 14:31:30) · score 80 · entered · trigger 46,371.5 · stop 46,333.0",
    );
    expect(entries.find((e) => e.id === "a:sign:dom refill")?.evidence).toBe("bids at 46,344.0 182k → 64k → 171k USD");
    expect(selectionText(level)).toBe("Support defended · 46,344 · 14:32:30");
  });

  it("lists a sweep reclaim (#204) with its glyph and evidence", () => {
    const [entry] = stripEntries(day({ signals: [sweepSignal()], trades: [] }));
    expect(`${entry!.glyph} ${entry!.title}`).toBe("⤴ Sweep below reclaimed");
    expect(entry!.evidence).toBe(
      `day low −1.85 % · open −1.5 % · swept 2.0 bp below at ${clock("2026-12-18T13:40:30.000Z")} to 98,520.0 · reclaimed by the same candle, close at 94 % of its range · buys 1.86M vs sells 1.49M · score 60 · entered · trigger 98,552.5 · stop 98,306.0`,
    );
    const lane = laneMarks(day({ signals: [sweepSignal()], trades: [] }), NO_SEEN, [], Date.parse("2026-12-18T13:41:05Z"));
    const level = lane.find((m) => m.kind === "level")!;
    expect(level.glyph).toBe("⤴");
    expect(level.label).toBe("Sweep below 98,540.0 reclaimed, score 60, entered");
  });

  it("names an ended level by its status, with its why", () => {
    const skipped = { ...SUPPORT, id: "b", kind: "resistance" as const, status: "skipped" as const, why: "another shadow trade open", signs: [] };
    const [entry] = stripEntries(day({ signals: [skipped] }));
    expect(entry?.title).toBe("Resistance skipped");
    expect(entry?.evidence).toContain("why: another shadow trade open");
    expect(entry?.announce).toBe(false);
  });

  it("keeps the last 20", () => {
    const many = Array.from({ length: 12 }, (_, i) =>
      shadowSignal({ id: `s${i}`, time: new Date(ms("10:00:00") + i * 60_000).toISOString(), signs: SUPPORT.signs.slice(0, 1) }),
    );
    const entries = stripEntries(day({ signals: many }));
    expect(entries).toHaveLength(STRIP_MAX);
    expect(entries[0]?.id).toBe("s11:level");
    expect(entries.at(-1)?.id).toBe("s2:sign:absorption");
  });

  it("queues the detections that came in while paused", () => {
    const before = stripEntries(day());
    const known = new Set(before.map((e) => e.id));
    const after = stripEntries(day({ signals: [SUPPORT, shadowSignal({ id: "n", time: at("17:35:00"), signs: [] })] }));
    expect([...queuedWhilePaused(after, known)]).toEqual(["n:level"]);
    expect(queuedWhilePaused(after, null).size).toBe(0);
  });
});

describe("the tapes", () => {
  it("marks ▣ on the sells into the support during its rejection candle, within its tolerance", () => {
    const tape = tapeShadow(day());
    expect(isAbsorbed(print("in", "17:32:10", 46_340), tape)).toBe(true);
    expect(isAbsorbed(print("edge", "17:32:29", 46_357.5), tape)).toBe(true);
    expect(isAbsorbed(print("buy", "17:32:10", 46_340, "buy"), tape)).toBe(false);
    expect(isAbsorbed(print("far", "17:32:10", 46_360), tape)).toBe(false);
    expect(isAbsorbed(print("before", "17:31:59", 46_340), tape)).toBe(false);
    expect(isAbsorbed(print("after", "17:32:30", 46_340), tape)).toBe(false);
  });

  it("draws the delta turn's line between the prints at the rejection's end − delta_turn_seconds", () => {
    const tape = tapeShadow(day());
    expect(tape.turns).toEqual([
      { id: "a:turn", at: ms("17:32:20"), text: "↺ Delta turned at 14:32:20: sellers 96k USD, then buyers 41k USD in the last 10 s" },
    ]);
    const rows = [print("3", "17:32:25", 46_350), print("2", "17:32:20", 46_345), print("1", "17:32:15", 46_340)];
    expect(withTurns(rows, tape).map((i) => (i.kind === "turn" ? "turn" : i.print.id))).toEqual(["3", "turn", "2", "1"]);
    // a turn older than every row shown has scrolled away
    expect(withTurns(rows.slice(0, 1), tape).map((i) => i.kind)).toEqual(["print"]);
  });
});
