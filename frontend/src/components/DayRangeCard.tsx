import { useSyncExternalStore } from "react";
import { formatPrice } from "../chart/chartData";
import { dayRange, formatSigma, lateIv, lateNote, NO_SIGMA } from "../lib/dayRange";
import type { MarketStore } from "../lib/market";

const usd = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 0 });

/** The day's range from the implied σ (#28), in one line of the Flow card (#347): 1σ, the 68 %
 * and 95 % ranges and where the price is now, in σ from the open. */
export function DayRangeLine({ store }: { store: MarketStore }) {
  const sigma = useSyncExternalStore(store.subscribe, () => store.levels.sigma);
  const price = useSyncExternalStore(store.subscribe, () => store.get("30s").bars.at(-1)?.candle?.close ?? null);
  const range = sigma ? dayRange(sigma, price) : null;
  return (
    <p className="flex flex-wrap gap-x-2 text-[12px] tabular-nums" data-testid="day-range" aria-label="The day's range from the implied σ">
      <span className="font-semibold">Day range</span>
      {sigma === undefined && <span className="text-muted">Loading the day's σ…</span>}
      {sigma === null && <span className="text-muted">{NO_SIGMA}</span>}
      {range && (
        <>
          <span>
            <span className="text-muted">1σ </span>
            {usd(range.sd)} USD <span className="text-muted">(IV {(range.iv * 100).toFixed(1)} %)</span>
            {sigma && lateIv(sigma) && (
              <span className="text-sigma" data-testid="day-range-late" title={lateNote(sigma) ?? undefined}>
                {" "}
                · {lateIv(sigma)}
              </span>
            )}
          </span>
          <span>
            <span className="text-muted">68 % </span>
            {formatPrice(range.r68[0])} – {formatPrice(range.r68[1])}
          </span>
          <span>
            <span className="text-muted">95 % </span>
            {formatPrice(range.r95[0])} – {formatPrice(range.r95[1])}
          </span>
          <span className="text-sigma">{range.now === null ? "now –" : `now ${formatSigma(range.now)} from the open`}</span>
        </>
      )}
    </p>
  );
}
