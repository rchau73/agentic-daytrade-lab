// #399: scrolling the DOM's ladder to other levels, and its way back to the price (owner,
// 2026-12-28: "keep a couple of seconds once released and then come back to current price and
// centered"). The wheel, a trackpad, a drag (mouse or touch) and the keys move it by whole rows;
// `returnS` seconds after the last movement it comes back (with auto-center on; off, it stays
// until ⟳ Center). Pure: the component feeds it the events and the clock.

/** A wheel event's movement in px: lines (deltaMode 1) are a row each, pages (2) the ladder. */
export function wheelPx(deltaY: number, deltaMode: number, rowPx: number, rows: number): number {
  if (deltaMode === 1) return deltaY * rowPx;
  if (deltaMode === 2) return deltaY * rowPx * rows;
  return deltaY;
}

/** Whole rows out of a running total of px (a trackpad sends many small deltas), and what is
 * left for the next event. Down the screen (positive px) is lower prices: negative rows. */
export function pxToRows(totalPx: number, rowPx: number): { rows: number; restPx: number } {
  const whole = Math.trunc(totalPx / rowPx);
  return { rows: -whole, restPx: totalPx - whole * rowPx };
}

/** A drag: the rows follow the hand, as a page does (dragging down shows the higher prices). */
export function dragRows(totalPx: number, rowPx: number): { rows: number; restPx: number } {
  const whole = Math.trunc(totalPx / rowPx);
  return { rows: whole, restPx: totalPx - whole * rowPx };
}

/** The keys on the focused ladder: ↑/↓ a row, PageUp/PageDown half the ladder; null for others. */
export function keyRows(key: string, rows: number): number | null {
  const page = Math.max(1, Math.floor(rows / 2));
  switch (key) {
    case "ArrowUp":
      return 1;
    case "ArrowDown":
      return -1;
    case "PageUp":
      return page;
    case "PageDown":
      return -page;
    default:
      return null;
  }
}

/** Whole seconds left before the ladder comes back: `returnS` after `lastMoveMs`, at least 0. */
export function secondsLeft(lastMoveMs: number, nowMs: number, returnS: number): number {
  return Math.max(0, Math.ceil((lastMoveMs + returnS * 1000 - nowMs) / 1000));
}

/** The chip while scrolled: "↕ scrolled · back in 3s", or with auto-center off what brings it back. */
export function scrollChip(autoCenter: boolean, left: number): string {
  return autoCenter ? `↕ scrolled · back in ${left}s` : "↕ scrolled · ⟳ Center to return";
}

/** One frame of the way back: a share of the rows left (at least one), so it slows as it lands. */
export function backStep(offset: number): number {
  if (offset === 0) return 0;
  const step = Math.max(1, Math.ceil(Math.abs(offset) / 3));
  return Math.sign(offset) * step;
}
