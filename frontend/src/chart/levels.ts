// What the chart draws behind the candles (#28, handoff "Charts"): the wall ranges, the walls,
// the gamma flip, the day σ and the open's % levels (#157), from the `walls` rows and the `sigma`
// message. Pure, so the
// scenarios are unit-tested without a canvas; `levelsPrimitive.ts` only paints this model.
//
// Each walls row is drawn from its `computed_at` until the next row (at most WALL_ROW_S, so a gap
// in the recording shows as a gap), the newest one to the right edge: when the walls move, the
// old band stays in the history at its time.
import type { RankedWallData, SigmaData, WallsData } from "../schema";
import { WALL_SETS, type Switches, type WallSet } from "../lib/switches";
import { toTime } from "../lib/messages";
import { hhmm, ZONE_LABEL } from "../lib/time";
import { lateIv } from "../lib/dayRange";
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
  /** The traded walls (every rank, 1-3: all are traded since #164) and their drawn prices: these
   * widen the price scale when the wall is near the price (`isNear`, ±2σ); the flip and σ never
   * do. */
  main: MainWall[];
}

export interface MainWall {
  wall: number;
  /** The wall line and/or its range edges, as the switches show them. */
  prices: number[];
}

/** A main wall that may be off the screen: pinned to the pane's edge with `edgeText`. */
export interface EdgeWall {
  side: "Call" | "Put";
  wall: number;
  color: string;
  background: string;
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
  /** The newest row's main walls, for the edge markers (when "Call/put walls" is on). */
  edges: EdgeWall[];
}

/** Without today's σ, a main wall is near when it is within this share of the last price. */
export const NEAR_PCT = 0.03;

type Shown = Pick<Switches, "walls" | "wallRanges" | "wallLabels" | "flip" | "daySigma" | "openPct">;

const SIDES = [
  ["call", "Call"],
  ["put", "Put"],
] as const;

/**
 * #249: the rows as the chosen wall set draws them. "today" gives the rows as they are (the walls
 * the bot trades); a stable set puts its shadow walls in each row's `put` and `call`, so the same
 * drawing draws them. A row recorded before #249 has none: no walls at its time.
 */
export function wallsOf(rows: readonly WallsData[], set: WallSet): readonly WallsData[] {
  if (set === "today") return rows;
  return rows.map((row) => {
    const stable = set === "strong" ? row.stable_strong : row.stable_safe;
    return { ...row, put: stable?.put ?? [], call: stable?.call ?? [] };
  });
}

/** The words a shadow set's labels and legend carry: "stable (strong), not traded"; none for
 * today's walls. */
export function shadowNote(set: WallSet): string | null {
  if (set === "today") return null;
  const def = WALL_SETS.find((s) => s.id === set);
  return `${def?.name ?? set}, not traded`;
}

/** `set` (#249): which walls `walls` holds; a stable set's labels say "not traded". */
export function buildLevels(
  walls: readonly WallsData[],
  sigma: SigmaData | null,
  shown: Shown,
  set: WallSet = "today",
): LevelsModel {
  const segments: Segment[] = [];
  const tags: LevelTag[] = [];
  const edges: EdgeWall[] = [];
  walls.forEach((row, i) => {
    const from = toTime(row.computed_at);
    const next = walls[i + 1];
    const to = next ? Math.min(toTime(next.computed_at), from + WALL_ROW_S) : null;
    segments.push({ from, to, ...wallsDrawing(row, shown) });
  });
  const latest = walls.at(-1);
  if (latest) tags.push(...wallsTags(latest, shown, shadowNote(set)));
  if (latest && shown.walls) {
    for (const [side, name] of SIDES) {
      const main = latest[side].find((w) => w.rank === 1);
      if (main) {
        edges.push({
          side: name,
          wall: main.wall,
          color: tokens.bg,
          background: withAlpha(tokens.wall, 0.55),
        });
      }
    }
  }
  if (sigma && shown.daySigma) {
    const { segment, tags: sigmaTags } = sigmaDrawing(sigma);
    segments.push(segment);
    tags.push(...sigmaTags);
  }
  if (sigma && shown.openPct) {
    const { segment, tags: pctTags } = openPctDrawing(sigma, !shown.daySigma);
    segments.push(segment);
    tags.push(...pctTags);
  }
  return { segments, tags, edges };
}

/** Every ranked wall is traded (#164), so ranks 1-3 are drawn alike: the range fill, its edges
 * and the 2 px wall line. The label still names the rank ("Call 2 · OI · γ"). */
