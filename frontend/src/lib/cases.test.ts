// "I'd take this" (#203): the form's prefill and checks, and the ★ markers, on the server's own
// answers (src/lib/cases.fixture.json: tests/test_cases.py checks it is what the server sends).
import { describe, expect, it } from "vitest";
import type { CandleData, CaseData, CaseList, WallsData } from "../schema";
import {
  caseBar,
  caseMarkers,
  caseMoment,
  caseTooltip,
  draftOf,
  draftProblems,
  newDraft,
  nextWall,
  parsePrice,
  planWords,
  toInput,
  wallsAt,
  type CaseDraft,
} from "./cases";
import fixture from "./cases.fixture.json";

const LIST = fixture.list as CaseList;
const [CASE] = LIST.cases as [CaseData];

const CANDLE: CandleData = {
  tf: "30s",
  start: "2026-12-20T03:08:30.000Z",
  open: 46_180,
  high: 46_262,
  low: 46_129.5,
  close: 46_250,
  volume: 1e6,
  buy_volume: 6e5,
  sell_volume: 4e5,
  volume_btc: 21.6,
  closed: true,
};

function walls(at: string, call: number[], put: number[]): WallsData {
  const ranked = (strikes: number[]) =>
    strikes.map((wall, i) => ({ rank: i + 1, wall, low: wall - 50, high: wall + 50, oi: null, gex: null }));
  return {
    computed_at: at,
    expiry: null,
    regime: "negative",
    flip: null,
    call: ranked(call),
    put: ranked(put),
    stable_strong: null,
    stable_safe: null,
  };
}

const WALLS = [
  walls("2026-12-20T03:00:00.000Z", [47_000, 48_000], [46_000, 45_500]),
  walls("2026-12-20T03:08:00.000Z", [46_666.5, 47_000], [46_000, 45_000]),
  walls("2026-12-20T03:10:00.000Z", [46_500], [46_200]), // after the candle's close: never read
];

describe("Scenario: the owner tags 2026-12-20 03:08:30 UTC as long with a note", () => {
  it("is drawn as a ★ under the 30 s candle it tagged and under the 5 min candle holding it", () => {
    expect(CASE.candle).toBe("2026-12-20T03:08:30.000Z");
    expect(CASE.side).toBe("long");
    const at = (iso: string) => Date.parse(iso) / 1000;
    const thirty = caseMarkers([CASE], 30, null);
    expect(thirty).toEqual([
      expect.objectContaining({ time: at("2026-12-20T03:08:30Z"), text: "★", position: "belowBar", shape: "arrowUp" }),
    ]);
    const five = caseMarkers([CASE], 300, null);
    expect(five).toEqual([expect.objectContaining({ time: at("2026-12-20T03:05:00Z"), text: "★" })]);
    expect(caseMarkers([CASE], 900, null)[0]?.time).toBe(at("2026-12-20T03:00:00Z"));
    expect(caseMarkers([CASE], 3600, null)[0]?.time).toBe(at("2026-12-20T03:00:00Z"));
  });

  it("is drawn only where the chart has the bar", () => {
    expect(caseMarkers([CASE], 30, new Set([1, 2, 3]))).toEqual([]);
  });

  it("a short is a ★ over the bar, pointing down", () => {
    const [marker] = caseMarkers([{ ...CASE, side: "short" }], 30, null);
    expect(marker).toEqual(expect.objectContaining({ position: "aboveBar", shape: "arrowDown" }));
  });

  it("names the case, its plan and its note on hover, in BRT", () => {
    expect(caseTooltip(CASE)).toBe(
      "My case · ▲ Long · the 30 s candle of 20/12 00:08:30 BRT · entry 46,250.0 · stop 46,129.0 · " +
        "target 46,666.5 · “exactly the type of market condition I want to catch”",
    );
  });

  it("a 5 min case's moment is its candle's close: the 30 s bar that closes then", () => {
    const five = { tf: "5m" as const, candle: "2026-12-20T03:05:00.000Z" };
    expect(caseMoment(five)).toBe(Date.parse("2026-12-20T03:10:00Z") / 1000);
    expect(caseBar(five, 30)).toBe(Date.parse("2026-12-20T03:09:30Z") / 1000);
    expect(caseBar(five, 300)).toBe(Date.parse("2026-12-20T03:05:00Z") / 1000);
  });
});

describe("the form's prefill", () => {
  it("a long: the close, a tick under the low, the next wall above (known at the close)", () => {
    expect(wallsAt(WALLS, Date.parse("2026-12-20T03:09:00Z") / 1000)?.computed_at).toBe("2026-12-20T03:08:00.000Z");
    expect(newDraft("long", CANDLE, WALLS)).toEqual({
      tf: "30s",
      candle: "2026-12-20T03:08:30.000Z",
      side: "long",
      entry: "46250.0",
      stop: "46129.0",
      target: "46666.5",
      note: "",
    });
  });

  it("a short: a tick over the high, the next wall below", () => {
    expect(newDraft("short", CANDLE, WALLS)).toEqual(expect.objectContaining({ stop: "46262.5", target: "46000.0" }));
  });

  it("no wall known: no target", () => {
    expect(newDraft("long", CANDLE, []).target).toBe("");
    expect(nextWall("long", 50_000, WALLS[0] ?? null)).toBeNull();
  });
});

describe("the form's checks", () => {
  const draft: CaseDraft = draftOf(CASE);

  it("the saved case is valid and goes back as the server took it", () => {
    expect(draftProblems(draft)).toEqual([]);
    expect(toInput(draft)).toEqual({
      tf: "30s",
      candle: CASE.candle,
      side: "long",
      entry: 46_250,
      stop: 46_129,
      target: 46_666.5,
      note: CASE.note,
    });
  });

  it("refuses a stop on the wrong side, a target on the wrong side and a non-number", () => {
    expect(draftProblems({ ...draft, stop: "46300" })).toEqual([
      { field: "stop", message: "A long's stop is below its entry." },
    ]);
    expect(draftProblems({ ...draft, side: "short" })).toEqual([
      { field: "stop", message: "A short's stop is above its entry." },
      { field: "target", message: "A short's target is below its entry." },
    ]);
    expect(draftProblems({ ...draft, entry: "abc" })).toEqual([{ field: "entry", message: "Enter a price, like 46250.5." }]);
    expect(draftProblems({ ...draft, note: "x".repeat(501) })).toEqual([
      { field: "note", message: "At most 500 characters." },
    ]);
  });

  it("every price is optional", () => {
    expect(draftProblems({ ...draft, entry: "", stop: "", target: "" })).toEqual([]);
    expect(toInput({ ...draft, entry: "", stop: " ", target: "" })).toEqual(
      expect.objectContaining({ entry: null, stop: null, target: null }),
    );
  });

  it("reads the owner's ways of typing a price", () => {
    expect(parsePrice("46,250.5")).toBe(46_250.5);
    expect(parsePrice("46250,5")).toBe(46_250.5);
    expect(parsePrice(" 46250 ")).toBe(46_250);
    expect(parsePrice("")).toBeNull();
    expect(parsePrice("4e4")).toBeNaN();
  });

  it("says the stop in bp, the target in R, and the 25 bp minimum the analyst uses", () => {
    expect(planWords(draft)).toBe(
      "Stop 26.2 bp from the entry, target 3.4 R.",
    );
    expect(planWords({ ...draft, stop: "46200" })).toBe(
      "Stop 10.8 bp from the entry, target 8.3 R. The analyst replays it with the 25 bp minimum stop.",
    );
    expect(planWords({ ...draft, stop: "" })).toBe("");
  });
});
