// Paints `volumeProfile.ts`'s model (#247) on the 5 min and 30 s charts' price panes (#257): the
// node band across the pane, the histogram at the right edge (at most its slot's share of the pane's
// width, the value area's bins stronger, the buyers' part of each bin brighter), the POC line with
// its tag, and a dotted line at the anchor's time, placed on each chart's own time axis (an anchor
// older than the view gets a tag at the left edge instead). In the "bottom" layer, under the candles, so they stay
// readable; it never widens the price scale. `hitTest` names the histogram and the POC line, so the
// chart's crosshair handler shows the profile's tooltip.
// #396: one primitive per profile, the anchored ("swing", `PROFILE_ID`) and the day's ("day",
// `DAY_PROFILE_ID`, its own tint, its lines dashed and its tags "Day POC …"); each draws its POC
// (red), VAH (pink, #416) and VAL (orange) lines across the pane with a tag in the text colour, and
// its histogram in the slot the chart's span gives it (`profileSlots`).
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
import { formatPrice } from "./chartData";
import type { ProfileMark } from "../lib/domProfile";
import { anchorMark, EMPTY_PROFILE, FULL_SLOT, type AnchorMark, type ProfileKind, type ProfileModel, type ProfileSlot } from "./volumeProfile";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

export const PROFILE_ID = "vpvr";
export const DAY_PROFILE_ID = "vpvr-day";
/** #396: each line's colour. */
const LINE_COLOR: Record<ProfileMark, string> = { POC: tokens.poc, VAH: tokens.vah, VAL: tokens.val };
/** #396: the day's lines' dash (the swing's are solid). */
const DAY_DASH = [6, 4];

/** #396: a line as last drawn, for the browser tests. */
export interface DrawnLine {
  mark: ProfileMark;
  price: number;
  y: number;
  dashed: boolean;
  color: string;
}
const FONT = "11px Inter, ui-sans-serif, system-ui, sans-serif";
const NODE_ALPHA = 0.1;
const BAR_ALPHA = 0.22;
const VALUE_ALPHA = 0.4;
const BUY_EXTRA = 0.15;

