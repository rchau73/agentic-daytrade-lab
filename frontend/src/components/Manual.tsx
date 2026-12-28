// Manual trading from the monitor (#270): the toolbar over the charts, the Position and Open
// orders panels, the toasts, and the top bar's Auto switch. The bot executes every order (#269);
// these read the desk's state (`store.manual`) and the page's desk (`lib/manualDesk`).
import { useEffect, useSyncExternalStore, type ReactNode } from "react";
import type { MarketStore } from "../lib/market";
import type { ManualDesk, Toast } from "../lib/manualDesk";
import {
  autoView,
  bookView,
  goalText,
  bracketText,
  controls,
  entryType,
  flattenSummary,
  positionView,
  priceText,
  targetLevel,
} from "../lib/manual";
import type { ManualOrderData } from "../schema";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";

const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";
const BUTTON =
  "min-h-[28px] rounded-full border px-3 text-[12px] disabled:cursor-not-allowed disabled:opacity-40";

function useDesk(desk: ManualDesk) {
  return useSyncExternalStore(desk.subscribe, desk.snapshot);
}

function useManual(store: MarketStore) {
  return useSyncExternalStore(store.subscribe, () => store.manual);
}

/** Buy, Sell (they arm the next click on the 5 min or 30 s chart; Esc disarms), Buy mkt, Sell
 * mkt and Flatten, which asks no confirmation but says what it will do. When the controls are
 * disabled, the reason sits here. */
