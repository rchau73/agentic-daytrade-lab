import { useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import {
  COLS,
  describe,
  GAP_PX,
  moveItem,
  panelDef,
  resizeItem,
  ROW_PX,
  type Layout,
  type PanelId,
} from "../lib/layout";

/** What a panel gets to draw: its move handle, for the panel's own header. */
export type RenderPanel = (id: PanelId, grip: ReactNode) => ReactNode;

type Kind = "move" | "resize";

interface Drag {
  kind: Kind;
  id: PanelId;
  pointer: number;
  startX: number;
  startY: number;
  start: Layout;
  /** The layout the last pointer move gave: what a release saves. */
  last: Layout;
  /** A column step and a row step, in px, when the drag started. */
  colPx: number;
  rowPx: number;
}

/** The handle an event came from: its `data-kind` and `data-panel`. */
function handleOf(event: { currentTarget: HTMLElement }): { kind: Kind; id: PanelId } | null {
  const { kind, panel } = event.currentTarget.dataset;
  if ((kind !== "move" && kind !== "resize") || !panel) return null;
  return { kind, id: panel as PanelId };
}

const STEP: Record<string, [number, number] | undefined> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

/** The Overview's panels on a grid (#156, handoff "Layout"): each moves by the handle in its
 * header and resizes by its bottom-right corner, with the mouse or the arrow keys. `onChange`
 * gets every step; `commit` is true when the step is final (to be saved). The panels stay in one
 * DOM order whatever their place, so a chart is never re-mounted by a move. */
export function PanelGrid({
  layout,
  onChange,
  render,
}: {
  layout: Layout;
  onChange: (layout: Layout, commit: boolean) => void;
  render: RenderPanel;
}) {
  const grid = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [active, setActive] = useState<PanelId | null>(null);
  const [said, setSaid] = useState("");
  const help = useId();

  const step = (kind: Kind, base: Layout, id: PanelId, dx: number, dy: number): Layout => {
    const at = base.find((i) => i.id === id);
    if (!at) return base;
    return kind === "move" ? moveItem(base, id, at.x + dx, at.y + dy) : resizeItem(base, id, at.w + dx, at.h + dy);
  };
  const announce = (kind: Kind, next: Layout, id: PanelId) => {
    const at = next.find((i) => i.id === id);
    if (at) setSaid(`${panelDef(id).name} ${kind === "move" ? "moved" : "resized"}: ${describe(at)}.`);
  };

  // One set of handlers for every handle: the handle says what it does and to which panel.
  const onPointerDown = (event: PointerEvent<HTMLButtonElement>) => {
    const target = handleOf(event);
    if (event.button !== 0 || !grid.current || !target) return;
    event.preventDefault();
    const width = grid.current.getBoundingClientRect().width;
    drag.current = {
      ...target,
      pointer: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      start: layout,
      last: layout,
      colPx: (width + GAP_PX) / COLS,
      rowPx: ROW_PX + GAP_PX,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
    event.currentTarget.focus();
    setActive(target.id);
  };
  const onPointerMove = (event: PointerEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (!d || d.pointer !== event.pointerId) return;
    const dx = Math.round((event.clientX - d.startX) / d.colPx);
    const dy = Math.round((event.clientY - d.startY) / d.rowPx);
    d.last = step(d.kind, d.start, d.id, dx, dy);
    onChange(d.last, false);
  };
  const finish = (event: PointerEvent<HTMLButtonElement>, commit: boolean) => {
    const d = drag.current;
    if (!d || d.pointer !== event.pointerId) return;
    drag.current = null;
    setActive(null);
    if (commit) {
      onChange(d.last, true);
      announce(d.kind, d.last, d.id);
    } else onChange(d.start, false);
  };
  const onPointerUp = (event: PointerEvent<HTMLButtonElement>) => finish(event, true);
  const onPointerCancel = (event: PointerEvent<HTMLButtonElement>) => finish(event, false);
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (event.key === "Escape" && d) {
      // A drag in progress goes back to where it started.
      drag.current = null;
      setActive(null);
      onChange(d.start, false);
      return;
    }
    const delta = STEP[event.key];
    const target = handleOf(event);
    if (!delta || d || !target) return;
    event.preventDefault();
    const next = step(target.kind, layout, target.id, delta[0], delta[1]);
    onChange(next, true);
    announce(target.kind, next, target.id);
  };
  const handlers = { onPointerDown, onPointerMove, onPointerUp, onPointerCancel, onKeyDown, "aria-describedby": help };

  return (
    <div className="min-w-0">
      <p id={help} className="sr-only">
        Drag, or press the arrow keys: one column or one row per press. Panels in the way move down.
      </p>
      <p className="sr-only" aria-live="polite" data-testid="layout-status">
        {said}
      </p>
      <div
        ref={grid}
        className="grid min-w-0"
        style={{
          gridTemplateColumns: `repeat(${COLS}, minmax(0, 1fr))`,
          gridAutoRows: `${ROW_PX}px`,
          gap: `${GAP_PX}px`,
        }}
        data-testid="panel-grid"
      >
        {layout.map((item) => {
          const name = panelDef(item.id).name;
          const grip = (
            <button
              type="button"
              {...handlers}
              data-kind="move"
              data-panel={item.id}
              aria-label={`Move the ${name}`}
              title="Move: drag, or the arrow keys"
              data-testid={`move-${item.id}`}
              className="inline-flex h-6 w-6 shrink-0 cursor-grab touch-none items-center justify-center rounded-md text-[14px] leading-none text-muted hover:bg-line hover:text-text active:cursor-grabbing"
            >
              <span aria-hidden>⠿</span>
            </button>
          );
          return (
            <div
              key={item.id}
              data-testid={`panel-${item.id}`}
              data-x={item.x}
              data-y={item.y}
              data-w={item.w}
              data-h={item.h}
              className={`relative flex min-h-0 min-w-0 flex-col rounded-[var(--radius-card)] [&>section]:min-h-0 [&>section]:flex-1 [&>section]:overflow-auto [&>section>*]:shrink-0 ${
                active === item.id ? "z-10 outline-2 outline-info" : ""
              }`}
              style={{ gridColumn: `${item.x + 1} / span ${item.w}`, gridRow: `${item.y + 1} / span ${item.h}` }}
            >
              {render(item.id, grip)}
              <button
                type="button"
                {...handlers}
                data-kind="resize"
                data-panel={item.id}
                aria-label={`Resize the ${name}`}
                title="Resize: drag, or the arrow keys (← → width, ↑ ↓ height)"
                data-testid={`resize-${item.id}`}
                className="absolute right-0 bottom-0 z-10 flex h-5 w-5 cursor-nwse-resize touch-none items-end justify-end rounded-br-[var(--radius-card)] p-0.5 text-muted hover:text-text"
              >
                <svg aria-hidden width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor">
                  <path d="M9 1 1 9M9 5 5 9" strokeWidth="1.5" strokeLinecap="round" />
                </svg>
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
