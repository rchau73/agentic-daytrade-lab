import { afterEach, describe, expect, it, vi } from "vitest";
import type { RangeChange, RangesPreview, SideRangeWidths } from "../schema";
import { ManualApi, SESSION_API } from "./manualDesk";
import {
  changeText,
  notNumbers,
  parseAll,
  parseWidth,
  previewTitle,
  previewWalls,
  problemFor,
  rangeText,
  Refused,
  refusalText,
  resetConsequence,
  sameWidths,
  SAVE_CONSEQUENCE,
  saveWidths,
  sourceText,
  toText,
  widthText,
} from "./rangeSettings";

const DEFAULT = { quiet: 0.1, normal: 0.2, high: 0.3 };
const BOTH: SideRangeWidths = { call: DEFAULT, put: DEFAULT };
const PUT_QUIET: SideRangeWidths = { call: DEFAULT, put: { ...DEFAULT, quiet: 0.15 } };

describe("what the owner types (#166)", () => {
  it("reads numbers, a comma as the decimal point, and nothing else", () => {
    expect(parseWidth("0.15")).toBe(0.15);
    expect(parseWidth(" 0,15 ")).toBe(0.15);
    expect(parseWidth(".2")).toBe(0.2);
    expect(parseWidth("3")).toBe(3);
    for (const bad of ["", "abc", "0.1.2", "-0.1", "1e2", "0."]) expect(parseWidth(bad)).toBeNull();
  });

  it("gives the six widths only when each is a number, and names the others", () => {
    const text = toText(BOTH);
    expect(text.put.quiet).toBe("0.10");
    expect(parseAll(text)).toEqual(BOTH);
    const typed = { ...text, put: { ...text.put, quiet: "0.15" } };
    expect(parseAll(typed)).toEqual(PUT_QUIET);
    const typo = { ...text, call: { ...text.call, normal: "x" } };
    expect(parseAll(typo)).toBeNull();
    expect(notNumbers(typo)).toEqual(["call-normal"]);
  });

  it("shows widths with two decimals at least", () => {
    expect(widthText(0.1)).toBe("0.10");
    expect(widthText(0.125)).toBe("0.125");
    expect(widthText(2)).toBe("2.00");
  });

  it("knows when nothing changed", () => {
    expect(sameWidths(BOTH, { call: { ...DEFAULT }, put: { ...DEFAULT } })).toBe(true);
    expect(sameWidths(BOTH, PUT_QUIET)).toBe(false);
  });
});

describe("the refusals (Scenario: a bad value is refused)", () => {
  const problems = [
    { side: "call" as const, field: "normal" as const, message: "call normal 3 % is not above 0 and at most 2 %" },
    { side: "put" as const, field: "order" as const, message: "put: not quiet <= normal <= high" },
  ];

  it("says at most 2 % next to the input the server refused", () => {
    const problem = problemFor(problems, "call", "normal");
    expect(problem).not.toBeNull();
    expect(refusalText(problem!)).toBe("Call normal: above 0 and at most 2 %.");
    expect(problemFor(problems, "put", "normal")).toBeNull();
    expect(refusalText(problemFor(problems, "put", "order")!)).toContain("quiet ≤ normal ≤ high");
  });

  it("turns a 422 into a refusal with the server's problems", async () => {
    const first = problems[0]!;
    const detail = { message: first.message, problems: [first] };
    // #382: the save goes through ManualApi, so its session call is answered first
    const fetcher = vi.fn(async (url: string, init?: RequestInit) =>
      url === SESSION_API && init?.method !== "PUT"
        ? new Response(JSON.stringify({ token: "t1" }), { status: 200 })
        : new Response(JSON.stringify({ detail }), { status: 422 }),
    );
    const saving = saveWidths(BOTH, new ManualApi(fetcher));
    await expect(saving).rejects.toBeInstanceOf(Refused);
    await saving.catch((error: Refused) => {
      expect(error.message).toContain("at most 2 %");
      expect(error.problems).toEqual([first]);
    });
    const [url, init] = fetcher.mock.calls[1]!;
    expect(url).toBe("/api/settings/ranges");
    expect(init?.method).toBe("PUT");
    expect(JSON.parse(init?.body as string)).toEqual(BOTH); // only the six widths
  });

  afterEach(() => vi.unstubAllGlobals());
});

describe("the page's words", () => {
  it("names the source with when and by whom", () => {
    expect(sourceText({ source: "env", changed_at: null, by: null })).toContain("env widths");
    expect(sourceText({ source: "file", changed_at: "2026-12-19T14:00:00.000Z", by: "Settings page" })).toBe(
      "the settings file, changed 19/12 11:00 BRT by Settings page",
    );
  });

  it("says the consequences, not 'Are you sure?'", () => {
    expect(SAVE_CONSEQUENCE).toBe(
      "Applies from the next minute to new wall rows; ranges already recorded and open trades keep theirs.",
    );
    expect(resetConsequence(BOTH)).toContain("quiet 0.10, normal 0.20, high 0.30 % on both sides");
  });

  it("writes a change as old → new", () => {
    const change: RangeChange = {
      at: "2026-12-19T14:00:00.000Z",
      by: "Settings page",
      old: BOTH,
      old_source: "env",
      new: PUT_QUIET,
      new_source: "file",
    };
    expect(changeText(change)).toBe("put quiet 0.10 → 0.15 % (env → file)");
    expect(changeText({ ...change, old: PUT_QUIET, new: BOTH, old_source: "file", new_source: "env" })).toBe(
      "back to the env widths (put quiet 0.15 → 0.10 %)",
    );
  });

  it("titles the preview with today's day type and each side's width (Scenario: the preview)", () => {
    const preview: RangesPreview = {
      day: "2026-12-19",
      day_type: "quiet",
      call_pct: 0.1,
      put_pct: 0.15,
      walls_at: "2026-12-19T13:59:00.000Z",
      ranges: [],
      problems: [],
    };
    expect(previewTitle(preview)).toBe("Today 2026-12-19 (UTC) is a quiet day: call ± 0.10 %, put ± 0.15 %.");
    expect(previewTitle({ ...preview, call_pct: null })).toContain("call refused");
    expect(previewWalls(preview)).toBe("For the walls of 10:59:00 BRT, the latest row.");
    expect(previewWalls({ ...preview, walls_at: null })).toContain("No wall row today yet");
    expect(rangeText(45_931, 46_069)).toBe("45,931.0–46,069.0");
    expect(rangeText(null, null)).toBe("–");
  });
});
