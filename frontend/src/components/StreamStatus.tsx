import type { StreamView } from "../lib/status";

/** The stream lost or closed (handoff "States"), over the Overview's grid (#347: the stream's state
 * and the data's age are on the status strip). */
export function StreamBanner({ view }: { view: StreamView }) {
  if (!view.banner) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="stream-banner"
      className="rounded-[var(--radius-card)] border border-warn/60 bg-warn/10 px-3 py-2 text-warn"
    >
      {view.banner}
    </div>
  );
}
