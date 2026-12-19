import { useSyncExternalStore, type ReactNode } from "react";
import { formatPrice } from "../chart/chartData";
import { dayRange, formatSigma, lateIv, lateNote, NO_SIGMA } from "../lib/dayRange";
import type { MarketStore } from "../lib/market";

const usd = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 0 });

/** The day's range from the implied σ (#28); the open trade beside it comes with #30. */
export function DayRangeCard({ store, grip }: { store: MarketStore; grip?: ReactNode }) {
  const sigma = useSyncExternalStore(store.subscribe, () => store.levels.sigma);
  const price = useSyncExternalStore(store.subscribe, () => store.get("30s").bars.at(-1)?.candle?.close ?? null);
  const range = sigma ? dayRange(sigma, price) : null;
  return (
    <section
      className="rounded-[var(--radius-card)] border border-line bg-surface p-3"
      data-testid="day-range"
      aria-label="The day's range from the implied σ"
    >
      <div className="mb-1 flex items-start justify-between gap-2">
        <h2 className="text-[13px] font-semibold">
          Day's range <span className="font-normal text-muted">· implied σ, today</span>
        </h2>
        {grip}
      </div>
      {sigma === undefined && <p className="text-muted">Loading the day's σ…</p>}
      {sigma === null && <p className="text-muted">{NO_SIGMA}</p>}
      {range && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
          <dt className="text-muted">1σ</dt>
          <dd>
            {usd(range.sd)} USD <span className="text-muted">(IV {(range.iv * 100).toFixed(1)} %)</span>
            {sigma && lateIv(sigma) && (
              <span className="text-sigma" data-testid="day-range-late" title={lateNote(sigma) ?? undefined}>
                {" "}
                · {lateIv(sigma)}
              </span>
            )}
          </dd>
          <dt className="text-muted">68 %</dt>
          <dd>
            {formatPrice(range.r68[0])} – {formatPrice(range.r68[1])}
          </dd>
          <dt className="text-muted">95 %</dt>
          <dd>
            {formatPrice(range.r95[0])} – {formatPrice(range.r95[1])}
          </dd>
          <dt className="text-muted">Now</dt>
          <dd className="text-sigma">{range.now === null ? "–" : `${formatSigma(range.now)} from the open`}</dd>
        </dl>
      )}
    </section>
  );
}
