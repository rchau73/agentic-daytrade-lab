// #257: which chart draws the anchored volume profile: the 30 s and 5 min charts, never the 15 min
// or 1 h ones.
import { describe, expect, it } from "vitest";
import type { Timeframe } from "../schema";
import { chartSetup, drawsManual, drawsProfile } from "./setup";

describe("chartSetup", () => {
  it.each<[Timeframe, boolean]>([
    ["30s", true],
    ["5m", true],
    ["15m", false],
    ["1h", false],
  ])("the %s chart draws the volume profile: %s", (tf, on) => {
    expect(chartSetup(tf, tf === "30s" || tf === "5m", on).profile).toBe(on);
    expect(drawsProfile(tf)).toBe(on);
  });

  it("keeps each chart's step, span, name and time axis", () => {
    expect(chartSetup("30s", true, true)).toEqual({
      panes: true,
      delta: true,
      seconds: true,
      signals: true,
      openSpan: 3600,
      step: 30,
      name: "30s",
      profile: true,
      manual: true,
    });
    expect(chartSetup("5m", true, true)).toMatchObject({ seconds: false, openSpan: 6 * 3600, step: 300, profile: true });
    expect(chartSetup("1h", false, false)).toMatchObject({ seconds: false, step: 3600, profile: false });
  });

  // #270: manual trading on the 5 min and 30 s charts only
  it.each<[Timeframe, boolean]>([
    ["30s", true],
    ["5m", true],
    ["15m", false],
    ["1h", false],
  ])("the %s chart takes manual orders: %s", (tf, on) => {
    expect(chartSetup(tf, true, true).manual).toBe(on);
    expect(drawsManual(tf)).toBe(on);
  });
});