function wallsDrawing(row: WallsData, shown: Shown): Omit<Segment, "from" | "to"> {
  const bands: LevelBand[] = [];
  const lines: LevelLine[] = [];
  const main: MainWall[] = [];
  for (const [side] of SIDES) {
    for (const wall of row[side]) {
      const prices: number[] = [];
      if (shown.wallRanges) {
        bands.push({
          low: wall.low,
          high: wall.high,
          fill: withAlpha(tokens.wallBand, 0.12),
          edge: withAlpha(tokens.wallBand, 0.45),
        });
        prices.push(wall.low, wall.high);
      }
      if (shown.walls) {
        lines.push({ price: wall.wall, color: withAlpha(tokens.wall, 0.55), width: 2, dash: "dotted" });
        prices.push(wall.wall);
      }
      if (prices.length > 0) main.push({ wall: wall.wall, prices });
    }
  }
  if (shown.flip && row.flip !== null) {
    lines.push({ price: row.flip, color: withAlpha(tokens.flip, 0.6), width: 1, dash: "dashed" });
  }
  return { bands, lines, main };
}

function wallsTags(row: WallsData, shown: Shown, note: string | null): LevelTag[] {
  const out: LevelTag[] = [];
  if (shown.walls && shown.wallLabels) {
    for (const [side, name] of SIDES) {
      for (const wall of row[side]) out.push(wallTag(name, wall, note));
    }
  }
  if (shown.flip && row.flip !== null) out.push(tag(row.flip, "Gamma flip", tokens.flip));
  return out;
}

/**
 * "Call 1 · 640 BTC OI · $277M γ": the side's open interest at the strike, in BTC, and its gamma
 * exposure in millions of USD (#104). A wall recorded before #104 has neither: "Call 1".
 * A shadow set's wall (#249) carries its `note`: "Call 1 · stable (strong), not traded · …".
 */
export function wallLabel(side: "Call" | "Put", wall: RankedWallData, note: string | null = null): string {
  const parts = [`${side} ${wall.rank}`];
  if (note) parts.push(note);
  if (wall.oi !== null) parts.push(`${Math.round(wall.oi).toLocaleString("en-US")} BTC OI`);
  if (wall.gex !== null) parts.push(`$${gexMillions(wall.gex)}M γ`);
  return parts.join(" · ");
}

/** 277,373,204 → "277"; under $10M one decimal: 4,420,000 → "4.4". */
function gexMillions(gex: number): string {
  const millions = gex / 1e6;
  return millions < 10 ? millions.toFixed(1) : Math.round(millions).toLocaleString("en-US");
}

function wallTag(side: "Call" | "Put", wall: RankedWallData, note: string | null): LevelTag {
  return tag(wall.wall, wallLabel(side, wall, note), tokens.wall);
}

function tag(price: number, text: string, color: string): LevelTag {
  return { price, text, color, background: withAlpha(color, 0.18), axisBackground: blend(color, 0.22) };
}

// Top to bottom. A list, not an object: "0", "1" and "2" would come before "-1" in an object.
const SIGMA_STYLE: readonly { key: string; name: string; width: 1 | 2; dash: Dash; alpha: number }[] = [
  { key: "2", name: "+2σ", width: 1, dash: "dashed", alpha: 0.5 },
  { key: "1", name: "+1σ", width: 2, dash: "solid", alpha: 0.5 },
  { key: "0", name: "Open", width: 2, dash: "dotted", alpha: 1 },
  { key: "-1", name: "−1σ", width: 2, dash: "solid", alpha: 0.5 },
  { key: "-2", name: "−2σ", width: 1, dash: "dashed", alpha: 0.5 },
];

/** Today's σ lines, from 00:00 UTC: ±1σ solid 2 px, ±2σ dashed 1 px; the day's open in its own
 * yellow, dotted 2 px at full opacity, so it stands out (owner, 2026-12-18).
 * The open's label names its time in BRT, "Open 21:00 BRT" (#114). A late σ (#119) names when
 * its IV was taken on the σ labels: "+1σ · IV at 11:04 BRT". */
