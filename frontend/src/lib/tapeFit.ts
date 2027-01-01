// #397 (owner, 2026-12-28): the T&T tapes fill their panel. "If I resize the windows, the TT
// lines is fixed, It should be adjusted accordingly the windows width and length."
// Height: in a Cockpit panel the rows' box takes the panel's height, so a taller panel shows more
// rows, each keeping its height (`visibleRows`); enough rows are drawn to fill it (`drawnRows`).
// Width: the columns stretch to the box's width (`tapeWidths`), never under their minimums,
// which are measured from the text in the font the browser really uses (`tapeMins`, as the DOM's
// since #392: Linux's fonts are about 10 % wider than macOS's). When the minimums do not fit
// (`fitTape`): first the ▲ ▼ and Shadow glyphs lose their margins; then the text gets smaller,
// to 10 px, as the DOM's does (#390), so the full time (hh:mm:ss.s, #349; the hour added 2027-01-01) still shows in the
// Cockpit's default narrow tapes; then the time gives way, by whole parts (`timeText`), never
// mid-digit: its tenths ("23:31:07"), then its seconds ("23:31"); and only then every column. The
// price and the size stay whole as long as anything else can give.
// Pure: the page measures and passes the numbers in.

/** The tapes' columns, left to right: the Shadow lane (with the "Shadow" switch on), the side's
 * ▲ ▼, hh:mm:ss, the price and the size in BTC. */
export type TapeColumn = "lane" | "side" | "time" | "price" | "btc";

export function tapeColumns(lane: boolean): TapeColumn[] {
  const base: TapeColumn[] = ["side", "time", "price", "btc"];
  return lane ? ["lane", ...base] : base;
}

/** The tapes' font size (px), and the smallest it goes on a narrow tape. */
export const TAPE_FONT_PX = 12;
export const MIN_TAPE_FONT_PX = 10;

/** The widest text each column usually shows, how heavy, and its cell's padding (px): a time
 * (hh:mm:ss.s, `shortTime`), a five-digit price with its decimal, a three-digit size in bold (the big players' tiers). */
export const TAPE_SAMPLES: Record<"time" | "price" | "btc", { text: string; weight: number; pad: number }> = {
  time: { text: "88:88:88.8", weight: 400, pad: 4 },
  price: { text: "88,888.8", weight: 400, pad: 4 },
  btc: { text: "888.88", weight: 700, pad: 8 },
};

/** The time cut short (the row's title keeps the exact time): to its seconds, then its minutes. */
const TIME_SECONDS_SAMPLE = "88:88:88";
const TIME_MINUTES_SAMPLE = "88:88";

/** The glyph columns' usual widths (px), at least their glyphs' (measured) with 4 px around. */
const GLYPH_PX: Record<"lane" | "side", number> = { lane: 20, side: 16 };
/** Their glyphs: ▲ ▼ for the side, the Shadow's ▣ and ◇ marks. */
const GLYPHS: Record<"lane" | "side", readonly string[]> = { lane: ["▣", "◇"], side: ["▲", "▼"] };

/** Measures `text` at `weight` in the tape's font at `TAPE_FONT_PX` (px wide). */
export type MeasureText = (text: string, weight: number) => number;

/** Each column's minimum, where nothing is cut, the glyphs' own widths (as narrow as their
 * columns go), and the time's two shorter widths (px). */
export interface TapeMins {
  min: Record<TapeColumn, number>;
  laneGlyph: number;
  sideGlyph: number;
  /** "23:31:07", the tenths cut. */
  timeSeconds: number;
  /** "31", the seconds cut too. */
  timeMinutes: number;
}

/** Without a measure (tests with no layout): about macOS's system font at 12 px. */
export const DEFAULT_MINS: TapeMins = {
  min: { lane: 20, side: 16, time: 69, price: 57, btc: 53 },
  laneGlyph: 12,
  sideGlyph: 10,
  timeSeconds: 56,
  timeMinutes: 36,
};

/** The minimums measured from the text, rounded up to the pixel. */
export function tapeMins(measure: MeasureText): TapeMins {
  const text = (key: keyof typeof TAPE_SAMPLES) => {
    const s = TAPE_SAMPLES[key];
    return Math.ceil(measure(s.text, s.weight) + s.pad);
  };
  const time = text("time");
  const price = text("price");
  const btc = text("btc");
  const cut = (sample: string) => Math.ceil(measure(sample, TAPE_SAMPLES.time.weight) + TAPE_SAMPLES.time.pad);
  const timeSeconds = Math.min(time, cut(TIME_SECONDS_SAMPLE));
  const glyph = (key: "lane" | "side") => Math.ceil(Math.max(...GLYPHS[key].map((g) => measure(g, 400))));
  const laneGlyph = glyph("lane");
  const sideGlyph = glyph("side");
  return {
    min: { lane: Math.max(GLYPH_PX.lane, laneGlyph + 4), side: Math.max(GLYPH_PX.side, sideGlyph + 4), time, price, btc },
    laneGlyph,
    sideGlyph,
    timeSeconds,
    timeMinutes: Math.min(timeSeconds, cut(TIME_MINUTES_SAMPLE)),
  };
}

/** How the width past the minimums is shared: the three numbers stretch, the glyphs do not. */
const STRETCH: Record<TapeColumn, number> = { lane: 0, side: 0, time: 1, price: 1, btc: 1 };

/** The steps the columns give way by when the minimums do not fit, in order: each column down to
 * a floor (px). */
