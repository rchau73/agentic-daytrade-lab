// Paints `shadow.ts`'s model (#179): the defended levels with their badges, the shadow trades'
// hollow arrows and their dashed stops, over the candles (the "top" layer, as the bot's markers).
// They never widen the price scale. `hitTest` names the level or mark under the pointer, so the
// chart's crosshair handler shows its tooltip (the detector's reason, the hypothetical order).
// #182: a detection selected in the DOM's event strip is a 10 px band at its price and a dotted
// line at its time, with its words over the band (the 30 s chart).
import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  PrimitiveHoveredItem,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";
import { tokens, withAlpha } from "../lib/tokens";
import { EMPTY_SHADOW, type ShadowModel } from "./shadow";
import type { Dash } from "./levels";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

const DASH: Record<Dash, number[]> = { solid: [], dotted: [2, 3], dashed: [6, 4] };
const FONT = "11px Inter, ui-sans-serif, system-ui, sans-serif";
/** A level whose span is narrower than this (a 1 h bar) is drawn this wide, ending at its end. */
const MIN_LEVEL_PX = 48;
const ARROW_W = 10;
const ARROW_H = 9;
/** The selected detection's band (#182): 10 px tall, `shadow` at 22 %. */
const BAND_PX = 10;
const BAND_ALPHA = 0.22;

/** A detection selected in the event strip (#182): its price, its time (UTC seconds), its words. */
export interface ShadowSelection {
  price: number;
  time: number;
  text: string;
}

interface Hit {
  id: string;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  point: boolean;
}

