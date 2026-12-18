// What the chart draws behind the candles (#28, handoff "Charts"): the wall ranges, the walls,
// the gamma flip and the day σ, from the `walls` rows and the `sigma` message. Pure, so the
// scenarios are unit-tested without a canvas; `levelsPrimitive.ts` only paints this model.
//
// Each walls row is drawn from its `computed_at` until the next row (at most WALL_ROW_S, so a gap
// in the recording shows as a gap), the newest one to the right edge: when the walls move, the
// old band stays in the history at its time.
import type { RankedWallData, SigmaData, WallsData } from "../schema";
import type { Switches } from "../lib/switches";
import { toTime } from "../lib/messages";
import { blend, tokens, withAlpha } from "../lib/tokens";

/** How long a walls row is drawn when no newer row follows it soon: C10's walls age limit. */
export const WALL_ROW_S = 120;

export type Dash = "solid" | "dotted" | "dashed";

export interface LevelLine {
  price: number;
  color: string;
  width: 1 | 2;
  dash: Dash;
}

export interface LevelBand {
  low: number;
  high: number;
  fill: string;
  /** The dotted lines at `low` and `high`. */
  edge: string;
}

export interface Segment {
  /** Seconds since the epoch. */
  from: number;
  /** Null: to the chart's right edge. */
  to: number | null;
  bands: LevelBand[];
  lines: LevelLine[];
  /** The prices that keep the price scale (the main walls); the others never widen it. */
  main: number[];
}

/** A label: the text in the pane by the price axis (translucent), the price on the axis (tinted
 * over the chart's background, so the scale's own numbers do not show through). */
export interface LevelTag {
  price: number;
  text: string;
  color: string;
  background: string;
  axisBackground: string;
}

export interface LevelsModel {
  segments: Segment[];
  tags: LevelTag[];
}

type Shown = Pick<Switches, "walls" | "wallRanges" | "wallLabels" | "flip" | "daySigma">;

const SIDES = [
  ["call", "Call"],
  ["put", "Put"],
] as const;

export function buildLevels(
  walls: readonly WallsData[],
  sigma: SigmaData | null,
  shown: Shown,
): LevelsModel {
  const segments: Segment[] = [];
  const tags: LevelTag[] = [];
  walls.forEach((row, i) => {
    const from = toTime(row.computed_at);
    const next = walls[i + 1];
    const to = next ? Math.min(toTime(next.computed_at), from + WALL_ROW_S) : null;
    segments.push({ from, to, ...wallsDrawing(row, shown) });
  });
  const latest = walls.at(-1);
  if (latest) tags.push(...wallsTags(latest, shown));
  if (sigma && shown.daySigma) {
    const { segment, tags: sigmaTags } = sigmaDrawing(sigma);
    segments.push(segment);
    tags.push(...sigmaTags);
  }
  return { segments, tags };
}

function wallsDrawing(row: WallsData, shown: Shown): Omit<Segment, "from" | "to"> {
  const bands: LevelBand[] = [];
  const lines: LevelLine[] = [];
  const main: number[] = [];
  for (const [side] of SIDES) {
    for (const wall of row[side]) {
      const first = wall.rank === 1;
      if (shown.wallRanges) {
        bands.push({
          low: wall.low,
          high: wall.high,
          fill: withAlpha(tokens.wallBand, first ? 0.12 : 0.05),
          edge: withAlpha(tokens.wallBand, first ? 0.45 : 0.25),
        });
        if (first) main.push(wall.low, wall.high);
      }
      if (shown.walls) {
        lines.push({
          price: wall.wall,
          color: withAlpha(tokens.wall, first ? 0.55 : 0.3),
          width: first ? 2 : 1,
          dash: "dotted",
        });
        if (first) main.push(wall.wall);
      }
    }
  }
  if (shown.flip && row.flip !== null) {
    lines.push({ price: row.flip, color: withAlpha(tokens.flip, 0.6), width: 1, dash: "dashed" });
  }
  return { bands, lines, main };
}

function wallsTags(row: WallsData, shown: Shown): LevelTag[] {
  const out: LevelTag[] = [];
  if (shown.walls && shown.wallLabels) {
    for (const [side, name] of SIDES) {
      for (const wall of row[side]) out.push(wallTag(name, wall));
    }
  }
  if (shown.flip && row.flip !== null) out.push(tag(row.flip, "Gamma flip", tokens.flip));
  return out;
}

/** "Call 1 · 2,140 BTC OI": the wall's net open interest (its dominance), in BTC. */
export function wallLabel(side: "Call" | "Put", wall: RankedWallData): string {
  return `${side} ${wall.rank} · ${Math.round(wall.dominance).toLocaleString("en-US")} BTC OI`;
}

function wallTag(side: "Call" | "Put", wall: RankedWallData): LevelTag {
  return tag(wall.wall, wallLabel(side, wall), tokens.wall);
}

function tag(price: number, text: string, color: string): LevelTag {
  return { price, text, color, background: withAlpha(color, 0.18), axisBackground: blend(color, 0.22) };
}

// Top to bottom. A list, not an object: "0", "1" and "2" would come before "-1" in an object.
const SIGMA_STYLE: readonly { key: string; name: string; width: 1 | 2; dash: Dash; alpha: number }[] = [
  { key: "2", name: "+2σ", width: 1, dash: "dashed", alpha: 0.5 },
  { key: "1", name: "+1σ", width: 2, dash: "solid", alpha: 0.5 },
  { key: "0", name: "Open", width: 1, dash: "dotted", alpha: 0.3 },
  { key: "-1", name: "−1σ", width: 2, dash: "solid", alpha: 0.5 },
  { key: "-2", name: "−2σ", width: 1, dash: "dashed", alpha: 0.5 },
];

/** Today's σ lines, from 00:00 UTC: ±1σ solid 2 px, ±2σ dashed 1 px, the open dotted at 30 %. */
function sigmaDrawing(sigma: SigmaData): { segment: Segment; tags: LevelTag[] } {
  const lines: LevelLine[] = [];
  const tags: LevelTag[] = [];
  for (const style of SIGMA_STYLE) {
    const price = sigma.levels[style.key];
    if (price === undefined) continue;
    lines.push({ price, color: withAlpha(tokens.sigma, style.alpha), width: style.width, dash: style.dash });
    tags.push(tag(price, style.name, tokens.sigma));
  }
  const from = toTime(`${sigma.day}T00:00:00Z`);
  return { segment: { from, to: null, bands: [], lines, main: [] }, tags };
}

/** The main walls' prices drawn in [from, to] (seconds): what the price scale keeps in view. */
export function mainRange(
  model: LevelsModel,
  from: number,
  to: number,
): { low: number; high: number } | null {
  let low = Infinity;
  let high = -Infinity;
  for (const s of model.segments) {
    if (s.from > to || (s.to !== null && s.to < from)) continue;
    for (const price of s.main) {
      low = Math.min(low, price);
      high = Math.max(high, price);
    }
  }
  return low <= high ? { low, high } : null;
}

/** The latest walls row has no walls: the "No walls yet" state. */
export function noWallsYet(latest: WallsData | null): boolean {
  return latest !== null && latest.put.length === 0 && latest.call.length === 0;
}
