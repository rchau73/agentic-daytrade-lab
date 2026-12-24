import { useSyncExternalStore, type ReactNode } from "react";
import {
  balanceView,
  dayMeter,
  pnlSplit,
  regimeView,
  weekMeter,
  type AccountStore,
  type MeterState,
  type MeterView,
  type PnlSplitView,
  type RegimeTone,
} from "../lib/account";
import type { StreamView } from "../lib/status";
import { BOOKS_RESET } from "../lib/time";
import type { TradingModeState } from "../lib/useTradingMode";
import { FreshnessChips, InstrumentCard } from "./StreamStatus";
import { TradingModeSwitch } from "./TestMode";

const CARD = "min-w-0 rounded-[var(--radius-card)] border bg-surface px-3 py-2";

/** Losses are as visible as gains (PRD §10): the same size and weight, only the colour and the
 * text state differ. */
const FIGURE: Record<MeterState, string> = {
  unavailable: "text-muted",
  gain: "text-up-text",
  target: "text-up-text",
  loss: "text-down-text",
  warn: "text-warn",
  limit: "text-down-text",
};
const FILL: Record<MeterState, string> = {
  unavailable: "bg-muted",
  gain: "bg-up",
  target: "bg-up",
  loss: "bg-down",
  warn: "bg-warn",
  limit: "bg-down",
};

/** "−0.00610 BTC" → the figure large and its unit small, on one line. */
function Figure({ text, size, testId }: { text: string; size: string; testId?: string }) {
  const cut = text.lastIndexOf(" ");
  const [value, unit] = cut < 0 ? [text, ""] : [text.slice(0, cut), text.slice(cut)];
  return (
    <span className="whitespace-nowrap font-semibold" data-testid={testId}>
      <span className={size}>{value}</span>
      <span className="text-[12px]">{unit}</span>
    </span>
  );
}

