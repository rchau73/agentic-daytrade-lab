import { useSyncExternalStore } from "react";
import { formatPrice } from "../chart/chartData";
import type { MarketStore } from "../lib/market";
import { dayTime, utcExact } from "../lib/time";

const usd = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 0 });
const STATUS = { watching: "watching", building: "building", open: "exits" } as const;

/** The open trade, under the day's range (handoff "Flow column": side, average entry, slices,
 * stop, exits taken), from the bot's journal (#109: `open_trade` on /ws/market). */
export function OpenTradeCard({ store }: { store: MarketStore }) {
  const trade = useSyncExternalStore(store.subscribe, () => store.trades.open);
  return (
    <section
      className="rounded-[var(--radius-card)] border border-line bg-surface p-3"
      aria-label="Open trade"
      data-testid="open-trade"
    >
      <h2 className="mb-1 text-[13px] font-semibold">
        Open trade
        {trade && (
          <span className="font-normal text-muted" data-testid="open-trade-status">
            {" "}
            · {STATUS[trade.status]}
          </span>
        )}
      </h2>
      {trade === undefined && <p className="text-muted">Waiting for the bot&apos;s journal…</p>}
      {trade === null && <p className="font-semibold">No open trade</p>}
      {trade && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
          <dt className="text-muted">Side</dt>
          <dd data-testid="open-trade-side" className={trade.side === "buy" ? "text-up-text" : "text-down-text"}>
            {trade.side === "buy" ? "Long" : "Short"}{" "}
            <span className="text-muted" title={utcExact(trade.decided_at)}>
              since {dayTime(trade.decided_at)}
            </span>
          </dd>
          <dt className="text-muted">Range</dt>
          <dd>
            {formatPrice(trade.range_low)}–{formatPrice(trade.range_high)}
          </dd>
          <dt className="text-muted">Average entry</dt>
          <dd data-testid="open-trade-entry">
            {trade.average_entry === null ? "–" : formatPrice(trade.average_entry)}
          </dd>
          <dt className="text-muted">Slices</dt>
          <dd data-testid="open-trade-slices">
            {trade.slices} of {trade.max_slices} · {usd(trade.filled)} USD filled, {usd(trade.open)} USD open
          </dd>
          <dt className="text-muted">Stop</dt>
          <dd data-testid="open-trade-stops">
            {trade.stops.length === 0
              ? "–"
              : trade.stops.map((s) => `${formatPrice(s.price)} (${usd(s.amount)} USD)`).join(" · ")}
          </dd>
          <dt className="text-muted">Exits</dt>
          <dd data-testid="open-trade-exits">
            {trade.exits.length === 0 ? "none yet" : trade.exits.map((n) => `X${n}`).join(", ")}
          </dd>
        </dl>
      )}
    </section>
  );
}