export function ManualToolbar({ desk, store, streamLive }: { desk: ManualDesk; store: MarketStore; streamLive: boolean }) {
  const snap = useDesk(desk);
  const state = useManual(store);
  const allowed = controls(state, streamLive);
  const flatten = flattenSummary(state);
  const busy = snap.busy.has("order");
  const armed = snap.armed;
  // a disabled toolbar cannot stay armed
  useEffect(() => {
    if (allowed.orders !== null && armed) desk.arm(null);
  }, [allowed.orders, armed, desk]);
  useEffect(() => {
    if (!armed) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") desk.arm(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [armed, desk]);
  const noOrders = allowed.orders !== null || busy;
  const tradeOpen = !!state?.trade;
  return (
    <div
      role="toolbar"
      aria-label="Manual trading"
      className={`${CARD} flex flex-wrap items-center gap-1.5 px-2 py-1.5 text-[12px]`}
      data-testid="manual-toolbar"
      data-disabled={allowed.orders !== null}
    >
      <span className="mr-1 flex items-center gap-1 font-semibold text-text">
        Manual
        <HelpLink to={helpLink("manual#place")} name="Manual orders" />
      </span>
      {tradeOpen && state?.taken_over && (
        <strong
          className="rounded-sm bg-warn px-1.5 text-[11px] tracking-wide text-bg"
          data-testid="manual-taken-over-badge"
          title="You took the bot's trade over: drag its stop and targets, cancel a target, or Flatten. It stays in the bot's book."
        >
          TAKEN OVER #{state.taken_over.trade_id}
        </strong>
      )}
      {tradeOpen && !state?.taken_over && (
        <strong
          className="rounded-sm bg-entry px-1.5 text-[11px] tracking-wide text-bg"
          data-testid="manual-badge"
          title="A manual trade is open: the bot takes no new entry until it ends."
        >
          MANUAL
        </strong>
      )}
      <button
        type="button"
        aria-pressed={armed === "buy"}
        disabled={noOrders}
        onClick={() => desk.arm(armed === "buy" ? null : "buy")}
        className={`${BUTTON} ${armed === "buy" ? "border-up bg-up/20 text-text" : "border-up/60 text-up-text"}`}
        title="Arms the next click on the 5 min or 30 s chart: a long of one slice at the clicked price (as Shift + click). Esc disarms."
        data-testid="manual-buy"
      >
        Buy
      </button>
      <button
        type="button"
        aria-pressed={armed === "sell"}
        disabled={noOrders}
        onClick={() => desk.arm(armed === "sell" ? null : "sell")}
        className={`${BUTTON} ${armed === "sell" ? "border-down bg-down/20 text-text" : "border-down/60 text-down-text"}`}
        title="Arms the next click on the 5 min or 30 s chart: a short of one slice at the clicked price (as Alt + click). Esc disarms."
        data-testid="manual-sell"
      >
        Sell
      </button>
      <button
        type="button"
        disabled={noOrders}
        onClick={() => void desk.order("buy", null, true)}
        className={`${BUTTON} border-up/60 text-up-text`}
        title="One slice at market, with its stop 50 points under it and its target by the bot's rules."
        data-testid="manual-buy-market"
      >
        Buy mkt
      </button>
      <button
        type="button"
        disabled={noOrders}
        onClick={() => void desk.order("sell", null, true)}
        className={`${BUTTON} border-down/60 text-down-text`}
        title="One slice at market, with its stop 50 points over it and its target by the bot's rules."
        data-testid="manual-sell-market"
      >
        Sell mkt
      </button>
      <button
        type="button"
        disabled={!flatten || allowed.manage !== null || snap.busy.has("flatten")}
        onClick={() => void desk.flatten()}
        className={`${BUTTON} border-warn/70 text-text`}
        title={flatten ? `${flatten}. No confirmation.` : "Nothing manual is open."}
        data-testid="manual-flatten"
      >
        Flatten
      </button>
      <span className="text-muted" data-testid="manual-flatten-summary">
        {flatten ?? "Flatten: nothing open"}
      </span>
      {armed && (
        <span className="text-info" data-testid="manual-armed">
          {armed === "buy" ? "Buy" : "Sell"} armed: click a price on the 5 min or 30 s chart · Esc disarms
        </span>
      )}
      <span className="ml-auto text-muted">
        <kbd>Shift</kbd> + click buys · <kbd>Alt</kbd> + click sells · drag a line to move it
      </span>
      {allowed.orders !== null && (
        <span role="status" className="w-full text-warn" data-testid="manual-reason">
          Manual orders disabled: {allowed.orders}
        </span>
      )}
    </div>
  );
}

function Row({ label, children, testId, className = "" }: { label: string; children: ReactNode; testId?: string; className?: string }) {
  return (
    <>
      <dt className="text-muted">{label}</dt>
      <dd className={className} data-testid={testId}>
        {children}
      </dd>
    </>
  );
}

function OrderRow({ order, orders, desk, canManage }: { order: ManualOrderData; orders: readonly ManualOrderData[]; desk: ManualDesk; canManage: boolean }) {
  const type =
    order.role === "entry" ? entryType(order) : order.role === "stop" ? "stop" : `target ${targetLevel(order)}`;
  return (
    <tr className="border-t border-line" data-testid="manual-order">
      <td className="py-0.5 pr-2">
        <span
          className={order.role === "stop" ? "text-stop" : order.role === "target" ? "text-up-text" : "text-entry"}
          title={order.reason ?? undefined}
        >
          {type}
        </span>
        {order.status !== "resting" && <span className="text-muted"> · {order.status}</span>}
      </td>
      <td className={`pr-2 ${order.side === "buy" ? "text-up-text" : "text-down-text"}`}>{order.side}</td>
      <td className="pr-2 text-right tabular-nums">{priceText(order.price)}</td>
      <td className="pr-2 text-muted">{bracketText(order, orders)}</td>
      <td className="text-right">
        {order.role === "entry" && (
          <button
            type="button"
            disabled={!canManage}
            onClick={() => void desk.cancel(order.label)}
            className="rounded-full border border-line px-2 text-[11px] text-muted hover:text-text disabled:opacity-40"
            aria-label={`Cancel entry ${order.slice} at ${priceText(order.price)} with its stop and target`}
            data-testid="manual-order-cancel"
          >
            ✕ Cancel
          </button>
        )}
      </td>
    </tr>
  );
}

/** The Position and Open orders panels (#270 §3): beside the charts on a desktop (a panel of the
 * grid), under them on a phone. */
export function ManualPanels({ desk, store, streamLive, grip }: { desk: ManualDesk; store: MarketStore; streamLive: boolean; grip?: ReactNode }) {
  useDesk(desk);
  const state = useManual(store);
  const position = positionView(state);
  const book = state ? bookView(state) : null;
  const goal = state ? goalText(state.book) : null;
  const allowed = controls(state, streamLive);
  const orders = state?.orders ?? [];
  return (
    <section className={`${CARD} flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-3`} aria-label="Manual trading" data-testid="manual-panels">
      <header className="flex items-center gap-2">
        <h2 className="text-[13px] font-semibold">Manual position</h2>
        <HelpLink to={helpLink("manual#limits")} name="Manual position" />
        {state && (
          <span className="text-[11px] text-muted">
            1 slice = {state.slice_usd === null ? "–" : `${state.slice_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD`} · up to{" "}
            {state.max_slices}
          </span>
        )}
        {grip && <span className="ml-auto">{grip}</span>}
      </header>
      {!state && <p className="text-muted">Waiting for the bot&apos;s manual desk…</p>}
      {state && !position && (
        <p className="font-semibold" data-testid="manual-position-none">
          No manual trade
        </p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[12px] tabular-nums" data-testid="manual-position">
        {position && (
          <>
            <Row label="Side" testId="manual-position-side" className={position.long ? "text-up-text" : "text-down-text"}>
              {position.side}
            </Row>
            <Row label="Slices" testId="manual-position-slices">
              {position.slices}
            </Row>
            <Row label="Size" testId="manual-position-usd">
              {position.usd}
            </Row>
            <Row label="Average entry" testId="manual-position-entry">
              {position.entry}
            </Row>
            <Row label="Unrealised" testId="manual-position-pnl">
              {position.pnlUsd} · {position.pnlBp}
            </Row>
          </>
        )}
        {book && (
          <>
            <Row label="Manual day" testId="manual-book-day">
              {book.day}
            </Row>
            <Row label="Manual week" testId="manual-book-week">
              {book.week}
            </Row>
          </>
        )}
      </dl>
      {goal && (
        <p className="text-[12px] tabular-nums text-muted" data-testid="manual-book-goal">
          {goal}
        </p>
      )}
      {state?.book.blocked && (
        <p className="text-[12px] text-down-text" role="status">
          {state.book.reason}
        </p>
      )}
      <h2 className="text-[13px] font-semibold">Open orders</h2>
      {orders.length === 0 ? (
        <p className="text-[12px] text-muted" data-testid="manual-orders-none">
          No open manual order
        </p>
      ) : (
        <table className="w-full text-[12px]" data-testid="manual-orders">
          <thead className="text-left text-[11px] text-muted">
            <tr>
              <th className="pr-2 font-normal">Type</th>
              <th className="pr-2 font-normal">Side</th>
              <th className="pr-2 text-right font-normal">Price</th>
              <th className="pr-2 font-normal">Bracket</th>
              <th className="font-normal">
                <span className="sr-only">Cancel</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {orders.map((order) => (
              <OrderRow key={order.label} order={order} orders={orders} desk={desk} canManage={allowed.manage === null} />
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

const TOAST_TONE: Record<Toast["tone"], string> = {
  ok: "border-up/70",
  info: "border-info/70",
  warn: "border-warn/70",
  error: "border-down/80",
};

/** Every order, fill and refusal, with its price (#270 §5), bottom right, read out politely. */
export function ManualToasts({ desk }: { desk: ManualDesk }) {
  const snap = useDesk(desk);
  return (
    <div
      className="pointer-events-none fixed right-3 bottom-3 z-50 flex w-[min(380px,calc(100vw-24px))] flex-col gap-1.5"
      aria-live="polite"
      data-testid="manual-toasts"
    >
      {snap.toasts.map((toast) => (
        <div
          key={toast.id}
          role={toast.tone === "warn" || toast.tone === "error" ? "alert" : "status"}
          className={`pointer-events-auto flex items-start gap-2 rounded-[var(--radius-card)] border bg-surface px-3 py-2 text-[12px] shadow-lg ${TOAST_TONE[toast.tone]}`}
          data-testid="manual-toast"
          data-tone={toast.tone}
        >
          <span className="flex-1">{toast.text}</span>
          <button type="button" className="text-muted hover:text-text" aria-label="Dismiss" onClick={() => desk.dismiss(toast.id)}>
            ×
          </button>
        </div>
      ))}
    </div>
  );
}

const AUTO_TONE = {
  on: "border-line",
  paused: "border-warn/70",
  kill: "border-down-text/70",
  unknown: "border-line",
} as const;

/** The top bar's Auto trading switch (#270, the owner's scope addition): the state, and a toggle
 * that calls `POST /api/bot/auto` at once; its tooltip says what happens. */
export function AutoSwitch({ desk, store }: { desk: ManualDesk; store: MarketStore }) {
  const snap = useDesk(desk);
  const state = useManual(store);
  const botTrade = useSyncExternalStore(store.subscribe, () => store.trades.open);
  const view = autoView(
    state?.auto,
    state?.bot_trade_open ?? false,
    botTrade?.trade_id ?? null,
    state?.stale ?? false,
    !!state?.taken_over,
  );
  const busy = snap.busy.has("auto");
  return (
    <section
      className={`min-w-0 rounded-[var(--radius-card)] border bg-surface px-3 py-2 ${AUTO_TONE[view.tone]}`}
      aria-label="Auto trading"
      data-testid="auto-switch"
      data-tone={view.tone}
    >
      <div className="text-[11px] text-muted">Auto trading</div>
      <div
        className={`text-[16px] font-semibold ${view.tone === "on" ? "text-text" : view.tone === "unknown" ? "text-muted" : "text-warn"}`}
        data-testid="auto-label"
      >
        {view.label}
      </div>
      {view.by && <div className="text-[11px] text-muted">{view.by}</div>}
      {view.action && (
        <button
          type="button"
          role="switch"
          aria-checked={state?.auto.on ?? false}
          disabled={view.disabled !== null || busy}
          onClick={() => void desk.setAuto(view.next)}
          title={view.disabled ?? view.note}
          className="mt-1 min-h-[28px] rounded-full border border-line px-3 text-[12px] text-muted hover:text-text disabled:opacity-40"
          data-testid="auto-toggle"
        >
          {busy ? "Sending…" : view.action}
        </button>
      )}
      <div className="text-[11px] text-muted" data-testid="auto-note">
        {view.disabled ?? view.note}
      </div>
    </section>
  );
}
