// The owner's flow labels on a review chart (#326): a flag on the time axis at each label's time
// ("⚑ Absorb"), and a thin dotted line up the price pane there. Read only: `hitTest` finds
// nothing, so the pointer never grabs a flag (they are edited from the event log's list).
import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  ISeriesPrimitiveAxisView,
  PrimitiveHoveredItem,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  Time,
} from "lightweight-charts";
import type { FlowFlag } from "../lib/flowLabels";
import { tokens, withAlpha } from "../lib/tokens";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

export const FLAG_COLOR = tokens.case;

export class FlowLabelsPrimitive implements ISeriesPrimitive<Time> {
  private requestUpdate: (() => void) | null = null;
  private flags: readonly FlowFlag[] = [];
  private axis: ISeriesPrimitiveAxisView[] = [];
  private readonly views: IPrimitivePaneView[];

  /** `xOf`: a time's x on the chart (the levels primitive's, which places a time between bars). */
  constructor(private readonly xOf: (time: number) => number | null) {
    const renderer: IPrimitivePaneRenderer = { draw: (target) => this.draw(target) };
    this.views = [{ zOrder: (): PrimitivePaneViewZOrder => "top", renderer: () => renderer }];
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.requestUpdate = null;
  }

  setFlags(flags: readonly FlowFlag[]): void {
    this.flags = flags;
    this.axis = flags.map((flag) => ({
      coordinate: () => this.xOf(flag.time) ?? -100,
      text: () => flag.text,
      textColor: () => tokens.bg,
      backColor: () => FLAG_COLOR,
      visible: () => this.xOf(flag.time) !== null,
    }));
    this.requestUpdate?.();
  }

  drawn(): readonly FlowFlag[] {
    return this.flags;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }

  timeAxisViews(): readonly ISeriesPrimitiveAxisView[] {
    return this.axis;
  }

  hitTest(): PrimitiveHoveredItem | null {
    return null;
  }

  private draw(target: Target): void {
    if (this.flags.length === 0) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.strokeStyle = withAlpha(FLAG_COLOR, 0.7);
      ctx.lineWidth = 1;
      ctx.setLineDash([2, 3]);
      for (const flag of this.flags) {
        const x = this.xOf(flag.time);
        if (x === null || x < 0 || x > mediaSize.width) continue;
        ctx.beginPath();
        ctx.moveTo(Math.round(x) + 0.5, 0);
        ctx.lineTo(Math.round(x) + 0.5, mediaSize.height);
        ctx.stroke();
      }
      ctx.setLineDash([]);
    });
  }
}
