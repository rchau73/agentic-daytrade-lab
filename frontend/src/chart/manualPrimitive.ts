// Paints the manual desk's lines on the 5 min and 30 s charts (#270): pending entries dashed blue
// with an X, stops red, targets green (their rule level, "+50" or "pinned"), each labelled with
// its type, size and price, and its price on the axis. Over them the order preview while Shift or
// Alt is held (or Buy / Sell is armed), and the line being dragged. Under them the open manual
// trade's position line: solid at the average entry in the side's colour, labelled with its size
// and live P&L, with its price on the axis; it cannot be dragged (no hits).
//
// Lightweight Charts' own price lines cannot be dragged and have no buttons, so the lines are a
// primitive in the "top" layer: it records where it drew each line and each X (`hits`), and the
// chart controller's pointer handlers use `hitAt` to start a drag or press an X. `hitTest` gives
// the library the cursor (ns-resize on a line, pointer on an X).
import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  ISeriesPrimitiveAxisView,
  PrimitiveHoveredItem,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";
import { tokens, withAlpha } from "../lib/tokens";
import { priceText, type LineRole, type ManualLine, type PositionLine, type Preview } from "../lib/manual";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

const FONT = "11px Inter, ui-sans-serif, system-ui, sans-serif";
const BOX_H = 16;
const X_SIZE = 16;
/** How close to a line (px) a press grabs it. */
export const GRAB_PX = 5;

export const ROLE_COLOR: Record<LineRole, string> = { entry: tokens.entry, stop: tokens.stop, target: tokens.up };

/** The line being dragged: where it is now. */
export interface DragLine {
  label: string;
  price: number;
  from: number;
}

export interface ManualModel {
  lines: ManualLine[];
  preview: Preview | null;
  drag: DragLine | null;
  /** The open manual trade at its average entry; null with none. */
  position?: PositionLine | null;
}

export const EMPTY_MANUAL: ManualModel = { lines: [], preview: null, drag: null, position: null };

/** The position line's colour: long green, short red. */
export function positionColor(position: Pick<PositionLine, "long">): string {
  return position.long ? tokens.up : tokens.down;
}

export interface ManualHit {
  label: string;
  /** "x": the cancel button; "line": the line or its label, to drag. */
  part: "x" | "line";
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}

