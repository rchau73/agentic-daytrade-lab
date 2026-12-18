import { describe, expect, it } from "vitest";
import { dayRange, formatSigma, NO_SIGMA } from "./dayRange";
import { sigma } from "./fixtures";

describe("the day's range card", () => {
  it("1σ in USD, the 68 % and 95 % ranges, and where the price is now in σ", () => {
    expect(dayRange(sigma(), 99_000)).toEqual({
      sd: 2_000,
      iv: 0.4,
      r68: [98_000, 102_000],
      r95: [96_000, 104_000],
      now: -0.5,
    });
    expect(dayRange(sigma(), null)?.now).toBeNull();
    expect(formatSigma(-0.5)).toBe("−0.50σ");
    expect(formatSigma(1.234)).toBe("+1.23σ");
  });

  it("State: no σ today has its copy", () => {
    expect(NO_SIGMA).toBe("No day σ: the 0DTE chain had no IV at 21:00 BRT (00:00 UTC)");
  });
});