export class VolumeProfilePrimitive implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private model: ProfileModel = EMPTY_PROFILE;
  /** The histogram's box and the POC line as last drawn, for `hitTest`. */
  private box: { x0: number; x1: number; y0: number; y1: number; lines: number[] } | null = null;
  private slot: ProfileSlot = FULL_SLOT;
  private linesDrawn: DrawnLine[] = [];
  /** The anchor as last drawn (#257), for the browser tests. */
  private anchorDrawn: AnchorMark = null;
  private readonly views: IPrimitivePaneView[];

  constructor(
    private readonly xOf: (time: number) => number | null,
    private readonly kind: ProfileKind = "swing",
  ) {
    const renderer: IPrimitivePaneRenderer = { draw: (target) => this.draw(target) };
    this.views = [{ zOrder: (): PrimitivePaneViewZOrder => "bottom", renderer: () => renderer }];
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.series = param.series;
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.series = this.requestUpdate = null;
  }

  setModel(model: ProfileModel): void {
    this.model = model;
    this.requestUpdate?.();
  }

  /** #396: where the histogram goes (the chart's span: one profile, or both side by side). */
  setSlot(slot: ProfileSlot): void {
    if (slot.offset === this.slot.offset && slot.share === this.slot.share) return;
    this.slot = slot;
    this.requestUpdate?.();
  }

  drawn(): ProfileModel {
    return this.model;
  }

  /** #396: the POC, VAH and VAL lines as last drawn. */
  drawnLines(): DrawnLine[] {
    return this.model.bars.length === 0 ? [] : this.linesDrawn;
  }

  get id(): string {
    return this.kind === "day" ? DAY_PROFILE_ID : PROFILE_ID;
  }

  /** Where the anchor's line was last drawn: at x, off the "left" or "right" edge, or null. */
  drawnAnchor(): AnchorMark {
    return this.model.bars.length === 0 ? null : this.anchorDrawn;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    const box = this.box;
    if (!box || this.model.bars.length === 0) return null;
    const onBars = x >= box.x0 && x <= box.x1 && y >= box.y0 && y <= box.y1;
    const onLine = box.lines.some((at) => Math.abs(y - at) <= 3);
    if (!onBars && !onLine) return null;
    return { externalId: this.id, zOrder: "bottom", cursorStyle: "help", hitTestPriority: 0, itemType: "primitive" };
  }

  private draw(target: Target): void {
    const series = this.series;
    const model = this.model;
    this.box = null;
    this.anchorDrawn = null;
    this.linesDrawn = [];
    if (!series || model.bars.length === 0) return;
    const day = this.kind === "day";
    const tint = day ? tokens.profileDay : tokens.profile;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const width = mediaSize.width;
      const y = (price: number) => series.priceToCoordinate(price);
      const longest = width * this.slot.share;
      // the histogram's right edge: the pane's, or left of the other profile's with "Both"
      const right = width * (1 - this.slot.offset);

      if (model.node) {
        const top = y(model.node.high);
        const bottom = y(model.node.low);
        if (top !== null && bottom !== null) {
          ctx.fillStyle = withAlpha(tokens.profile, NODE_ALPHA);
          ctx.fillRect(0, Math.min(top, bottom), width, Math.max(1, Math.abs(bottom - top)));
          ctx.setLineDash([2, 3]);
          ctx.strokeStyle = withAlpha(tokens.profile, 0.6);
          ctx.lineWidth = 1;
          for (const edge of [top, bottom]) {
            ctx.beginPath();
            ctx.moveTo(0, Math.round(edge) + 0.5);
            ctx.lineTo(width, Math.round(edge) + 0.5);
            ctx.stroke();
          }
          ctx.setLineDash([]);
        }
      }

      let y0 = Infinity;
      let y1 = -Infinity;
      for (const bar of model.bars) {
        const top = y(bar.high);
        const bottom = y(bar.low);
        if (top === null || bottom === null) continue;
        const h = Math.max(1, Math.abs(bottom - top) - 0.5);
        const at = Math.min(top, bottom);
        const length = bar.share * longest;
        const alpha = bar.value ? VALUE_ALPHA : BAR_ALPHA;
        ctx.fillStyle = withAlpha(tint, alpha);
        ctx.fillRect(right - length, at, length, h);
        // the buyers' part, from the right edge, a little brighter
        ctx.fillStyle = withAlpha(tint, Math.min(1, alpha + BUY_EXTRA));
        ctx.fillRect(right - length * bar.buyShare, at, length * bar.buyShare, h);
        y0 = Math.min(y0, at);
        y1 = Math.max(y1, at + h);
      }

      // #396: the POC, VAH and VAL lines across the pane, each with its tag left of the histogram
      // (the VAL's under its line, the others' over it, so a narrow value area keeps them apart)
      const lineYs: number[] = [];
      ctx.font = FONT;
      ctx.textBaseline = "middle";
      for (const line of model.lines) {
        const ly = y(line.price);
        if (ly === null) continue;
        const crisp = Math.round(ly) + 0.5;
        const color = LINE_COLOR[line.mark];
        ctx.setLineDash(day ? DAY_DASH : []);
        ctx.strokeStyle = color;
        ctx.lineWidth = line.mark === "POC" ? 1.5 : 1;
        ctx.beginPath();
        ctx.moveTo(0, crisp);
        ctx.lineTo(width, crisp);
        ctx.stroke();
        ctx.setLineDash([]);
        const text = `${day ? "Day " : ""}${line.mark} ${formatPrice(line.price)}`;
        const w = ctx.measureText(text).width + 10;
        const tx = right - longest - w - 4;
        const top = line.mark === "VAL" ? crisp + 2 : crisp - 15;
        ctx.fillStyle = withAlpha(tokens.chart, 0.85);
        ctx.fillRect(tx, top, w, 13);
        ctx.fillStyle = color; // the line's colour as the tag's left edge
        ctx.fillRect(tx, top, 3, 13);
        ctx.fillStyle = tokens.text;
        ctx.fillText(text, tx + 6, top + 7);
        lineYs.push(ly);
        this.linesDrawn.push({ mark: line.mark, price: line.price, y: ly, dashed: day, color });
      }

      const mark = model.anchor ? anchorMark(this.xOf(model.anchor.time), width) : null;
      this.anchorDrawn = mark;
      if (mark === "left") {
        ctx.font = FONT;
        ctx.textBaseline = "top";
        ctx.fillStyle = tokens.profile;
        ctx.fillText("◂ VPVR anchor", 4, 4);
      } else if (mark !== null && mark !== "right") {
        const ax = mark.x;
        ctx.setLineDash([2, 4]);
        ctx.strokeStyle = withAlpha(tokens.profile, 0.7);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(Math.round(ax) + 0.5, 0);
        ctx.lineTo(Math.round(ax) + 0.5, mediaSize.height);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.font = FONT;
        ctx.textBaseline = "top";
        ctx.fillStyle = tokens.profile;
        ctx.fillText("VPVR anchor", Math.round(ax) + 4, 4);
      }

      this.box = Number.isFinite(y0) ? { x0: right - longest, x1: right, y0, y1, lines: lineYs } : null;
    });
  }
}
