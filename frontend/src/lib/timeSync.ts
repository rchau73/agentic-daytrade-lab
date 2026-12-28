// The 5 min chart's time axis, shared with the macro panes under it (#350): the times at its left
// and right edges (past the last bar too: its right offset), its price scale's width (so the panes'
// plots line up with its own) and the crosshair's time. The 5 min chart says them here; the panes
// follow. One page, one 5 min chart: a small listener set, as zoom.ts' "Reset layout".

/** The 5 min chart's visible span in UTC seconds (fractional: the edges fall between bars), and
 * the width in px of its right price scale. */
export interface SharedRange {
  from: number;
  to: number;
  scaleWidth: number;
}

type RangeListener = (range: SharedRange) => void;
/** The crosshair's bar time in UTC seconds (null: it left), and who moved it. */
type CrosshairListener = (time: number | null, from: string) => void;

const rangeListeners = new Set<RangeListener>();
const crosshairListeners = new Set<CrosshairListener>();
let lastRange: SharedRange | null = null;

/** The 5 min chart's span now, or null before it has framed its bars. */
export function sharedRange(): SharedRange | null {
  return lastRange;
}

export function publishRange(range: SharedRange): void {
  if (
    lastRange &&
    lastRange.from === range.from &&
    lastRange.to === range.to &&
    lastRange.scaleWidth === range.scaleWidth
  )
    return;
  lastRange = range;
  for (const listener of rangeListeners) listener(range);
}

export function onRange(listener: RangeListener): () => void {
  rangeListeners.add(listener);
  return () => rangeListeners.delete(listener);
}

export function publishCrosshair(time: number | null, from: string): void {
  for (const listener of crosshairListeners) listener(time, from);
}

export function onCrosshair(listener: CrosshairListener): () => void {
  crosshairListeners.add(listener);
  return () => crosshairListeners.delete(listener);
}

/** The time at a logical index of a chart whose bars are `step` seconds apart, from its last
 * bar (the 5 min candles have no gap: a quiet bar is a flat candle). */
export function timeAtLogical(logical: number, lastIndex: number, lastTime: number, step: number): number {
  return lastTime + (logical - lastIndex) * step;
}

/** The logical index of a time on a grid of `step` seconds from `firstTime` (the panes' grid). */
export function logicalAtTime(time: number, firstTime: number, step: number): number {
  return (time - firstTime) / step;
}
