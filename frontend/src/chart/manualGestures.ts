// The manual desk's gestures on one chart (#270), the 5 min and 30 s charts only:
//   - holding Shift (a long) or Alt (a short) over the price pane draws the order preview at the
//     mouse's price, snapped to the tick; an armed Buy or Sell button does the same;
//   - only the click sends the order; releasing the key, or Esc, removes the preview;
//   - click, hold and drag a line to move it; releasing the click sends the move;
//   - the X on a pending entry's line cancels it.
//
// Lightweight Charts listens to mouse and touch events on its own elements, so the handlers sit
// on the chart's container in the capture phase: a manual gesture's pointerdown is stopped and
// its default prevented (no compat mousedown: the chart neither pans nor picks a candle), and the
// chart's scroll and scale are off while a line is dragged.
import type { IChartApi, ISeriesApi, SeriesType } from "lightweight-charts";
import { onTick, preview, type ManualLine, type PositionLine } from "../lib/manual";
import type { TradeSide } from "../schema";
import type { DragLine, ManualPrimitive } from "./manualPrimitive";

export interface ManualHandlers {
  order(side: TradeSide, price: number): void;
  move(label: string, from: number, to: number): void;
  cancel(label: string): void;
  disarm(): void;
}

/** What the chart needs from the desk to draw and to accept gestures. */
export interface ManualInput {
  lines: ManualLine[];
  last: number | null;
  armed: TradeSide | null;
  /** New orders allowed (the toolbar's reason is null). */
  orders: boolean;
  /** Moves and cancels allowed. */
  manage: boolean;
  /** The open manual trade's line (not draggable); null with none. */
  position?: PositionLine | null;
}

export const NO_MANUAL: ManualInput = { lines: [], last: null, armed: null, orders: false, manage: false };

export interface Keys {
  shift: boolean;
  alt: boolean;
}

/** The side a click would send: Shift a long, Alt a short, else the armed button; both keys:
 * none (an ambiguous gesture sends nothing). */
export function gestureSide(keys: Keys, armed: TradeSide | null): TradeSide | null {
  if (keys.shift && keys.alt) return null;
  if (keys.shift) return "buy";
  if (keys.alt) return "sell";
  return armed;
}

function editable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
}

const SWALLOWED = ["mousedown", "mouseup", "click", "dblclick"] as const;
const TOUCH = ["touchstart", "touchmove", "touchend"] as const;

export class ManualGestures {
  private input: ManualInput = NO_MANUAL;
  private handlers: ManualHandlers | null = null;
  private pointer: { x: number; y: number } | null = null;
  private keys: Keys = { shift: false, alt: false };
  private drag: DragLine | null = null;
  /** A manual gesture is under way: the chart's own mouse handlers get nothing until it ends. */
  private swallow = false;
  private readonly cleanup: (() => void)[] = [];

  constructor(
    private readonly container: HTMLElement,
    private readonly chart: IChartApi,
    private readonly series: ISeriesApi<SeriesType>,
    private readonly primitive: ManualPrimitive,
    private readonly pane: () => { width: number; height: number },
  ) {
    this.listen(container, "pointerdown", this.onDown as EventListener, true);
    this.listen(container, "pointermove", this.onMove as EventListener, true);
    this.listen(container, "pointerleave", this.onLeave as EventListener, false);
    this.listen(window, "pointerup", this.onUp as EventListener, true);
    this.listen(window, "pointercancel", this.onCancelPointer as EventListener, true);
    this.listen(window, "keydown", this.onKey as EventListener, false);
    this.listen(window, "keyup", this.onKey as EventListener, false);
    this.listen(window, "blur", this.onBlur, false);
    for (const type of [...SWALLOWED, ...TOUCH]) this.listen(container, type, this.onSwallowed, true);
  }

  private listen(target: EventTarget, type: string, fn: EventListener, capture: boolean): void {
    target.addEventListener(type, fn, { capture, passive: false });
    this.cleanup.push(() => target.removeEventListener(type, fn, { capture }));
  }

  setHandlers(handlers: ManualHandlers | null): void {
    this.handlers = handlers;
  }

  sync(input: ManualInput): void {
    this.input = input;
    // a line the state dropped (filled, cancelled) cannot be dragged on
    if (this.drag && !input.lines.some((l) => l.label === this.drag?.label)) this.endDrag(false);
    this.render();
  }

  /** The browser tests' view of the gesture state. */
  state(): { keys: Keys; dragging: string | null } {
    return { keys: { ...this.keys }, dragging: this.drag?.label ?? null };
  }