export class ShadowPrimitive implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private model: ShadowModel = EMPTY_SHADOW;
  private selection: ShadowSelection | null = null;
  /** What the last frame drew, to find what the pointer is on. */
  private hits: Hit[] = [];
  private readonly views: IPrimitivePaneView[];

  constructor(private readonly xOf: (time: number) => number | null) {
    const renderer: IPrimitivePaneRenderer = { draw: (target) => this.draw(target) };
    this.views = [{ zOrder: (): PrimitivePaneViewZOrder => "top", renderer: () => renderer }];
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.series = param.series;
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.series = this.requestUpdate = null;
  }

  setModel(model: ShadowModel): void {
    this.model = model;
    this.requestUpdate?.();
  }

  drawn(): ShadowModel {
    return this.model;
  }

  setSelection(selection: ShadowSelection | null): void {
    this.selection = selection;
    this.requestUpdate?.();
  }

  selected(): ShadowSelection | null {
    return this.selection;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    // the marks first (points), then the levels' lines and badges
    const found =
      this.hits.find((h) => h.point && inside(h, x, y)) ?? this.hits.find((h) => !h.point && inside(h, x, y));
    if (!found) return null;
    return {
      externalId: found.id,
      zOrder: "top",
      cursorStyle: "help",
      hitTestPriority: found.point ? 2 : 1,
      itemType: found.point ? "marker" : "primitive",
    };
  }

  private draw(target: Target): void {
    const series = this.series;
    this.hits = [];
    if (!series) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const width = mediaSize.width;
      const y = (price: number) => series.priceToCoordinate(price);
      const span = (from: number, to: number | null) => {
        const x1 = Math.min(width, to === null ? width : (this.xOf(to) ?? width));
        const x0 = Math.max(0, Math.min(this.xOf(from) ?? 0, x1 - MIN_LEVEL_PX));
        return x1 <= 0 || x0 >= width || x1 <= x0 ? null : { x0, x1 };
      };
      ctx.font = FONT;
      ctx.textBaseline = "middle";

      const chosen = this.selection;
      if (chosen) {
        const at = y(chosen.price);
        const x = this.xOf(chosen.time);
        if (at !== null) {
          ctx.fillStyle = withAlpha(tokens.shadow, BAND_ALPHA);
          ctx.fillRect(0, at - BAND_PX / 2, width, BAND_PX);
        }
        if (x !== null && x >= 0 && x <= width) {
          ctx.setLineDash(DASH.dotted);
          ctx.strokeStyle = tokens.shadow;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(Math.round(x) + 0.5, 0);
          ctx.lineTo(Math.round(x) + 0.5, mediaSize.height);
          ctx.stroke();
          ctx.setLineDash([]);
        }
        if (at !== null) {
          const w = ctx.measureText(chosen.text).width + 8;
          const tx = Math.max(0, Math.min((x ?? 0) + 4, width - w - 2));
          const ty = at - BAND_PX / 2 - 9;
          ctx.fillStyle = withAlpha(tokens.chart, 0.85);
          ctx.fillRect(tx, ty - 7, w, 14);
          ctx.fillStyle = tokens.shadow;
          ctx.fillText(chosen.text, tx + 4, ty);
        }
      }

      for (const stop of this.model.stops) {
        const at = y(stop.price);
        const s = span(stop.from, stop.to);
        if (at === null || !s) continue;
        line(ctx, s.x0, s.x1, at, tokens.shadow, 1, "dashed");
        ctx.fillStyle = tokens.shadow;
        ctx.fillText(stop.text, s.x0 + 2, at - 7);
      }

      for (const level of this.model.levels) {
        const at = y(level.price);
        const s = span(level.from, level.to);
        if (at === null || !s) continue;
        const color = withAlpha(tokens.shadow, level.alpha);
        line(ctx, s.x0, s.x1, at, color, level.width, level.dash);
        // the badge at the line's right end, above it, inside the pane
        const w = ctx.measureText(level.badge).width + 8;
        const h = 15;
        const bx = Math.max(0, Math.min(s.x1 - w, width - w - 2));
        const by = at - h - 2;
        ctx.fillStyle = withAlpha(tokens.chart, 0.85);
        ctx.fillRect(bx, by, w, h);
        ctx.setLineDash(level.dash === "solid" ? [] : DASH[level.dash]);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, h - 1);
        ctx.setLineDash([]);
        ctx.fillStyle = color;
        ctx.fillText(level.badge, bx + 4, by + h / 2 + 0.5);
        this.hits.push({ id: level.id, x0: s.x0, x1: s.x1, y0: at - 4, y1: at + 4, point: false });
        this.hits.push({ id: level.id, x0: bx, x1: bx + w, y0: by, y1: by + h, point: false });
      }

      for (const mark of this.model.marks) {
        const at = y(mark.price);
        const x = this.xOf(mark.time);
        if (at === null || x === null || x < 0 || x > width) continue;
        const up = mark.shape === "arrowUp";
        // the tip on the price: ▲ under it, ▼ over it
        const base = up ? at + ARROW_H : at - ARROW_H;
        ctx.beginPath();
        ctx.moveTo(x, at);
        ctx.lineTo(x - ARROW_W / 2, base);
        ctx.lineTo(x + ARROW_W / 2, base);
        ctx.closePath();
        ctx.fillStyle = tokens.chart;
        ctx.fill();
        ctx.strokeStyle = tokens.shadow;
        ctx.lineWidth = 1.5;
        ctx.stroke();
        const ty = up ? base + 8 : base - 8;
        const tw = ctx.measureText(mark.text).width;
        ctx.fillStyle = tokens.shadow;
        ctx.fillText(mark.text, x - tw / 2, ty);
        const top = Math.min(at, ty - 6);
        const bottom = Math.max(at, ty + 6);
        this.hits.push({ id: mark.id, x0: x - Math.max(ARROW_W, tw) / 2, x1: x + Math.max(ARROW_W, tw) / 2, y0: top, y1: bottom, point: true });
      }
    });
  }
}

function inside(h: Hit, x: number, y: number): boolean {
  return x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1;
}

function line(ctx: CanvasRenderingContext2D, x0: number, x1: number, at: number, color: string, width: number, dash: Dash) {
  const crisp = width % 2 === 1 ? Math.round(at) + 0.5 : Math.round(at);
  ctx.setLineDash(DASH[dash]);
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(x0, crisp);
  ctx.lineTo(x1, crisp);
  ctx.stroke();
  ctx.setLineDash([]);
}
