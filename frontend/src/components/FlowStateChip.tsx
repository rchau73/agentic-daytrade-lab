// The "Flow state" chip on the Overview (#325): the open trade's side, or both when flat, with
// the evidence on hover. Shadow only: no order, gate or exit reads it.
import { useEffect, useState, useSyncExternalStore } from "react";
import type { FlowStateNow, TradeSide } from "../schema";
import type { MarketStore } from "../lib/market";
import { chipText, evidenceTitle, fetchFlowState, POLL_MS, shownReadings, STATE_TONE } from "../lib/flowState";

/** The live reading, asked every `POLL_MS`; a failed ask keeps the last one and marks it failed. */
export function useFlowState(): { now: FlowStateNow | null; failed: boolean } {
  const [read, setRead] = useState<{ now: FlowStateNow | null; failed: boolean }>({ now: null, failed: false });
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    const go = () => {
      fetchFlowState(abort.signal)
        .then((now) => setRead({ now, failed: false }))
        .catch((error: unknown) => {
          if (abort.signal.aborted) return;
          console.warn(error);
          setRead((current) => ({ ...current, failed: true }));
        })
        .finally(() => {
          if (!abort.signal.aborted) timer = window.setTimeout(go, POLL_MS);
        });
    };
    go();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, []);
  return read;
}

/** The chip, fed from the page's stores. */
export function FlowStateChip({ store }: { store: MarketStore }) {
  const side = useSyncExternalStore(store.subscribe, () => store.trades.open?.side ?? null);
  const { now, failed } = useFlowState();
  return <FlowStateView now={now} openSide={side} failed={failed} />;
}

/** The chip as drawn (pure: rendered in the tests). */
export function FlowStateView({ now, openSide, failed }: { now: FlowStateNow | null; openSide: TradeSide | null; failed: boolean }) {
  const stale = now === null || now.stale;
  const readings = shownReadings(now, openSide);
  return (
    <section
      className={`flex flex-wrap items-center gap-1.5 rounded-[var(--radius-card)] border border-line bg-surface px-3 py-1.5 text-[12px] ${stale ? "opacity-60" : ""}`}
      aria-label="Flow state (shadow)"
      data-testid="flow-state"
    >
      <span className="font-semibold">Flow state</span>
      <span className="text-muted">{openSide ? "open trade" : "flat: both sides"}</span>
      {readings.map(({ side, reading }) => (
        <span
          key={side}
          tabIndex={0}
          title={evidenceTitle(side, reading, stale)}
          aria-label={evidenceTitle(side, reading, stale)}
          className={`rounded-full border px-2 py-0.5 ${reading ? STATE_TONE[reading.state] : "border-line text-muted"}`}
          data-testid={`flow-state-${side}`}
        >
          {chipText(side, reading)}
        </span>
      ))}
      {(stale || failed) && (
        <span className="text-warn" data-testid="flow-state-stale">
          {failed ? "not refreshed" : now === null ? "waiting" : "stale"}
        </span>
      )}
      <span className="text-muted">shadow</span>
    </section>
  );
}
