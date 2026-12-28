// The flow state (#325), in shadow: for · neutral · turning · against, per direction, with its
// evidence. Pure, so it is unit-tested without a page. The Overview's chip reads
// `GET /api/flow-state` about once a second (`useFlowState`) and shows the open trade's side, or
// both when flat; the trade review's event log lists the journaled `flow state` changes.
//
// Nothing here trades: the bot journals the state and no order, gate or exit reads it.
import type { FlowStateChange, FlowStateName, FlowStateNow, FlowStateReading, TradeSide } from "../schema";

/** How often the chip asks (ms): the recorder writes a second about once a second. */
export const POLL_MS = 1000;

/** What each state says, short: the chip's word. */
export const STATE_LABEL: Record<FlowStateName, string> = {
  for: "For",
  neutral: "Neutral",
  turning: "Turning",
  against: "Against",
};

/** The chip's colour classes per state (the page's tokens: up, muted, warn, down). */
export const STATE_TONE: Record<FlowStateName, string> = {
  for: "border-up/60 bg-up/15 text-up-text",
  neutral: "border-line text-muted",
  turning: "border-warn/60 bg-warn/15 text-text",
  against: "border-down/60 bg-down/15 text-down-text",
};

const SIDE_LABEL: Record<TradeSide, string> = { buy: "Long", sell: "Short" };

/** The readings to show: the open trade's side alone, or both sides when flat (long first). */
export function shownReadings(now: FlowStateNow | null, openSide: TradeSide | null): { side: TradeSide; reading: FlowStateReading | null }[] {
  const sides: TradeSide[] = openSide ? [openSide] : ["buy", "sell"];
  return sides.map((side) => ({ side, reading: now ? now[side] : null }));
}

/** The hover text: the state, its score, every evidence line. */
export function evidenceTitle(side: TradeSide, reading: FlowStateReading | null, stale: boolean): string {
  if (!reading) return `${SIDE_LABEL[side]}: no reading (too few flow seconds known)`;
  const head = `${SIDE_LABEL[side]}: ${STATE_LABEL[reading.state]} (score ${reading.score >= 0 ? "+" : ""}${reading.score.toFixed(2)})`;
  return [head, ...reading.evidence, stale ? "stale: the newest flow second is older than 1.5 s" : null, "shadow: no order reads it"]
    .filter(Boolean)
    .join("\n");
}

/** The chip's text: "Short · Turning". */
export function chipText(side: TradeSide, reading: FlowStateReading | null): string {
  return `${SIDE_LABEL[side]} · ${reading ? STATE_LABEL[reading.state] : "—"}`;
}

/** A journaled change as the event log's line: "Flow against (was neutral) · rr 0.62". */
export function changeText(change: FlowStateChange): string {
  const was = change.previous ? ` (was ${change.previous})` : "";
  const rr = change.rr !== null ? ` · rr ${change.rr.toFixed(2)}` : "";
  return `Flow ${change.state}${was}${rr}`;
}

/** The event log's reason for a change: its evidence. */
export function changeReason(change: FlowStateChange): string | null {
  return change.evidence.length ? change.evidence.join("; ") : null;
}

export async function fetchFlowState(signal?: AbortSignal): Promise<FlowStateNow> {
  const response = await fetch("/api/flow-state", { signal });
  if (!response.ok) throw new Error(`GET /api/flow-state: ${response.status}`);
  return (await response.json()) as FlowStateNow;
}
