// The `WallBand` primitive of the handoff: paints `levels.ts`'s model (wall ranges, walls, the
// gamma flip, the day σ) on the price pane. Lightweight Charts has no band series of its own.
//
// The lines and bands are drawn in the "bottom" layer: under every series, so the candles (and
// the lines over them) are always drawn on top (handoff "Drawing order", layer 1). The labels
// ("Call 1 · 640 BTC OI · $277M γ", "Gamma flip", "+1σ") are drawn with the candles so they stay
// readable; with the prices on the axis, translucent. Only the traded walls (every rank, #164)
// widen the price scale (`autoscaleInfo`), and only when near the price (`isNear`, ±2σ): a far
// wall never squashes the candles. A rank-1 wall off the screen gets a pill pinned to the pane's
// top or bottom edge.
import type {
  AutoscaleInfo,
  IChartApi,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  ISeriesPrimitiveAxisView,
  Logical,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";
import { formatPrice } from "./chartData";
import type { SigmaData } from "../schema";
import { edgeText, isNear, mainRange, type Dash, type LevelsModel, type LevelTag } from "./levels";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

const DASH: Record<Dash, number[]> = { solid: [], dotted: [2, 3], dashed: [6, 4] };
const TAG_FONT = "11px Inter, ui-sans-serif, system-ui, sans-serif";

export class LevelsPrimitive implements ISeriesPrimitive<Time> {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private model: LevelsModel = { segments: [], tags: [], edges: [] };
  private price: number | null = null;
  private sigma: SigmaData | null = null;
  /** The edge markers drawn by the last frame (for the browser tests). */
  private edgesDrawn: string[] = [];
  /** The bars' times (seconds), oldest first, and the bar interval: to place any time on x. */
  private times: readonly number[] = [];
  private readonly views: IPrimitivePaneView[];

  constructor(private readonly step: number) {
    const levels: IPrimitivePaneRenderer = { draw: (target) => this.drawLevels(target) };
    const tags: IPrimitivePaneRenderer = { draw: (target) => this.drawTags(target) };
    const edges: IPrimitivePaneRenderer = { draw: (target) => this.drawEdges(target) };
    this.views = [
      { zOrder: (): PrimitivePaneViewZOrder => "bottom", renderer: () => levels },
      { zOrder: (): PrimitivePaneViewZOrder => "normal", renderer: () => tags },
      { zOrder: (): PrimitivePaneViewZOrder => "top", renderer: () => edges },
    ];
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.chart = param.chart as IChartApi;
    this.series = param.series;
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.chart = this.series = this.requestUpdate = null;
  }

  setModel(model: LevelsModel): void {
    this.model = model;
    this.requestUpdate?.();
  }

  setTimes(times: readonly number[]): void {
    this.times = times;
  }

  /** The last price and today's σ: what decides whether a main wall is near. */
  setContext(price: number | null, sigma: SigmaData | null): void {
    this.price = price;
    this.sigma = sigma;
  }

  /** The edge markers the last frame drew (for the browser tests). */
  edges(): string[] {
    return this.edgesDrawn;
  }

  /** What is drawn now (for the browser tests, through the chart's test hook). */
  drawn(): LevelsModel {
    return this.model;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  priceAxisViews(): readonly ISeriesPrimitiveAxisView[] {
    const series = this.series;
    if (!series) return [];
    return this.model.tags.map((tag) => ({
      coordinate: () => series.priceToCoordinate(tag.price) ?? -100,
      text: () => formatPrice(tag.price),
      textColor: () => tag.color,
      backColor: () => tag.axisBackground,
    }));
  }

  autoscaleInfo(start: Logical, end: Logical): AutoscaleInfo | null {
    const from = this.timeOf(start);
    const to = this.timeOf(end);
    if (from === null || to === null) return null;
    const range = mainRange(this.model, from, to + this.step, (wall) =>
      isNear(wall, this.price, this.sigma),
    );
    return range ? { priceRange: { minValue: range.low, maxValue: range.high } } : null;
  }

  /** A logical index (bar number, fractional) as seconds, past either end too. */
  private timeOf(logical: number): number | null {
    const n = this.times.length;
    if (n === 0) return null;
    const i = Math.min(Math.max(Math.floor(logical), 0), n - 1);
    return (this.times[i] ?? 0) + (logical - i) * this.step;
  }

  /** Seconds as x, between bars too, and before the first or after the last bar. */
  xOf(time: number): number | null {
    const chart = this.chart;
    const times = this.times;
    const first = times[0];
    if (!chart || first === undefined) return null;
    let lo = 0;
    let hi = times.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if ((times[mid] ?? Infinity) <= time) lo = mid;
      else hi = mid - 1;
    }
    const base = time < first ? 0 : lo;
    const logical = base + (time - (times[base] ?? first)) / this.step;
    // Lightweight Charts places whole bar numbers only (a fraction gives 0): interpolate.
    const whole = Math.floor(logical);
    const scale = chart.timeScale();
    const x0 = scale.logicalToCoordinate(whole as Logical);
    const x1 = scale.logicalToCoordinate((whole + 1) as Logical);
    return x0 === null || x1 === null ? null : x0 + (logical - whole) * (x1 - x0);
  }

  /** Every segment's bands and lines, batched into one path per style: a day of minute rows is
   * ~1,400 segments, redrawn with each forming candle. */
  private drawLevels(target: Target): void {
    const series = this.series;
    if (!series) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const width = mediaSize.width;
      const y = (price: number) => series.priceToCoordinate(price);
      const fills = new Map<string, Path2D>();
      const strokes = new Map<string, { path: Path2D; color: string; width: number; dash: Dash }>();
      const stroke = (color: string, lineWidth: number, dash: Dash, x0: number, x1: number, at: number) => {
        const key = `${color}|${lineWidth}|${dash}`;
        let entry = strokes.get(key);
        if (!entry) {
          entry = { path: new Path2D(), color, width: lineWidth, dash };
          strokes.set(key, entry);
        }
        const crisp = lineWidth % 2 === 1 ? Math.round(at) + 0.5 : Math.round(at);
        entry.path.moveTo(x0, crisp);
        entry.path.lineTo(x1, crisp);
      };
      for (const segment of this.model.segments) {
        const x0 = Math.max(0, this.xOf(segment.from) ?? 0);
        const x1 = Math.min(width, segment.to === null ? width : (this.xOf(segment.to) ?? width));
        if (x1 <= 0 || x0 >= width || x1 <= x0) continue;
        for (const band of segment.bands) {
          const top = y(band.high);
          const bottom = y(band.low);
          if (top === null || bottom === null) continue;
          let fill = fills.get(band.fill);
          if (!fill) fills.set(band.fill, (fill = new Path2D()));
          fill.rect(x0, top, x1 - x0, bottom - top);
          stroke(band.edge, 1, "dotted", x0, x1, top);
          stroke(band.edge, 1, "dotted", x0, x1, bottom);
        }
        for (const level of segment.lines) {
          const at = y(level.price);
          if (at !== null) stroke(level.color, level.width, level.dash, x0, x1, at);
        }
      }
      for (const [color, path] of fills) {
        ctx.fillStyle = color;
        ctx.fill(path);
      }
      for (const { path, color, width: lineWidth, dash } of strokes.values()) {
        ctx.setLineDash(DASH[dash]);
        ctx.strokeStyle = color;
        ctx.lineWidth = lineWidth;
        ctx.stroke(path);
      }
      ctx.setLineDash([]);
    });
  }

  /** A main wall above or below the pane: a pill at that edge, on the left (the right side holds
   * the levels' labels). */
  private drawEdges(target: Target): void {
    const series = this.series;
    this.edgesDrawn = [];
    if (!series) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.font = TAG_FONT;
      const h = 16;
      for (const edge of this.model.edges) {
        const at = series.priceToCoordinate(edge.wall);
        if (at === null) continue;
        const top = at < 0;
        if (!top && at <= mediaSize.height) continue; // on the screen: its line and label show it
        const text = edgeText(edge, this.price);
        const w = ctx.measureText(text).width + 12;
        const x = 6;
        const y = top ? 3 : mediaSize.height - h - 3;
        ctx.fillStyle = edge.background;
        ctx.beginPath();
        ctx.roundRect(x, y, w, h, h / 2);
        ctx.fill();
        ctx.fillStyle = edge.color;
        ctx.textBaseline = "middle";
        ctx.fillText(text, x + 6, y + h / 2 + 0.5);
        this.edgesDrawn.push(text);
      }
    });
  }

  private drawTags(target: Target): void {
    const series = this.series;
    if (!series) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.font = TAG_FONT;
      for (const tag of this.model.tags) {
        const at = series.priceToCoordinate(tag.price);
        if (at !== null) paneTag(ctx, mediaSize.width, at, tag);
      }
    });
  }
}

/** The tag's text at the pane's right edge, by the axis label, on a translucent background. */
function paneTag(ctx: CanvasRenderingContext2D, width: number, y: number, tag: LevelTag): void {
  const pad = 4;
  const w = ctx.measureText(tag.text).width + 2 * pad;
  const h = 16;
  const x = width - w - 2;
  ctx.fillStyle = tag.background;
  ctx.fillRect(x, y - h / 2, w, h);
  ctx.fillStyle = tag.color;
  ctx.textBaseline = "middle";
  ctx.fillText(tag.text, x + pad, y + 0.5);
}
