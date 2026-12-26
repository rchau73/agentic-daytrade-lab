// Paints the bot's own trade on the 5 min and 30 s charts (`lib/botOrders.ts`): its position line
// (solid, the side's colour, "Bot · Long 2/5 · …"), a stop line per price, a target line per exit
// step and its resting entries, each labelled "BOT · …" with its price on the axis, in the bot's
// own dashes. A line the bot just moved keeps a faint trail where it was, fading out.
//
// Read only: it records no hits, and `hitTest` finds nothing, so the pointer never grabs a bot
// line (the manual desk's gestures act on the manual lines only).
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
import { priceText, type PositionLine } from "../lib/manual";
import type { BotLine } from "../lib/botOrders";
import { positionColor, ROLE_COLOR } from "./manualPrimitive";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

const FONT = "11px Inter, ui-sans-serif, system-ui, sans-serif";
const BOX_H = 16;

export interface BotModel {
  lines: BotLine[];
  /** The bot trade at its average entry; null with none. */
  position: PositionLine | null;
}

export const EMPTY_BOT: BotModel = { lines: [], position: null };

export class BotPrimitive implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private model: BotModel = EMPTY_BOT;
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

  setModel(model: BotModel): void {
    this.model = model;
    this.axis = this.axisViews(model);
    this.requestUpdate?.();
  }

  drawn(): BotModel {
    return this.model;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  priceAxisViews(): readonly ISeriesPrimitiveAxisView[] {
    return this.axis;
  }

  /** Read only: nothing of the bot's is under the pointer. */
  hitTest(): PrimitiveHoveredItem | null {
    return null;
  }

  private axisViews(model: BotModel): ISeriesPrimitiveAxisView[] {
    const at = (price: number) => () => this.series?.priceToCoordinate(price) ?? -100;
    const views: ISeriesPrimitiveAxisView[] = model.lines.map((line) => ({
      coordinate: at(line.price),
      text: () => priceText(line.price),
      textColor: () => tokens.bg,
      backColor: () => ROLE_COLOR[line.role],
    }));
    const position = model.position;
    if (position) {
      views.push({
        coordinate: at(position.price),
        text: () => priceText(position.price),
        textColor: () => tokens.bg,
        backColor: () => positionColor(position),
      });
    }
    return views;
  }

  private draw(target: Target): void {
    const series = this.series;
    if (!series) return;
    const { lines, position } = this.model;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const width = mediaSize.width;
      ctx.font = FONT;
      ctx.textBaseline = "middle";
      if (position) {
        const y = series.priceToCoordinate(position.price);
        if (y !== null) {
          const color = positionColor(position);
          stroke(ctx, width, y, color, [], 2);
          label(ctx, position.text, Math.max(4, width - ctx.measureText(position.text).width - 18), y, color, []);
        }
      }
      let lastBottom = -Infinity;
      for (const line of [...lines].sort((a, b) => b.price - a.price)) {
        const y = series.priceToCoordinate(line.price);
        if (y === null) continue;
        const color = ROLE_COLOR[line.role];
        if (line.from !== null && line.fade > 0) {
          const from = series.priceToCoordinate(line.from);
          if (from !== null) stroke(ctx, width, from, withAlpha(color, 0.5 * line.fade), [2, 3], 1);
        }
        stroke(ctx, width, y, color, line.dash, 1.25);
        const text = line.note ? `${line.text} · ${line.note}` : line.text;
        lastBottom = label(ctx, text, 4, y, color, line.dash, lastBottom);
      }
    });
  }
}

/** A label box over its line (just under the one above when they would overlap); its bottom. */
function label(
  ctx: CanvasRenderingContext2D,
  text: string,
  bx: number,
  y: number,
  color: string,
  dash: readonly number[],
  lastBottom = -Infinity,
): number {
  const w = ctx.measureText(text).width + 10;
  const by = Math.max(0, y - BOX_H - 2, lastBottom + 1);
  ctx.fillStyle = withAlpha(tokens.chart, 0.9);
  ctx.fillRect(bx, by, w, BOX_H);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.setLineDash(dash.length ? [2, 2] : []);
  ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, BOX_H - 1);
  ctx.setLineDash([]);
  ctx.fillStyle = color;
  ctx.fillText(text, bx + 5, by + BOX_H / 2 + 0.5);
  return by + BOX_H;
}

function stroke(ctx: CanvasRenderingContext2D, width: number, at: number, color: string, dash: readonly number[], lineWidth: number) {
  ctx.setLineDash([...dash]);
  ctx.strokeStyle = color;
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  ctx.moveTo(0, Math.round(at) + 0.5);
  ctx.lineTo(width, Math.round(at) + 0.5);
  ctx.stroke();
  ctx.setLineDash([]);
}