function sigmaDrawing(sigma: SigmaData): { segment: Segment; tags: LevelTag[] } {
  const lines: LevelLine[] = [];
  const tags: LevelTag[] = [];
  const from = toTime(`${sigma.day}T00:00:00Z`);
  const late = lateIv(sigma);
  for (const style of SIGMA_STYLE) {
    const price = sigma.levels[style.key];
    if (price === undefined) continue;
    const color = style.key === "0" ? tokens.open : tokens.sigma;
    lines.push({ price, color: withAlpha(color, style.alpha), width: style.width, dash: style.dash });
    tags.push(tag(price, sigmaLabel(style.key, style.name, from, late), color));
  }
  return { segment: { from, to: null, bands: [], lines, main: [] }, tags };
}

/** The open's ±0.5…2 % levels (#157), as the server computed them (`open_pct`): thin dashed
 * lines in the open's yellow, fainter than the open, labelled "+1.0 %" / "−1.0 %". They never
 * widen the price scale. With the day σ switched off, the open itself is drawn with them, so the
 * levels keep their anchor. */
function openPctDrawing(sigma: SigmaData, withOpen: boolean): { segment: Segment; tags: LevelTag[] } {
  const lines: LevelLine[] = [];
  const tags: LevelTag[] = [];
  const from = toTime(`${sigma.day}T00:00:00Z`);
  const levels = Object.entries(sigma.open_pct).sort(([a], [b]) => Number(b) - Number(a));
  for (const [key, price] of levels) {
    lines.push({ price, color: withAlpha(tokens.open, 0.4), width: 1, dash: "dashed" });
    tags.push(tag(price, pctLabel(key), tokens.open));
  }
  const open = sigma.levels["0"];
  if (withOpen && open !== undefined) {
    lines.push({ price: open, color: withAlpha(tokens.open, 1), width: 2, dash: "dotted" });
    tags.push(tag(open, sigmaLabel("0", "Open", from, null), tokens.open));
  }
  return { segment: { from, to: null, bands: [], lines, main: [] }, tags };
}

/** "+1.0" → "+1.0 %", "-0.5" → "−0.5 %" (a true minus, as the σ labels). */
export function pctLabel(key: string): string {
  return `${key.replace("-", "−")} %`;
}

function sigmaLabel(key: string, name: string, open: number, late: string | null): string {
  if (key === "0") return `${name} ${hhmm(open)} ${ZONE_LABEL}`;
  return late ? `${name} · ${late}` : name;
}

/** Whether a traded wall (any rank) may widen the price scale: within the day's ±2σ when today's
 * σ exists,
 * else within NEAR_PCT of the last price (on the limit counts as near). Without either, it is
 * near: there is nothing to squash yet. */
export function isNear(wall: number, price: number | null, sigma: SigmaData | null): boolean {
  const low = sigma?.levels["-2"];
  const high = sigma?.levels["2"];
  if (low !== undefined && high !== undefined) return low <= wall && wall <= high;
  if (price === null) return true;
  return Math.abs(wall - price) <= NEAR_PCT * price;
}

/** The near traded walls' prices drawn in [from, to] (seconds): what the price scale keeps. */
export function mainRange(
  model: LevelsModel,
  from: number,
  to: number,
  near: (wall: number) => boolean = () => true,
): { low: number; high: number } | null {
  let low = Infinity;
  let high = -Infinity;
  for (const s of model.segments) {
    if (s.from > to || (s.to !== null && s.to < from)) continue;
    for (const main of s.main) {
      if (!near(main.wall)) continue;
      for (const price of main.prices) {
        low = Math.min(low, price);
        high = Math.max(high, price);
      }
    }
  }
  return low <= high ? { low, high } : null;
}

/** The edge marker of an off-screen main wall: "▲ Call 1 · 60,000 · +34.5 %" (the distance from
 * the last price); ▲ when the wall is above the price, ▼ below. */
export function edgeText(edge: Pick<EdgeWall, "side" | "wall">, price: number | null): string {
  const arrow = price === null || edge.wall >= price ? "▲" : "▼";
  const strike = edge.wall.toLocaleString("en-US", { maximumFractionDigits: 0 });
  const parts = [`${arrow} ${edge.side} 1`, strike];
  if (price !== null && price > 0) {
    const pct = ((edge.wall - price) / price) * 100;
    parts.push(`${pct < 0 ? "−" : "+"}${Math.abs(pct).toFixed(1)} %`);
  }
  return parts.join(" · ");
}

/** The latest walls row has no walls: the "No walls yet" state. */
export function noWallsYet(latest: WallsData | null): boolean {
  return latest !== null && latest.put.length === 0 && latest.call.length === 0;
}
