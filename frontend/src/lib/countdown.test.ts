// #410: the candle countdown's formats, its boundaries, the amber last 5 s, the stale case, the
// server's clock and the room the chart leaves for the badge.
import { describe, expect, it } from "vitest";
import { countdown, countdownWords, NO_COUNTDOWN, secondsLeft, serverNowMs, withRoom } from "./countdown";
import { contrast, over } from "./tapeFilters";
import { COUNTDOWN_ALPHA, tokens } from "./tokens";

/** 10:02:19 BRT is 13:02:19 UTC (the issue's first scenario). */
const AT = Date.parse("2026-12-18T13:02:19.000Z");
const BOUNDARY = Date.parse("2026-12-18T13:05:00.000Z");

describe("countdown: the formats", () => {
  it("shows the issue's 02:41 on the 5 min chart and 0:11 on the 30 s chart, white", () => {
    expect(countdown(AT, 300)).toEqual({ text: "02:41", warn: false });
    expect(countdown(AT, 30)).toEqual({ text: "0:11", warn: false });
  });

  it("writes minutes with a leading zero from 1 min, m:ss under it, h:mm:ss from 1 h", () => {
    expect(countdown(AT, 900).text).toBe("12:41"); // 15 min: to 13:15
    expect(countdown(AT, 3600).text).toBe("0:57:41"); // 1 h: to 14:00
    expect(countdown(AT, 4 * 3600).text).toBe("2:57:41"); // 4 h: to 16:00
    expect(countdown(Date.parse("2026-12-18T13:04:33.000Z"), 300).text).toBe("00:27");
  });

  it("counts any timeframe from its UTC boundary, not from the page's start", () => {
    expect(secondsLeft(Date.parse("2026-12-18T13:59:59.000Z"), 3600)).toBe(1);
    expect(secondsLeft(Date.parse("2026-12-18T00:00:00.000Z"), 3600)).toBe(3600);
  });
});

describe("countdown: the boundaries", () => {
  it("reads the full period exactly at the boundary, and 1 ms after it", () => {
    expect(countdown(BOUNDARY, 300)).toEqual({ text: "05:00", warn: false });
    expect(countdown(BOUNDARY + 1, 300)).toEqual({ text: "05:00", warn: false });
    expect(countdown(BOUNDARY, 30)).toEqual({ text: "0:30", warn: false });
    expect(countdown(BOUNDARY + 1, 30)).toEqual({ text: "0:30", warn: false });
    expect(countdown(BOUNDARY, 3600).text).toBe("0:55:00");
  });

  it("reads 1 s, amber, 1 ms before it", () => {
    expect(countdown(BOUNDARY - 1, 300)).toEqual({ text: "00:01", warn: true });
    expect(countdown(BOUNDARY - 1, 30)).toEqual({ text: "0:01", warn: true });
    expect(countdown(BOUNDARY - 1, 3600)).toEqual({ text: "0:55:01", warn: false }); // 13:05 is no 1 h boundary
  });

  it("holds each second for the whole second (rounded up)", () => {
    expect(countdown(AT + 999, 300).text).toBe("02:41");
    expect(countdown(AT + 1000, 300).text).toBe("02:40");
  });
});

describe("countdown: amber in the last 5 s", () => {
  it("is white at 6 s and amber from 5 s to the last ms", () => {
    const at = (left: number) => countdown(BOUNDARY - left, 30);
    expect(at(6000)).toEqual({ text: "0:06", warn: false });
    expect(at(5001)).toEqual({ text: "0:06", warn: false });
    expect(at(5000)).toEqual({ text: "0:05", warn: true });
    expect(at(4000)).toEqual({ text: "0:04", warn: true });
    expect(at(1)).toEqual({ text: "0:01", warn: true });
  });
});

describe("countdown: stale or no clock", () => {
  it("shows — — and never amber", () => {
    expect(countdown(null, 300)).toEqual({ text: NO_COUNTDOWN, warn: false });
    expect(countdown(Number.NaN, 30)).toEqual({ text: NO_COUNTDOWN, warn: false });
    expect(NO_COUNTDOWN).toBe("— —");
  });

  it("has no hidden label", () => {
    expect(countdownWords(null, 300)).toBeNull();
  });
});

describe("countdownWords", () => {
  it("says the issue's label, in words", () => {
    expect(countdownWords(AT, 300)).toBe("next 5-minute candle in 2 minutes 41 seconds");
    expect(countdownWords(AT, 30)).toBe("next 30-second candle in 11 seconds");
    expect(countdownWords(AT, 3600)).toBe("next 1-hour candle in 57 minutes 41 seconds");
    expect(countdownWords(BOUNDARY, 3600)).toBe("next 1-hour candle in 55 minutes");
    expect(countdownWords(BOUNDARY - 1, 300)).toBe("next 5-minute candle in 1 second");
    expect(countdownWords(Date.parse("2026-12-18T12:00:00.000Z"), 4 * 3600)).toBe("next 4-hour candle in 4 hours");
  });
});

describe("serverNowMs: the server's clock, not this device's", () => {
  it("adds the page's monotonic time since the freshness arrived", () => {
    const fresh = { ts: "2026-12-18T13:02:19.000Z", receivedAt: 5_000 };
    expect(serverNowMs(fresh, 5_000)).toBe(AT);
    expect(serverNowMs(fresh, 7_500)).toBe(AT + 2_500);
  });

  it("is null before the first freshness, or with a bad time; never runs backwards", () => {
    expect(serverNowMs(null, 1)).toBeNull();
    expect(serverNowMs({ ts: "not a time", receivedAt: 0 }, 1)).toBeNull();
    expect(serverNowMs({ ts: "2026-12-18T13:02:19.000Z", receivedAt: 10 }, 5)).toBe(AT);
  });
});

describe("withRoom: the room right of the last bar", () => {
  it("adds empty bars at least the room wide at the new spacing", () => {
    const range = withRoom({ from: 0, to: 71 }, 900, 120); // 72 bars
    const spacing = 900 / (range.to - range.from + 1);
    expect((range.to - 71) * spacing).toBeCloseTo(120, 6);
    expect(range.from).toBe(0);
  });

  it("leaves the range alone when the scale is not wider than the room", () => {
    expect(withRoom({ from: 3, to: 10 }, 100, 120)).toEqual({ from: 3, to: 10 });
    expect(withRoom({ from: 3, to: 10 }, 0, 120)).toEqual({ from: 3, to: 10 });
  });
});

describe("the badge's tokens", () => {
  // what can be under the badge: the chart, its grid, the surface, and any line (white the worst)
  const under = [tokens.chart, tokens.line, tokens.surface, tokens.wall, tokens.open, tokens.vwap, "#FFFFFF", "#000000"];

  it("keeps white and amber digits at 7:1 or more over anything drawn under it", () => {
    for (const base of under) {
      const bg = over(tokens.countdownBg, COUNTDOWN_ALPHA, base);
      expect(contrast(tokens.text, bg), `text over ${base}`).toBeGreaterThanOrEqual(7);
      expect(contrast(tokens.warn, bg), `warn over ${base}`).toBeGreaterThanOrEqual(7);
    }
  });

  it("keeps the dimmed stale text at 4.5:1 or more", () => {
    for (const base of under) {
      expect(contrast(tokens.muted, over(tokens.countdownBg, COUNTDOWN_ALPHA, base))).toBeGreaterThanOrEqual(4.5);
    }
  });
});