function giveSteps(mins: TapeMins): [TapeColumn, number][] {
  return [
    ["side", mins.sideGlyph],
    ["lane", mins.laneGlyph],
    ["time", mins.timeSeconds],
    ["time", mins.timeMinutes],
  ];
}

/** The minimums at a smaller font: the text's width scales with the size, the cells' padding
 * and the glyph columns do not. */
export function minsAt(mins: TapeMins, fontPx: number): TapeMins {
  const k = fontPx / TAPE_FONT_PX;
  const scale = (px: number, pad: number) => Math.ceil((px - pad) * k + pad);
  const timePad = TAPE_SAMPLES.time.pad;
  return {
    ...mins,
    min: {
      ...mins.min,
      time: scale(mins.min.time, timePad),
      price: scale(mins.min.price, TAPE_SAMPLES.price.pad),
      btc: scale(mins.min.btc, TAPE_SAMPLES.btc.pad),
    },
    timeSeconds: scale(mins.timeSeconds, timePad),
    timeMinutes: scale(mins.timeMinutes, timePad),
  };
}

/** A tape's layout: its font size, its columns' widths (px) and minimums at that size, and how
 * much of the time shows. */
export interface TapeLayout {
  fontPx: number;
  px: number[];
  mins: TapeMins;
  time: TimeText;
}

/** The layout of a table `tablePx` wide: at 12 px when the minimums fit with the glyphs at their
 * narrowest, else at the largest size (in half pixels, to 10 px) where they fit, else at 10 px
 * with the time cut short (`tapeWidths`). */
export function fitTape(columns: readonly TapeColumn[], tablePx: number, mins: TapeMins = DEFAULT_MINS): TapeLayout {
  const fits = (m: TapeMins) =>
    columns.reduce((a, c) => a + (c === "side" ? m.sideGlyph : c === "lane" ? m.laneGlyph : m.min[c]), 0) <= tablePx;
  let fontPx = TAPE_FONT_PX;
  while (fontPx > MIN_TAPE_FONT_PX && !fits(minsAt(mins, fontPx))) fontPx -= 0.5;
  const at = fontPx === TAPE_FONT_PX ? mins : minsAt(mins, fontPx);
  const px = tapeWidths(columns, tablePx, at);
  const time = columns.indexOf("time");
  return { fontPx, px, mins: at, time: time < 0 ? "full" : timeText(px[time] ?? 0, at) };
}

/** The columns' widths (px) for a table `tablePx` wide; they always sum to `tablePx`.
 * Wide enough: each its minimum, the rest shared by the numbers. Narrower: the columns give
 * way by `giveSteps`; past that every column shrinks in proportion (the row's title still has
 * every value). */
export function tapeWidths(columns: readonly TapeColumn[], tablePx: number, mins: TapeMins = DEFAULT_MINS): number[] {
  const min = columns.map((c) => mins.min[c]);
  const sumMin = min.reduce((a, b) => a + b, 0);
  if (tablePx >= sumMin) {
    const weights = columns.map((c) => STRETCH[c]);
    const sumWeights = weights.reduce((a, b) => a + b, 0);
    if (sumWeights === 0) return min.map((m) => (m * tablePx) / sumMin);
    return min.map((m, i) => m + ((tablePx - sumMin) * (weights[i] ?? 0)) / sumWeights);
  }
  const out = [...min];
  let short = sumMin - tablePx;
  for (const [column, floor] of giveSteps(mins)) {
    const i = columns.indexOf(column);
    const now = out[i];
    if (i < 0 || now === undefined) continue;
    const give = Math.max(0, Math.min(short, now - floor));
    out[i] = now - give;
    short -= give;
    if (short <= 0) return out;
  }
  const sumSoft = out.reduce((a, b) => a + b, 0);
  return out.map((w) => (w * Math.max(0, tablePx)) / sumSoft);
}

/** The rows of `rowPx` a box `boxPx` tall shows whole under its header row of the same height;
 * never fewer than none. */
export function visibleRows(boxPx: number, rowPx: number): number {
  if (!(boxPx > 0) || !(rowPx > 0)) return 0;
  return Math.max(0, Math.floor(boxPx / rowPx) - 1);
}

/** The rows drawn: at least `floor` (the tapes' usual 60, scrolled past the box), and always
 * enough to fill a box of `visible` rows with as many again to scroll. Bounded by the panel's
 * height, never by the history. */
export function drawnRows(visible: number, floor: number): number {
  return Math.max(floor, 2 * Math.max(0, Math.ceil(visible)));
}

/** How much of the time a column `px` wide shows: hh:mm:ss.s, hh:mm:ss or hh:mm. */
export type TimeText = "full" | "seconds" | "minutes";

export function timeText(px: number, mins: TapeMins): TimeText {
  if (px >= mins.min.time - 0.01) return "full";
  return px >= mins.timeSeconds - 0.01 ? "seconds" : "minutes";
}

/** The time `shortTime` gives ("23:31:07.4") cut to what its column shows: "23:31:07", "23:31". */
export function cutTime(time: string, text: TimeText): string {
  if (text === "seconds") return time.slice(0, 8);
  return text === "minutes" ? time.slice(0, 5) : time;
}

/** The time column's header for what it shows. */
export function timeHeader(text: TimeText): string {
  return text === "minutes" ? "hh:mm" : "hh:mm:ss";
}

/** Px widths as CSS percentages of their sum, for a `table-fixed` that follows its box. */
export function toPercents(px: readonly number[]): string[] {
  const sum = px.reduce((a, b) => a + b, 0);
  return px.map((w) => `${((sum > 0 ? w / sum : 1 / px.length) * 100).toFixed(3)}%`);
}
