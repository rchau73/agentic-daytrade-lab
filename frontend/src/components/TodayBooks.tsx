// Today's books on the Performance page (#347): what the Overview's header cards showed and its
// status strip does not. The day P&L's realized and open parts, how far the target and the
// drawdowns are in BTC, the BTC balance and how B was sized, when the books reset, and the
// manual position with its open orders.
import { useSyncExternalStore, type ReactNode } from "react";
import { balanceView, dayMeter, pnlSplit, weekMeter, type AccountStore } from "../lib/account";
import { BOOKS_RESET } from "../lib/time";

const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";

export function TodayBooks({ account, manual }: { account: AccountStore; manual: ReactNode }) {
  useSyncExternalStore(account.subscribe, () => account.revision);
  const split = pnlSplit(account.account);
  const day = dayMeter(account.account);
  const week = weekMeter(account.account);
  const balance = balanceView(account.account);
  return (
    <section className="grid min-w-0 gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" aria-label="Today's books" data-testid="today-books">
      <div className={`${CARD} flex flex-col gap-1 p-3 text-[12px] tabular-nums`}>
        <h2 className="text-[13px] font-semibold">Today · counted only</h2>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
          <dt className="text-muted">Day P&amp;L</dt>
          <dd data-testid="today-day">
            {day.btc ?? "–"} {day.pct && <span className="text-muted">· {day.pct}</span>}
          </dd>
          <dt className="text-muted">Split</dt>
          <dd data-testid="day-pnl-split" title={split?.note} aria-label={split?.note}>
            {split ? split.text : "–"}
          </dd>
          <dt className="text-muted">Day</dt>
          <dd data-testid="day-pnl-distance">{day.distance ?? "–"}</dd>
          <dt className="text-muted">Week</dt>
          <dd data-testid="week-pnl-distance">{week.distance ?? "–"}</dd>
          <dt className="text-muted">Balance</dt>
          <dd data-testid="today-balance-coin">{balance.coin ?? balance.balance}</dd>
          <dt className="text-muted">B</dt>
          <dd data-testid="today-b">
            {balance.b} · {balance.band}
            {balance.bNote && (
              <span className="block text-muted" data-testid="today-b-note">
                {balance.bNote}
              </span>
            )}
          </dd>
        </dl>
        <p className="text-[11px] text-muted" data-testid="books-reset">
          Books reset {BOOKS_RESET}
        </p>
      </div>
      {manual}
    </section>
  );
}