function Balance({ store }: { store: AccountStore }) {
  const view = balanceView(store.account);
  const missing = store.account?.missing ?? [];
  const flags = store.account?.flags ?? [];
  return (
    <section className={`${CARD} border-line`} aria-label="Margin balance" data-testid="balance-card">
      <div className="text-[11px] text-muted">
        Margin balance{store.account?.environment ? ` · ${store.account.environment}` : ""}
      </div>
      {view.connected ? (
        <div>
          <Figure text={view.balance} size="text-[20px]" testId="balance" />
        </div>
      ) : (
        <div className="text-[14px] font-semibold text-warn" data-testid="balance">
          {view.balance}
        </div>
      )}
      {view.coin && <div className="text-[12px] text-muted">{view.coin}</div>}
      <div className="text-[12px]" data-testid="budget" title={view.bNote ?? undefined}>
        {view.b} <span className="text-muted">· {view.band}</span>
        {view.size && (
          <span className="text-warn" data-testid="budget-size" title={view.size.note}>
            {" "}
            · {view.size.text}
          </span>
        )}
      </div>
      {view.late && (
        <div className="text-[11px] text-warn" data-testid="book-late" title={view.late.note}>
          {view.late.text}
        </div>
      )}
      <div className="text-[11px] text-muted" data-testid="books-reset">
        Books reset {BOOKS_RESET}
      </div>
      {view.status && view.connected && <div className="text-[11px] text-warn">{view.status}</div>}
      {!view.connected && view.status && view.status !== view.balance && (
        <div className="text-[11px] text-muted">{view.status.replace(/^account not connected: /, "")}</div>
      )}
      {store.link.state === "lost" && (
        <div className="text-[11px] text-warn">Account stream lost: reconnecting…</div>
      )}
      {flags.map((f) => (
        <div key={f} className="text-[11px] text-warn" data-testid="account-flag">
          ⚠ {f}
        </div>
      ))}
      {missing.length > 0 && (
        <details className="text-[11px] text-muted">
          <summary className="cursor-pointer">Why some figures are unavailable</summary>
          <ul className="mt-1 list-disc pl-4">
            {missing.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

const TONE: Record<RegimeTone, { border: string; text: string }> = {
  positive: { border: "border-line", text: "text-flip" },
  negative: { border: "border-warn", text: "text-warn" },
  neutral: { border: "border-line", text: "text-muted" },
  unknown: { border: "border-line", text: "text-muted" },
};

function GammaRegime({ store }: { store: AccountStore }) {
  const view = regimeView(store.regime);
  const tone = TONE[view.tone];
  return (
    <section
      className={`${CARD} ${tone.border} col-span-2 md:col-span-1`}
      aria-label="Gamma regime, 0DTE"
      data-testid="regime-card"
      data-tone={view.tone}
    >
      <div className="text-[11px] text-muted">Gamma regime · 0DTE</div>
      <div className={`text-[20px] font-semibold ${tone.text}`} data-testid="regime">
        {view.label}
      </div>
      {view.flip && (
        <div className="text-[12px]" data-testid="regime-flip">
          {view.flip}
        </div>
      )}
      {view.spot && (
        <div className="text-[12px]" data-testid="regime-spot">
          {view.spot}
        </div>
      )}
      <div className="text-[11px] text-muted">{view.meaning}</div>
      {view.expiry && (
        <div
          className="text-[11px] text-muted"
          data-testid="regime-expiry"
          title={view.computedAt ? `Walls computed ${view.computedAt.text} (${view.computedAt.utc})` : undefined}
        >
          {view.expiry}
        </div>
      )}
    </section>
  );
}

function PnlMeter({
  title,
  view,
  testId,
  split = null,
}: {
  title: string;
  view: MeterView;
  testId: string;
  /** The day's realized and open parts (#136), under the total. */
  split?: PnlSplitView | null;
}) {
  const left = Math.min(view.zero, view.position) * 100;
  const width = Math.abs(view.position - view.zero) * 100;
  return (
    <section
      className={`${CARD} ${view.state === "warn" ? "border-warn/60" : view.state === "limit" ? "border-down-text/60" : "border-line"}`}
      aria-label={title}
      data-testid={testId}
      data-state={view.state}
    >
      <div className="text-[11px] text-muted">{title}</div>
      <div className={`flex flex-wrap items-baseline gap-x-2 ${FIGURE[view.state]}`}>
        <Figure text={view.btc ?? "–"} size="text-[20px]" testId={`${testId}-btc`} />
        <span className="whitespace-nowrap text-[14px] font-semibold" data-testid={`${testId}-pct`}>
          {view.pct ?? ""}
        </span>
      </div>
      {view.usd && (
        <div
          className="text-[12px] text-muted"
          data-testid={`${testId}-usd`}
          title="A reference only: the BTC figure at the index now. The books, targets and drawdowns count in BTC."
        >
          {view.usd}
        </div>
      )}
      {split && (
        <div
          className="flex flex-wrap gap-x-1 text-[12px] text-muted"
          data-testid={`${testId}-split`}
          title={split.note}
          aria-label={split.note}
        >
          <span className="whitespace-nowrap">{split.realized} ·</span>{" "}
          <span className="whitespace-nowrap">{split.open}</span>
        </div>
      )}
      <div
        role="meter"
        aria-label={view.ariaLabel}
        aria-valuemin={view.min}
        aria-valuemax={view.max}
        aria-valuenow={view.state === "unavailable" ? undefined : view.min + view.position * (view.max - view.min)}
        className="relative my-1 h-2 rounded-full bg-line"
      >
        {view.state !== "unavailable" && (
          <div className={`absolute inset-y-0 rounded-full ${FILL[view.state]}`} style={{ left: `${left}%`, width: `${width}%` }} />
        )}
        <div className="absolute -inset-y-0.5 w-px bg-muted" style={{ left: `${view.zero * 100}%` }} aria-hidden />
      </div>
      <div className="flex justify-between gap-1 whitespace-nowrap text-[10px] text-muted">
        <span>{view.minLabel}</span>
        <span>{view.maxLabel}</span>
      </div>
      <div className={`text-[12px] ${view.state === "unavailable" ? "text-muted" : FIGURE[view.state]}`} data-testid={`${testId}-text`}>
        {view.text}
      </div>
      {view.distance && (
        <div className="text-[11px] text-muted" data-testid={`${testId}-distance`}>
          {view.distance}
        </div>
      )}
    </section>
  );
}

/** The money first (handoff "Top bar"): instrument, balance and B, the gamma regime, the day
 * and week P&L against their limits, and the data's age. The P&L are counted only (#227): the
 * test trades' are on the Performance page's Test panel; the trading-mode switch beside them. */
export function TopBar({
  asset,
  view,
  account,
  mode,
  auto,
}: {
  asset: string;
  view: StreamView;
  account: AccountStore;
  mode?: TradingModeState;
  /** #270: the Auto trading switch, beside the trading mode. */
  auto?: ReactNode;
}) {
  useSyncExternalStore(account.subscribe, () => account.revision);
  return (
    <header className="grid grid-cols-2 gap-2 md:grid-cols-3 3xl:grid-cols-8" data-testid="top-bar">
      <InstrumentCard asset={asset} view={view} />
      <Balance store={account} />
      <GammaRegime store={account} />
      <PnlMeter title="Day P&L · counted only" view={dayMeter(account.account)} testId="day-pnl" split={pnlSplit(account.account)} />
      <PnlMeter title="Week P&L · counted only" view={weekMeter(account.account)} testId="week-pnl" />
      {mode && <TradingModeSwitch mode={mode} />}
      {auto}
      <FreshnessChips view={view} />
    </header>
  );
}
