import { useSyncExternalStore } from "react";
import { formatPrice } from "../chart/chartData";
import { manualOpenView, type ManualOpenView } from "../lib/manual";
import { botOrdersView, type BotOrdersView } from "../lib/botOrders";
import type { MarketStore } from "../lib/market";
import type { BotOrdersData, OpenTradeData } from "../schema";
import { builtLabel, builtLine, exitParts, openLine, stopParts } from "../lib/openTrade";
import { dayTime, utcExact } from "../lib/time";
import type { ManualDesk } from "../lib/manualDesk";
import { TakeOver } from "./TakeOver";

const STATUS = { watching: "watching", building: "building", open: "exits" } as const;

/** The open trade, under the day's range (handoff "Flow column"), from the bot's journal (#109:
 * `open_trade` on /ws/market). What is open now comes first, apart from what was built (#191):
 * exits are a % of the trade, not whole slices. */
export function OpenTradeCard({ store, desk }: { store: MarketStore; desk?: ManualDesk }) {
  const trade = useSyncExternalStore(store.subscribe, () => store.trades.open);
  const manualState = useSyncExternalStore(store.subscribe, () => store.manual);
  // the manual trade's P&L at the last trade price (the 30 s chart's last close)
  const last = useSyncExternalStore(store.subscribe, () => store.get("30s").bars.at(-1)?.candle?.close ?? null);
  // a taken-over bot trade (PRD E9) is the bot's trade: shown once, with its badge
  const manual = manualState?.taken_over ? null : manualOpenView(manualState, last ?? manualState?.last_price);
  const botOrders = useSyncExternalStore(store.subscribe, () => store.botOrders);
  const orders = trade && botOrders?.trade_id === trade.trade_id ? botOrdersView(botOrders, trade.slices) : null;
  return (
    <>
      <OpenTradeView trade={trade} manual={manual} orders={orders} botOrders={botOrders} />
      {desk && trade && <TakeOver desk={desk} store={store} />}
    </>
  );
}

/** The box as drawn: the bot's trade (undefined while its journal loads), and the manual trade
 * (#270) with a MANUAL badge, both when both are open. `orders`: the bot trade's resting orders
 * (its stops with their reasons, its targets with their levels, its resting entries), as the
 * manual block lists its own; without them the stops come from the journal's card. */
export function OpenTradeView({
  trade,
  manual,
  orders = null,
  botOrders = null,
}: {
  trade: OpenTradeData | null | undefined;
  manual: ManualOpenView | null;
  orders?: BotOrdersView | null;
  /** The bot's resting orders as sent: the level each exit rests at (#347). */
  botOrders?: BotOrdersData | null;
}) {
  const exits = trade ? exitParts(trade, botOrders) : [];
  const stops = orders ? orders.stops : trade ? stopParts(trade) : [];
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
      {trade === undefined && !manual && <p className="text-muted">Waiting for the bot&apos;s journal…</p>}
      {trade === null && !manual && <p className="font-semibold">No open trade</p>}
      {manual && <ManualOpen view={manual} />}
      {trade && manual && <div className="my-2 border-t border-line" />}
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
          {orders && (
            <>
              <dt className="text-muted">Targets</dt>
              <dd data-testid="open-trade-targets">
                {orders.targets.length === 0
                  ? "–"
                  : orders.targets.map((t) => (
                      <span key={t} className="block">
                        {t}
                      </span>
                    ))}
              </dd>
              <dt className="text-muted">Entries</dt>
              <dd data-testid="open-trade-entries">
                {orders.entries.length === 0
                  ? "none resting"
                  : orders.entries.map((e) => (
                      <span key={e} className="block">
                        {e}
                      </span>
                    ))}
              </dd>
            </>
          )}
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

function ManualOpen({ view }: { view: ManualOpenView }) {
  return (
    <div data-testid="open-trade-manual">
      <span
        className="mb-1 inline-block rounded border border-info px-1 text-[10px] font-semibold tracking-wide text-info"
        data-testid="open-trade-manual-badge"
      >
        MANUAL
      </span>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 tabular-nums">
        <dt className="text-[14px] font-semibold">Open</dt>
        <dd data-testid="open-trade-manual-open" className="text-[14px] font-semibold">
          <span className={view.long ? "text-up-text" : "text-down-text"}>{view.side}</span> {view.slices} · {view.usd} @{" "}
          {view.entry}
        </dd>
        <dt className="text-muted">P&amp;L</dt>
        <dd data-testid="open-trade-manual-pnl">
          {view.pnlUsd} · {view.pnlBp}
        </dd>
        <dt className="text-muted">Stop</dt>
        <dd data-testid="open-trade-manual-stop">{view.stops}</dd>
        <dt className="text-muted">Target</dt>
        <dd data-testid="open-trade-manual-target">{view.targets}</dd>
      </dl>
    </div>
  );
}
