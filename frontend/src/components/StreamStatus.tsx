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

/** The top bar's first card: the instrument and the stream's state (handoff "Top bar"). */
export function InstrumentCard({ asset, view }: { asset: string; view: StreamView }) {
  return (
    <section className="min-w-0 rounded-[var(--radius-card)] border border-line bg-surface px-3 py-2" aria-label="Instrument">
      <div className="text-[11px] text-muted">Instrument</div>
      <div className="text-[14px] font-semibold">{asset}-PERPETUAL</div>
      <div className="flex items-center gap-1.5 text-muted" data-testid="stream-state">
        <span className={`inline-block size-2 shrink-0 rounded-full ${DOT[view.state]}`} aria-hidden />
        {WORD[view.state]}
      </div>
    </section>
  );
}

/** The top bar's last card: candles, walls and flow against the C10 limits, ✓ / ! / ×. */
export function FreshnessChips({ view }: { view: StreamView }) {
  return (
    <section className="min-w-0 rounded-[var(--radius-card)] border border-line bg-surface px-3 py-2" aria-label="Data age">
      <div className="mb-1 flex justify-between gap-2 text-[11px] text-muted">
        <span>Data age (C10)</span>
        {view.asOf && (
          <span data-testid="server-clock" title={`Server time ${view.asOf.utc}`}>
            {view.asOf.text}
          </span>
        )}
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
        {view.flowFeed && (
          <span
            className="rounded-full border border-line px-2 py-0.5 text-[12px] text-muted"
            data-testid="flow-feed"
            title={
              view.flowFeed === "flow: raw"
                ? "Times & Trades and the DOM: every trade and book change as it happens (raw channels)"
                : "Times & Trades and the DOM: Deribit's 100 ms channels (no mainnet read-only key for the raw ones)"
            }
          >
            {view.flowFeed}
          </span>
        )}
        {view.disk && (
          <span
            role="status"
            className={`rounded-full border px-2 py-0.5 text-[12px] ${CHIP[view.disk.state === "critical" ? "stale" : "warn"]}`}
            data-testid="disk"
            data-state={view.disk.state}
            title={view.disk.title}
          >
            {view.disk.text}
          </span>
        )}
      </div>
    </section>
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
