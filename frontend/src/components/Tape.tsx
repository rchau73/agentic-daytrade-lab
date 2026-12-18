import { useSyncExternalStore, type ReactNode } from "react";
import type { FlowStore } from "../lib/flow";
import {
  filterTape,
  formatBtc,
  formatPrice,
  formatSigned,
  formatTime,
  formatUsdK,
  summarize,
  summaryLine,
  TAPE_MIN_BTC,
} from "../lib/tape";

/** Rows drawn per tape: the newest; the summary line counts the whole 5 minutes. */
const ROWS = 60;

function useRevision(store: FlowStore): number {
  return useSyncExternalStore(store.subscribe, () => store.revision);
}

function Card({ title, children, testId }: { title: string; children: ReactNode; testId: string }) {
  return (
    <section
      className="flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-3"
      data-testid={testId}
      aria-label={title}
    >
      <h2 className="mb-1.5 text-[13px] font-semibold">{title}</h2>
      {children}
    </section>
  );
}

/** Aggression >= 1 BTC over the last 5 minutes: buy against sell, and the net (handoff). */
export function AggressionBar({ store }: { store: FlowStore }) {
  useRevision(store);
  const s = summarize(store.trades, TAPE_MIN_BTC, store.serverNow);
  const total = s.buy + s.sell;
  const buyPct = total > 0 ? (100 * s.buy) / total : 50;
  const label = `Aggression, last 5 min: buy ${formatBtc(s.buy)} BTC, sell ${formatBtc(s.sell)} BTC, net ${formatSigned(s.net)} BTC`;
  return (
    <Card title="Aggression ≥ 1 BTC, last 5 min" testId="aggression">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-line" role="img" aria-label={label}>
        {total > 0 && (
          <>
            <div className="bg-up" style={{ width: `${buyPct}%` }} />
            <div className="bg-down" style={{ width: `${100 - buyPct}%` }} />
          </>
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap justify-between gap-x-3 text-[12px]">
        <span className="text-up-text">▲ Buy {formatBtc(s.buy)} BTC</span>
        <span className="text-down-text">▼ Sell {formatBtc(s.sell)} BTC</span>
        <span className={s.net > 0 ? "text-up-text" : s.net < 0 ? "text-down-text" : "text-muted"}>
          Net {formatSigned(s.net)} BTC
        </span>
      </div>
      {!store.connected && <p className="mt-1 text-muted">Waiting for the flow stream…</p>}
    </Card>
  );
}

/** One Times & Trades tape: the prints of `minBtc` or more, newest on top (handoff "TapeTable"). */
export function TapeTable({ store, minBtc, title }: { store: FlowStore; minBtc: number; title: string }) {
  useRevision(store);
  const rows = filterTape(store.trades, minBtc);
  const summary = summarize(store.trades, minBtc, store.serverNow);
  const id = `tape-${minBtc}`;
  return (
    <Card title={title} testId={id}>
      <p className="mb-1 text-[12px] text-muted" data-testid={`${id}-summary`}>
        {summaryLine(summary)}
      </p>
      <div className="max-h-[320px] overflow-y-auto">
        <table className="w-full text-[12px]">
          <caption className="sr-only">{title}, newest first</caption>
          <thead className="sticky top-0 bg-surface text-muted">
            <tr>
              <th scope="col" className="py-0.5 text-left font-normal">Time UTC</th>
              <th scope="col" className="text-right font-normal">Price</th>
              <th scope="col" className="text-right font-normal">BTC</th>
              <th scope="col" className="text-right font-normal">USD</th>
              <th scope="col" className="pl-2 text-left font-normal">Side</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, ROWS).map((t) => (
              <tr
                key={t.id}
                className={`border-t border-line ${t.large ? `font-bold ${t.side === "buy" ? "bg-up/15" : "bg-down/15"}` : ""}`}
              >
                <td className="py-0.5">{formatTime(t.time)}</td>
                <td className="text-right">{formatPrice(t.price, 1)}</td>
                <td className="text-right">{formatBtc(t.amount_btc)}</td>
                <td className="text-right">{formatUsdK(t.amount)}</td>
                <td className={`pl-2 ${t.side === "buy" ? "text-up-text" : "text-down-text"}`}>
                  {t.side === "buy" ? "▲ Buy" : "▼ Sell"}
                  {t.block && <span className="ml-1 text-muted">· block</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && (
          <p className="py-2 text-muted">
            {store.connected ? `No prints of ${minBtc} BTC or more yet.` : "Waiting for the flow stream…"}
          </p>
        )}
      </div>
    </Card>
  );
}
