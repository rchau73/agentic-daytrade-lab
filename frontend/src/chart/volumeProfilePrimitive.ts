// Paints `volumeProfile.ts`'s model (#247) on the 5 min and 30 s charts' price panes (#257): the
// node band across the pane, the histogram at the right edge (at most `MAX_SHARE` of the pane's
// width, the value area's bins stronger, the buyers' part of each bin brighter), the POC line with
// its tag, and a dotted line at the anchor's time, placed on each chart's own time axis (an anchor
// older than the view gets a tag at the left edge instead). In the "bottom" layer, under the candles, so they stay
// readable; it never widens the price scale. `hitTest` names the histogram and the POC line, so the
// chart's crosshair handler shows the profile's tooltip.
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
import { anchorMark, EMPTY_PROFILE, type AnchorMark, type ProfileModel } from "./volumeProfile";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

export const PROFILE_ID = "vpvr";
/** The histogram's longest bar, as a share of the pane's width. */
const MAX_SHARE = 0.22;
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
  private box: { x0: number; y0: number; y1: number; poc: number | null } | null = null;
  /** The anchor as last drawn (#257), for the browser tests. */
  private anchorDrawn: AnchorMark = null;
  private readonly views: IPrimitivePaneView[];

  constructor(private readonly xOf: (time: number) => number | null) {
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

  drawn(): ProfileModel {
    return this.model;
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
    const onBars = x >= box.x0 && y >= box.y0 && y <= box.y1;
    const onPoc = box.poc !== null && Math.abs(y - box.poc) <= 3;
    if (!onBars && !onPoc) return null;
    return { externalId: PROFILE_ID, zOrder: "bottom", cursorStyle: "help", hitTestPriority: 0, itemType: "primitive" };
  }

  private draw(target: Target): void {
    const series = this.series;
    const model = this.model;
    this.box = null;
    this.anchorDrawn = null;
    if (!series || model.bars.length === 0) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const width = mediaSize.width;
      const y = (price: number) => series.priceToCoordinate(price);
      const longest = width * MAX_SHARE;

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
        ctx.fillStyle = withAlpha(tokens.profile, alpha);
        ctx.fillRect(width - length, at, length, h);
        // the buyers' part, from the right edge, a little brighter
        ctx.fillStyle = withAlpha(tokens.profile, Math.min(1, alpha + BUY_EXTRA));
        ctx.fillRect(width - length * bar.buyShare, at, length * bar.buyShare, h);
        y0 = Math.min(y0, at);
        y1 = Math.max(y1, at + h);
      }

      let pocY: number | null = null;
      if (model.poc !== null) {
        pocY = y(model.poc);
        if (pocY !== null) {
          const crisp = Math.round(pocY) + 0.5;
          ctx.strokeStyle = tokens.profile;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(0, crisp);
          ctx.lineTo(width, crisp);
          ctx.stroke();
          const text = `POC ${formatPrice(model.poc)}`;
          ctx.font = FONT;
          ctx.textBaseline = "middle";
          const w = ctx.measureText(text).width + 8;
          const tx = width - longest - w - 4;
          ctx.fillStyle = withAlpha(tokens.chart, 0.85);
          ctx.fillRect(tx, crisp - 15, w, 13);
          ctx.fillStyle = tokens.profile;
          ctx.fillText(text, tx + 4, crisp - 8);
        }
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

      this.box = Number.isFinite(y0) ? { x0: width - longest, y0, y1, poc: pocY } : null;
    });
  }
}
