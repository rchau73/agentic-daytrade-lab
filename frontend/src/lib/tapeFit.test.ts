// #397: the T&T tapes fill their panel: rows from the box's height, columns stretched to its
// width, never under the minimums measured from the text; the time gives way first.
import { describe, expect, it } from "vitest";
import {
  DEFAULT_MINS,
  drawnRows,
  fitTape,
  minsAt,
  TAPE_SAMPLES,
  tapeColumns,
  tapeMins,
  tapeWidths,
  cutTime,
  timeHeader,
  timeText,
  toPercents,
  visibleRows,
  type MeasureText,
} from "./tapeFit";

const sum = (xs: readonly number[]) => xs.reduce((a, b) => a + b, 0);
/** A monospace-ish font: 7 px a character, bold 10 % wider. */
const mono: MeasureText = (text, weight) => text.length * 7 * (weight >= 700 ? 1.1 : 1);
/** A font about 10 % wider (CI's DejaVu Sans against macOS's). */
const wide: MeasureText = (text, weight) => mono(text, weight) * 1.1;

describe("the rows from the box's height", () => {
  it("are the whole rows under the header row", () => {
    // the #113 boxes: 15 and 30 rows and a header, 2 px for the borders
    expect(visibleRows(16 * 20 + 2, 20)).toBe(15);
    expect(visibleRows(31 * 20 + 2, 20)).toBe(30);
    // a partial row is not counted
    expect(visibleRows(16 * 20 + 19, 20)).toBe(15);
  });

  it("Scenario: taller panel, more rows: 200 px taller, 10 more rows of 20 px", () => {
    const n = visibleRows(240, 20);
    expect(visibleRows(440, 20)).toBe(n + 200 / 20);
  });

  it("are none for a box not laid out yet, or too small for its header", () => {
    expect(visibleRows(0, 20)).toBe(0);
    expect(visibleRows(15, 20)).toBe(0);
    expect(visibleRows(Number.NaN, 20)).toBe(0);
    expect(visibleRows(300, 0)).toBe(0);
  });

  it("draw at least the usual 60, and twice the box's rows in a taller box", () => {
    expect(drawnRows(15, 60)).toBe(60);
    expect(drawnRows(0, 60)).toBe(60);
    expect(drawnRows(45, 60)).toBe(90);
    expect(drawnRows(-3, 60)).toBe(60);
  });
});

describe("the columns' minimums", () => {
  it("are measured from the text with the cells' padding, rounded up", () => {
    const mins = tapeMins(mono);
    expect(mins.min.time).toBe(Math.ceil(10 * 7 + TAPE_SAMPLES.time.pad));
    expect(mins.min.price).toBe(Math.ceil(8 * 7 + TAPE_SAMPLES.price.pad));
    expect(mins.min.btc).toBe(Math.ceil(6 * 7 * 1.1 + TAPE_SAMPLES.btc.pad));
    // the time cut short: "23:31:07", then "23:31"
    expect(mins.timeSeconds).toBe(Math.ceil(8 * 7 + TAPE_SAMPLES.time.pad));
    expect(mins.timeMinutes).toBe(Math.ceil(5 * 7 + TAPE_SAMPLES.time.pad));
    // the glyphs, measured too: their columns at least the glyph and 4 px, 16 and 20 usually
    expect(mins.sideGlyph).toBe(7);
    expect(mins.laneGlyph).toBe(7);
    expect(mins.min.side).toBe(16);
    expect(mins.min.lane).toBe(20);
    const big = tapeMins((text, weight) => (text.length === 1 && text !== "8" ? 18 : mono(text, weight)));
    expect(big.min.side).toBe(22);
    expect(big.min.lane).toBe(22);
  });

  it("grow with a wider font", () => {
    const a = tapeMins(mono);
    const b = tapeMins(wide);
    for (const c of ["time", "price", "btc"] as const) expect(b.min[c]).toBeGreaterThan(a.min[c]);
  });
});