export class ManualPrimitive implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private model: ManualModel = EMPTY_MANUAL;
  private hits: ManualHit[] = [];
  private readonly views: IPrimitivePaneView[];
  private axis: ISeriesPrimitiveAxisView[] = [];

  constructor() {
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

  setModel(model: ManualModel): void {
    this.model = model;
    this.axis = this.axisViews(model);
    this.requestUpdate?.();
  }

  drawn(): ManualModel {
    return this.model;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  priceAxisViews(): readonly ISeriesPrimitiveAxisView[] {
    return this.axis;
  }

  /** What is under the pointer: an X first, then a line (within `GRAB_PX`). */
  hitAt(x: number, y: number): ManualHit | null {
    return (
      this.hits.find((h) => h.part === "x" && x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1) ??
      this.hits.find((h) => h.part === "line" && x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1) ??
      null
    );
  }

  /** Where the last frame drew each line's X (the browser tests press it). */
  drawnHits(): ManualHit[] {
    return this.hits;
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    const hit = this.hitAt(x, y);
    if (!hit) return null;
    return {
      externalId: `manual-${hit.part}-${hit.label}`,
      zOrder: "top",
      cursorStyle: hit.part === "x" ? "pointer" : "ns-resize",
      hitTestPriority: 3,
      itemType: "primitive",
    };
  }

  private axisViews(model: ManualModel): ISeriesPrimitiveAxisView[] {
    const at = (price: number) => () => this.series?.priceToCoordinate(price) ?? -100;
    const views: ISeriesPrimitiveAxisView[] = model.lines.map((line) => {
      const price = model.drag?.label === line.label ? model.drag.price : line.price;
      return {
        coordinate: at(price),
        text: () => priceText(price),
        textColor: () => tokens.bg,
        backColor: () => ROLE_COLOR[line.role],
      };
    });
    const position = model.position;
    if (position) {
      views.push({
        coordinate: at(position.price),
        text: () => priceText(position.price),
        textColor: () => tokens.bg,
        backColor: () => positionColor(position),
      });
    }
    if (model.preview) {
      views.push({
        coordinate: at(model.preview.price),
        text: () => priceText(model.preview?.price ?? 0),
        textColor: () => tokens.bg,
        backColor: () => tokens.info,
      });
    }
    return views;
  }

  private draw(target: Target): void {
    const series = this.series;
    this.hits = [];
    if (!series) return;
    const { lines, preview, drag, position } = this.model;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const width = mediaSize.width;
      ctx.font = FONT;
      ctx.textBaseline = "middle";
      if (position) {
        // under the orders, its label on the right (the orders' labels are on the left)
        const y = series.priceToCoordinate(position.price);
        if (y !== null) {
          const color = positionColor(position);
          stroke(ctx, 0, width, y, color, [], 2);
          const w = ctx.measureText(position.text).width + 10;
          const bx = Math.max(4, width - w - 8);
          const by = Math.max(0, y - BOX_H - 2);
          ctx.fillStyle = withAlpha(tokens.chart, 0.92);
          ctx.fillRect(bx, by, w, BOX_H);
          ctx.strokeStyle = color;
          ctx.lineWidth = 1;
          ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, BOX_H - 1);
          ctx.fillStyle = color;
          ctx.fillText(position.text, bx + 5, by + BOX_H / 2 + 0.5);
        }
      }
      // stack the labels so two lines close together stay readable
      let lastBottom = -Infinity;
      const sorted = [...lines].sort((a, b) => b.price - a.price);
      for (const line of sorted) {
        const dragged = drag?.label === line.label;
        const price = dragged ? drag.price : line.price;
        const y = series.priceToCoordinate(price);
        if (y === null) continue;
        const color = ROLE_COLOR[line.role];
        stroke(ctx, 0, width, y, line.refused ? withAlpha(tokens.warn, 0.9) : color, line.role === "entry" ? [6, 4] : [], 1.5);
        if (dragged) {
          // where it was, faint, while it moves
          const from = series.priceToCoordinate(drag.from);
          if (from !== null) stroke(ctx, 0, width, from, withAlpha(color, 0.35), [2, 3], 1);
        }
        const note = dragged ? `release to move to ${priceText(price)}` : line.note;
        const text = note ? `${line.text} · ${note}` : line.text;
        const w = ctx.measureText(text).width + 10;
        // top to bottom: a label that would cover the one above goes just under it
        const by = Math.max(0, y - BOX_H - 2, lastBottom + 1);
        lastBottom = by + BOX_H;
        const bx = 4;
        ctx.fillStyle = withAlpha(tokens.chart, 0.9);
        ctx.fillRect(bx, by, w, BOX_H);
        ctx.strokeStyle = line.refused ? tokens.warn : color;
        ctx.lineWidth = 1;
        ctx.setLineDash(line.role === "entry" ? [3, 2] : []);
        ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, BOX_H - 1);
        ctx.setLineDash([]);
        ctx.fillStyle = line.refused ? tokens.warn : color;
        ctx.fillText(text, bx + 5, by + BOX_H / 2 + 0.5);
        this.hits.push({ label: line.label, part: "line", x0: 0, x1: width, y0: y - GRAB_PX, y1: y + GRAB_PX });
        this.hits.push({ label: line.label, part: "line", x0: bx, x1: bx + w, y0: by, y1: by + BOX_H });
        if (line.cancellable && !dragged) {
          const xx = bx + w + 4;
          ctx.fillStyle = withAlpha(tokens.chart, 0.9);
          ctx.fillRect(xx, by, X_SIZE, BOX_H);
          ctx.strokeStyle = color;
          ctx.strokeRect(xx + 0.5, by + 0.5, X_SIZE - 1, BOX_H - 1);
          ctx.beginPath();
          ctx.moveTo(xx + 4.5, by + 4.5);
          ctx.lineTo(xx + X_SIZE - 4.5, by + BOX_H - 4.5);
          ctx.moveTo(xx + X_SIZE - 4.5, by + 4.5);
          ctx.lineTo(xx + 4.5, by + BOX_H - 4.5);
          ctx.lineWidth = 1.5;
          ctx.stroke();
          this.hits.push({ label: line.label, part: "x", x0: xx, x1: xx + X_SIZE, y0: by, y1: by + BOX_H });
        }
      }

      if (preview) {
        const y = series.priceToCoordinate(preview.price);
        const stop = series.priceToCoordinate(preview.stop);
        if (stop !== null) stroke(ctx, 0, width, stop, withAlpha(tokens.stop, 0.7), [2, 3], 1);
        if (y !== null) {
          stroke(ctx, 0, width, y, tokens.info, [6, 4], 1.5);
          const title = preview.title;
          const w = Math.max(ctx.measureText(title).width, ctx.measureText(preview.detail).width) + 10;
          const bx = Math.max(4, width - w - 8);
          const by = Math.max(0, y - 2 * BOX_H - 2);
          ctx.fillStyle = withAlpha(tokens.chart, 0.92);
          ctx.fillRect(bx, by, w, 2 * BOX_H);
          ctx.strokeStyle = tokens.info;
          ctx.lineWidth = 1;
          ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, 2 * BOX_H - 1);
          ctx.fillStyle = tokens.text;
          ctx.fillText(title, bx + 5, by + BOX_H / 2 + 0.5);
          ctx.fillStyle = tokens.muted;
          ctx.fillText(preview.detail, bx + 5, by + BOX_H * 1.5 + 0.5);
        }
      }
    });
  }
}

function stroke(ctx: CanvasRenderingContext2D, x0: number, x1: number, at: number, color: string, dash: number[], width: number) {
  ctx.setLineDash(dash);
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(x0, Math.round(at) + 0.5);
  ctx.lineTo(x1, Math.round(at) + 0.5);
  ctx.stroke();
  ctx.setLineDash([]);
}
