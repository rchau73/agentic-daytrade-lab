import type { StreamView } from "../lib/status";
import { formatAge } from "../lib/status";

const DOT: Record<StreamView["state"], string> = {
  live: "bg-up-text live-dot",
  connecting: "bg-muted",
  lost: "bg-warn",
  closed: "bg-down-text",
};
const WORD: Record<StreamView["state"], string> = {
  live: "Live · Deribit stream via our server",
  connecting: "Connecting…",
  lost: "Stream lost",
  closed: "Closed",
};
const CHIP: Record<string, string> = {
  ok: "border-line text-up-text",
  warn: "border-warn/60 text-warn",
  stale: "border-down-text/60 text-down-text",
};

/** The instrument and stream state, and the data-age chips (the top bar's first and last
 * cards; #30 builds the rest of the top bar around them). */
export function InstrumentBar({ asset, view }: { asset: string; view: StreamView }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-[var(--radius-card)] border border-line bg-surface px-3 py-2">
      <div>
        <div className="text-[14px] font-semibold">{asset}-PERPETUAL</div>
        <div className="flex items-center gap-1.5 text-muted" data-testid="stream-state">
          <span className={`inline-block size-2 rounded-full ${DOT[view.state]}`} aria-hidden />
          {WORD[view.state]}
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5" aria-label="Data age against the C10 limits">
        {view.chips.map((c) => (
          <span
            key={c.feed}
            className={`rounded-full border px-2 py-0.5 text-[12px] ${CHIP[c.state]}`}
            data-testid={`age-${c.feed}`}
          >
            {c.symbol} {c.label} {formatAge(c.age)}
          </span>
        ))}
      </div>
      <div className="ml-auto text-[12px] text-muted">
        Balance, gamma regime and P&amp;L: top bar, #30
      </div>
    </div>
  );
}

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