describe("a tape's layout", () => {
  const columns = tapeColumns(true);
  const total = sum(columns.map((c) => DEFAULT_MINS.min[c]));
  const glyphs = DEFAULT_MINS.laneGlyph + DEFAULT_MINS.sideGlyph;
  const text = DEFAULT_MINS.min.time + DEFAULT_MINS.min.price + DEFAULT_MINS.min.btc;

  it("is 12 px with every minimum when they fit, and with the glyphs at their narrowest", () => {
    for (const width of [total + 50, total, glyphs + text]) {
      const layout = fitTape(columns, width);
      expect(layout.fontPx).toBe(12);
      expect(layout.time).toBe("full");
      expect(sum(layout.px)).toBeCloseTo(width);
    }
  });

  it("then a smaller text, in half pixels down to 10 px, the full time and the numbers whole", () => {
    // a narrow tape with the Shadow lane on: 180 px (the hour since 2027-01-01 takes about 20 px)
    const layout = fitTape(columns, 180);
    expect(layout.fontPx).toBeLessThan(12);
    expect(layout.fontPx).toBeGreaterThanOrEqual(10);
    expect(layout.fontPx * 2).toBe(Math.round(layout.fontPx * 2));
    expect(layout.time).toBe("full");
    expect(sum(layout.px)).toBeCloseTo(180);
    columns.forEach((c, i) => {
      if (c === "time" || c === "price" || c === "btc") expect(layout.px[i]).toBeGreaterThanOrEqual(layout.mins.min[c] - 1e-9);
    });
    // the largest size that fits: half a pixel more would not
    const larger = minsAt(DEFAULT_MINS, layout.fontPx + 0.5);
    expect(larger.laneGlyph + larger.sideGlyph + larger.min.time + larger.min.price + larger.min.btc).toBeGreaterThan(180);
  });

  it("on the Cockpit's default narrow tape (about 170 px) keeps the hour and drops only the tenths", () => {
    const layout = fitTape(columns, 170);
    expect(layout.fontPx).toBe(10);
    expect(layout.time).toBe("seconds");
    expect(cutTime("23:31:07.4", layout.time)).toBe("23:31:07");
  });

  it("at 10 px and narrower still: the time cut short, by whole parts", () => {
    const at10 = minsAt(DEFAULT_MINS, 10);
    const tenPx = glyphs + at10.min.time + at10.min.price + at10.min.btc;
    expect(fitTape(columns, tenPx).time).toBe("full");
    const seconds = fitTape(columns, tenPx - 1);
    expect(seconds.fontPx).toBe(10);
    expect(seconds.time).toBe("seconds");
    const minutes = fitTape(columns, tenPx - (at10.min.time - at10.timeSeconds) - 1);
    expect(minutes.time).toBe("minutes");
    expect(minutes.px[3]).toBe(at10.min.price);
    expect(minutes.px[4]).toBe(at10.min.btc);
  });

  it("scales the text's minimums with the size, not the padding or the glyphs", () => {
    const at10 = minsAt(DEFAULT_MINS, 10);
    expect(at10.min.price).toBe(Math.ceil(((57 - TAPE_SAMPLES.price.pad) * 10) / 12 + TAPE_SAMPLES.price.pad));
    expect(at10.min.side).toBe(DEFAULT_MINS.min.side);
    expect(at10.laneGlyph).toBe(DEFAULT_MINS.laneGlyph);
    expect(minsAt(DEFAULT_MINS, 12)).toEqual(DEFAULT_MINS);
  });

  it("with no time column says the time is full", () => {
    expect(fitTape(["price", "btc"], 50).time).toBe("full");
  });
});

