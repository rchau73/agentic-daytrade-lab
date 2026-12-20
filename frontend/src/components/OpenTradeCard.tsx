import { useSyncExternalStore } from "react";
import { formatPrice } from "../chart/chartData";
import type { MarketStore } from "../lib/market";
import { builtLabel, builtLine, exitParts, openLine, stopParts } from "../lib/openTrade";
import { dayTime, utcExact } from "../lib/time";

const STATUS = { watching: "watching", building: "building", open: "exits" } as const;

/** The open trade, under the day's range (handoff "Flow column"), from the bot's journal (#109:
 * `open_trade` on /ws/market). What is open now comes first, apart from what was built (#191):
 * exits are a % of the trade, not whole slices. */
export function OpenTradeCard({ store }: { store: MarketStore }) {
  const trade = useSyncExternalStore(store.subscribe, () => store.trades.open);
  const exits = trade ? exitParts(trade) : [];
  const stops = trade ? stopParts(trade) : [];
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
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 tabular-nums">
          <dt className="text-[14px] font-semibold">Open</dt>
          <dd data-testid="open-trade-open" className="text-[14px] font-semibold">
            {openLine(trade)}
          </dd>
          <dt className="text-muted">{builtLabel(trade)}</dt>
          <dd data-testid="open-trade-built">{builtLine(trade)}</dd>
          <dt className="text-muted">Exits</dt>
          <dd data-testid="open-trade-exits">
            {exits.length === 0
              ? "none yet"
              : exits.map((e) => (
                  <span key={e} className="block">
                    {e}
                  </span>
                ))}
          </dd>
          <dt className="text-muted">Stop</dt>
          <dd data-testid="open-trade-stops">
            {stops.length === 0
              ? "–"
              : stops.map((s) => (
                  <span key={s} className="block">
                    {s}
                  </span>
                ))}
          </dd>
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
        </dl>
      )}
    </section>
  );
}