  destroy(): void {
    for (const fn of this.cleanup) fn();
    this.cleanup.length = 0;
  }

  /** The pointer in the price pane's coordinates; null outside it (the price scale, a lower pane). */
  private local(event: { clientX: number; clientY: number }): { x: number; y: number } | null {
    const rect = this.container.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    const pane = this.pane();
    return x >= 0 && y >= 0 && x <= pane.width && y <= pane.height ? { x, y } : null;
  }

  private priceAt(y: number): number | null {
    const price = this.series.coordinateToPrice(y);
    return price === null ? null : onTick(price);
  }

  private render(): void {
    const side = gestureSide(this.keys, this.input.armed);
    let shown = null;
    if (!this.drag && side && this.pointer && this.input.orders && this.input.last !== null) {
      const price = this.priceAt(this.pointer.y);
      if (price !== null) shown = preview(side, price, this.input.last);
    }
    this.primitive.setModel({ lines: this.input.lines, preview: shown, drag: this.drag, position: this.input.position ?? null });
  }

  private readonly onSwallowed = (event: Event) => {
    if (!this.swallow) return;
    event.stopPropagation();
    if (event.cancelable && event.type !== "click") event.preventDefault();
    if (event.type === "click" || event.type === "touchend") this.swallow = false;
  };

  private readonly onDown = (event: PointerEvent) => {
    this.swallow = false; // a gesture whose click never came (released off the chart) is over
    if (event.button !== 0) return;
    const at = this.local(event);
    if (!at) return;
    this.keys = { shift: event.shiftKey, alt: event.altKey };
    const hit = this.primitive.hitAt(at.x, at.y);
    const stop = () => {
      event.stopPropagation();
      event.preventDefault();
      this.swallow = true;
    };
    if (hit && this.input.manage) {
      const line = this.input.lines.find((l) => l.label === hit.label);
      if (!line) return;
      stop();
      if (hit.part === "x") {
        if (line.cancellable) this.handlers?.cancel(line.label);
        return;
      }
      if (!line.draggable) return;
      this.drag = { label: line.label, from: line.price, price: line.price };
      this.chart.applyOptions({ handleScroll: false, handleScale: false });
      try {
        this.container.setPointerCapture(event.pointerId);
      } catch {
        // a synthetic event has no active pointer: the window's pointerup still ends the drag
      }
      this.render();
      return;
    }
    const side = gestureSide(this.keys, this.input.armed);
    if (!side || !this.input.orders) return;
    const price = this.priceAt(at.y);
    if (price === null) return;
    stop();
    this.handlers?.order(side, price);
  };

  private readonly onMove = (event: PointerEvent) => {
    this.pointer = this.local(event);
    this.keys = { shift: event.shiftKey, alt: event.altKey };
    if (this.drag) {
      event.stopPropagation();
      const rect = this.container.getBoundingClientRect();
      const price = this.priceAt(Math.max(0, Math.min(this.pane().height, event.clientY - rect.top)));
      if (price !== null) this.drag = { ...this.drag, price };
    }
    this.render();
  };

  private readonly onLeave = () => {
    if (this.drag) return;
    this.pointer = null;
    this.render();
  };

  private readonly onUp = () => {
    if (this.drag) this.endDrag(true);
  };

  private readonly onCancelPointer = () => {
    if (this.drag) this.endDrag(false);
  };

  private endDrag(send: boolean): void {
    const drag = this.drag;
    this.drag = null;
    this.chart.applyOptions({ handleScroll: true, handleScale: true });
    if (send && drag && Math.abs(drag.price - drag.from) > 1e-9) this.handlers?.move(drag.label, drag.from, drag.price);
    this.render();
  }

  private readonly onKey = (event: KeyboardEvent) => {
    if (editable(event.target)) return;
    if (event.type === "keydown" && event.key === "Escape") {
      if (this.drag) this.endDrag(false);
      this.keys = { shift: false, alt: false };
      this.handlers?.disarm();
      this.render();
      return;
    }
    if (event.key !== "Shift" && event.key !== "Alt") return;
    // Alt alone would focus the browser's menu on some systems: not over a manual chart
    if (event.key === "Alt" && this.pointer) event.preventDefault();
    this.keys = { shift: event.shiftKey, alt: event.altKey };
    this.render();
  };

  private readonly onBlur = () => {
    this.keys = { shift: false, alt: false };
    if (this.drag) this.endDrag(false);
    this.render();
  };
}