describe("the columns' widths", () => {
  it("are side | time | price | BTC, the Shadow lane first when on", () => {
    expect(tapeColumns(false)).toEqual(["side", "time", "price", "btc"]);
    expect(tapeColumns(true)).toEqual(["lane", "side", "time", "price", "btc"]);
  });

  it("Scenario: wider panel, wider columns: fill the width, the numbers take the extra", () => {
    const mins = tapeMins(mono);
    for (const lane of [false, true]) {
      const columns = tapeColumns(lane);
      const a = tapeWidths(columns, 240, mins);
      const b = tapeWidths(columns, 340, mins);
      expect(sum(a)).toBeCloseTo(240);
      expect(sum(b)).toBeCloseTo(340);
      columns.forEach((c, i) => {
        expect(a[i]).toBeGreaterThanOrEqual(mins.min[c] - 1e-9);
        if (c === "side" || c === "lane") expect(b[i]).toBeCloseTo(a[i]!);
        else expect(b[i]!).toBeCloseTo(a[i]! + 100 / 3);
      });
    }
  });

  it("are their minimums exactly at the minimums' sum", () => {
    const columns = tapeColumns(true);
    const total = sum(columns.map((c) => DEFAULT_MINS.min[c]));
    expect(tapeWidths(columns, total)).toEqual(columns.map((c) => DEFAULT_MINS.min[c]));
  });

  it("narrow: the glyphs' margins give way first, then the time's tenths, the numbers keep their minimums", () => {
    const mins = DEFAULT_MINS;
    const columns = tapeColumns(true);
    const total = sum(columns.map((c) => mins.min[c]));
    // the side gives 4 of its 6 px of margin
    expect(tapeWidths(columns, total - 4, mins)).toEqual([20, 12, 69, 57, 53]);
    // the side at its glyph, the lane giving 3 px
    expect(tapeWidths(columns, total - 6 - 3, mins)).toEqual([17, 10, 69, 57, 53]);
    // both glyphs at their narrowest, the time giving 5 px of its tenths
    expect(tapeWidths(columns, total - 6 - 8 - 5, mins)).toEqual([12, 10, 64, 57, 53]);
    // the tenths gone, the seconds giving 2 px
    const tenths = mins.min.time - mins.timeSeconds;
    expect(tapeWidths(columns, total - 6 - 8 - tenths - 2, mins)).toEqual([12, 10, mins.timeSeconds - 2, 57, 53]);
  });

  it("narrower: every step taken, every column in proportion, still the whole width", () => {
    const mins = DEFAULT_MINS;
    const columns = tapeColumns(true);
    const floor = [12, 10, mins.timeMinutes, 57, 53];
    const tiny = tapeWidths(columns, sum(floor) / 2, mins);
    expect(sum(tiny)).toBeCloseTo(sum(floor) / 2);
    floor.forEach((w, i) => expect(tiny[i]).toBeCloseTo(w / 2));
  });

  it("are nothing for a box of no width", () => {
    expect(sum(tapeWidths(tapeColumns(false), 0))).toBe(0);
  });

  it("cut the time by whole parts, never mid-digit: hh:mm:ss.s, then hh:mm:ss, then hh:mm", () => {
    const mins = DEFAULT_MINS;
    expect(timeText(mins.min.time, mins)).toBe("full");
    expect(timeText(mins.min.time - 1, mins)).toBe("seconds");
    expect(timeText(mins.timeSeconds, mins)).toBe("seconds");
    expect(timeText(mins.timeSeconds - 1, mins)).toBe("minutes");
    expect(timeText(0, mins)).toBe("minutes");
    expect(cutTime("23:31:07.4", "full")).toBe("23:31:07.4");
    expect(cutTime("23:31:07.4", "seconds")).toBe("23:31:07");
    expect(cutTime("23:31:07.4", "minutes")).toBe("23:31");
    expect(timeHeader("seconds")).toBe("hh:mm:ss");
    expect(timeHeader("minutes")).toBe("hh:mm");
  });

  it("are drawn as percentages of their sum", () => {
    expect(toPercents([50, 150])).toEqual(["25.000%", "75.000%"]);
    expect(toPercents([0, 0])).toEqual(["50.000%", "50.000%"]);
  });
});
