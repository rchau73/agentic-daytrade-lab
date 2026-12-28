// The Overview's status strip (#347, design "Cockpit", approved by the owner 2026-12-28): the
// eight header cards of before become one row of chips about 56 px tall, each opening a popover
// with the full story. The chips: the stream, Auto · mode, Day P&L, Balance, Gamma, the bot's
// trade and the data's age (C10), then "Layers ▾". What moved to the Performance page (the
// realized/open split, the BTC to the target and the drawdown, the BTC balance and B's sizing,
// the books reset, the manual position) is in `TodayBooks.tsx`. #372: a "?" beside each chip opens
// its help (on a phone, a "? Help" line inside the chip's popover instead).
import { useCallback, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from "react";
import {
  balanceView,
  dayMeter,
  formatPrice,
  regimeView,
  weekMeter,
  type AccountStore,
  type MeterState,
  type MeterView,
  type RegimeTone,
} from "../lib/account";
import { useMediaQuery } from "../lib/hooks";
import { autoView } from "../lib/manual";
import type { ManualDesk } from "../lib/manualDesk";
import type { MarketStore } from "../lib/market";
import { navigate } from "../lib/route";
import { formatAge, type ChipState, type StreamView } from "../lib/status";
import { balanceChip, dataChip, gammaChip, pnlChip, tradeChip } from "../lib/strip";
import { switchView } from "../lib/tradingMode";
import type { TradingModeState } from "../lib/useTradingMode";
import { helpLink } from "../lib/guide";
import { HelpLink, HelpText } from "./HelpLink";
import { AutoSwitch } from "./Manual";
import { OpenTradeCard } from "./OpenTradeCard";
import { Popover } from "./Popover";
import { TradingModeSwitch } from "./TestMode";

export type ChipId = "auto" | "pnl" | "balance" | "gamma" | "trade" | "data" | "layers";

/** A chip: a real button at least 44 px tall, its name small over its value. */
const CHIP =
  "flex min-h-[44px] min-w-0 flex-col justify-center rounded-[var(--radius-card)] border bg-surface px-2.5 py-1 text-left leading-tight hover:bg-line/60";
const NAME = "text-[11px] text-muted";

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
const METER_BORDER: Record<MeterState, string> = {
  unavailable: "border-line",
  gain: "border-line",
  target: "border-up/60",
  loss: "border-line",
  warn: "border-warn/70",
  limit: "border-down-text/70",
};

const DATA_TONE: Record<ChipState, { chip: string; symbol: string }> = {
  ok: { chip: "border-line text-up-text", symbol: "✓" },
  warn: { chip: "border-warn/70 bg-warn/10 text-warn", symbol: "!" },
  stale: { chip: "border-down-text/80 bg-down/15 text-down-text", symbol: "×" },
};

const GAMMA_TONE: Record<RegimeTone, string> = {
  positive: "border-line text-flip",
  negative: "border-warn text-warn",
  neutral: "border-line text-muted",
  unknown: "border-line text-muted",
};

const STREAM: Record<StreamView["state"], { dot: string; word: string }> = {
  live: { dot: "bg-up-text live-dot", word: "Live" },
  connecting: { dot: "bg-muted", word: "Connecting…" },
  lost: { dot: "bg-warn", word: "Stream lost" },
  closed: { dot: "bg-down-text", word: "Closed" },
};

/** The meter from the drawdown to the target, zero marked: the chip's thin one and the popover's. */
function Meter({ view, thin = false }: { view: MeterView; thin?: boolean }) {
  const left = Math.min(view.zero, view.position) * 100;
  const width = Math.abs(view.position - view.zero) * 100;
  return (
    <div
      role="meter"
      aria-label={view.ariaLabel}
      aria-valuemin={view.min}
      aria-valuemax={view.max}
      aria-valuenow={view.state === "unavailable" ? undefined : view.min + view.position * (view.max - view.min)}
      className={`relative rounded-full bg-line ${thin ? "mt-0.5 h-1 w-full" : "my-1 h-2"}`}
    >
      {view.state !== "unavailable" && (
        <div className={`absolute inset-y-0 rounded-full ${FILL[view.state]}`} style={{ left: `${left}%`, width: `${width}%` }} />
      )}
      <div className="absolute -inset-y-0.5 w-px bg-muted" style={{ left: `${view.zero * 100}%` }} aria-hidden />
    </div>
  );
}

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

/** A period's P&L in the Day P&L popover: the figure, % of B, the meter from the drawdown to
 * the target and the text state. The split and the distances are on the Performance page. */
export function PnlMeter({ title, view, testId }: { title: string; view: MeterView; testId: string }) {
  return (
    <section
      className={`rounded-[var(--radius-card)] border px-3 py-2 ${METER_BORDER[view.state]}`}
      aria-label={title}
      data-testid={testId}
      data-state={view.state}
    >
      <div className="text-[11px] text-muted">{title}</div>
      <div className={`flex flex-wrap items-baseline gap-x-2 ${FIGURE[view.state]}`}>
        <Figure text={view.btc ?? "–"} size="text-[18px]" testId={`${testId}-btc`} />
        <span className="whitespace-nowrap text-[13px] font-semibold" data-testid={`${testId}-pct`}>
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
      <Meter view={view} />
      <div className="flex justify-between gap-1 whitespace-nowrap text-[11px] text-muted">
        <span>{view.minLabel}</span>
        <span>{view.maxLabel}</span>
      </div>
      <div className={`text-[12px] ${view.state === "unavailable" ? "text-muted" : FIGURE[view.state]}`} data-testid={`${testId}-text`}>
        {view.text}
      </div>
    </section>
  );
}

function Balance({ store }: { store: AccountStore }) {
  const view = balanceView(store.account);
  const missing = store.account?.missing ?? [];
  const flags = store.account?.flags ?? [];
  return (
    <section aria-label="Margin balance" data-testid="balance-card" className="flex flex-col gap-0.5">
      <div className="text-[11px] text-muted">
        Margin balance{store.account?.environment ? ` · ${store.account.environment}` : ""}
      </div>
      {view.connected ? (
        <Figure text={view.balance} size="text-[18px]" testId="balance" />
      ) : (
        <div className="text-[14px] font-semibold text-warn" data-testid="balance">
          {view.balance}
        </div>
      )}
      <div className="text-[12px]" data-testid="budget">
        {view.b} <span className="text-muted">· {view.band}</span>
        {view.size && (
          <span className="text-warn" data-testid="budget-size" title={view.size.note}>
            {" "}
            · {view.size.text}
          </span>
        )}
      </div>
      {view.size && <div className="text-[11px] text-muted">{view.size.note}</div>}
      {view.late && (
        <div className="text-[11px] text-warn" data-testid="book-late" title={view.late.note}>
          {view.late.text}
        </div>
      )}
      {view.status && view.connected && <div className="text-[11px] text-warn">{view.status}</div>}
      {!view.connected && view.status && view.status !== view.balance && (
        <div className="text-[11px] text-muted">{view.status.replace(/^account not connected: /, "")}</div>
      )}
      {store.link.state === "lost" && <div className="text-[11px] text-warn">Account stream lost: reconnecting…</div>}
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
      <PerformanceLink text="The BTC balance and how B is sized: Performance" />
    </section>
  );
}

function GammaDetails({ store, market }: { store: AccountStore; market: MarketStore }) {
  const latest = useSyncExternalStore(market.subscribe, () => market.levels.walls.at(-1) ?? null);
  const chip = gammaChip(store.regime, latest);
  const view = regimeView(store.regime);
  // the spot's distance is the account's (the walls message has no spot): shown only when it
  // tells of the same regime and flip as the walls on the charts
  const agrees = store.regime !== null && store.regime.regime === chip.tone && chipFlip(store.regime.flip) === chip.flip;
  return (
    <section aria-label="Gamma regime, 0DTE" data-testid="regime-card" data-tone={chip.tone} className="flex flex-col gap-0.5">
      <div className="text-[11px] text-muted">Gamma regime · 0DTE</div>
      <div className={`text-[18px] font-semibold ${GAMMA_TEXT[chip.tone]}`} data-testid="regime">
        {chip.tone === "unknown" ? "Unknown" : chip.label.toUpperCase()}
      </div>
      {chip.flip && (
        <div className="text-[12px]" data-testid="regime-flip">
          {chip.flip}
        </div>
      )}
      {agrees && view.spot && (
        <div className="text-[12px]" data-testid="regime-spot">
          {view.spot}
        </div>
      )}
      <div className="text-[11px] text-muted">{chip.tone === "unknown" ? chip.reason : MEANING[chip.tone]}</div>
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

const chipFlip = (flip: number | null) => (flip === null ? "no flip" : `flip ${formatPrice(flip)}`);

const GAMMA_TEXT: Record<RegimeTone, string> = {
  positive: "text-flip",
  negative: "text-warn",
  neutral: "text-muted",
  unknown: "text-muted",
};

const MEANING: Record<Exclude<RegimeTone, "unknown">, string> = {
  positive: "Dealers damp the moves: the wall ranges tend to hold.",
  negative: "Dealers chase the moves: ranges break more easily.",
  neutral: "Little dealer gamma near the price: no pull either way.",
};

/** The Data popover: one feed per row against its C10 limit, the server's clock, the flow's
 * channels, the disk when it is low and the newest candle gap of the last 24 h (#294). */
function DataAge({ view }: { view: StreamView }) {
  return (
    <section aria-label="Data age" className="flex flex-col gap-1">
      <div className="flex justify-between gap-2 text-[11px] text-muted">
        <span>Data age against the C10 limits</span>
        {view.asOf && (
          <span data-testid="server-clock" title={`Server time ${view.asOf.utc}`}>
            {view.asOf.text}
          </span>
        )}
      </div>
      <ul className="flex flex-col gap-1">
        {view.chips.map((c) => (
          <li
            key={c.feed}
            className={`flex justify-between gap-2 rounded-md border px-2 py-1 text-[12px] ${DATA_TONE[c.state].chip}`}
            data-testid={`age-${c.feed}`}
            data-state={c.state}
          >
            <span>
              {c.symbol} {c.label} {formatAge(c.age)}
            </span>
            <span className="text-muted"> limit {LIMIT_TEXT[c.feed]}</span>
          </li>
        ))}
      </ul>
      {view.flowFeed && (
        <div
          className="text-[12px] text-muted"
          data-testid="flow-feed"
          title={
            view.flowFeed === "flow: raw"
              ? "Times & Trades and the DOM: every trade and book change as it happens (raw channels)"
              : "Times & Trades and the DOM: Deribit's 100 ms channels (no mainnet read-only key for the raw ones)"
          }
        >
          {view.flowFeed}
        </div>
      )}
      {view.disk && (
        <div className={`text-[12px] ${view.disk.state === "critical" ? "text-down-text" : "text-warn"}`} data-testid="disk" title={view.disk.title}>
          {view.disk.text}
        </div>
      )}
      {view.gap && (
        <div className="text-[12px] text-warn" data-testid="candle-gap" title={view.gap.title}>
          {view.gap.text}
        </div>
      )}
      <p className="text-[11px] text-muted">The bot takes no entry on data older than its limit (C10).</p>
    </section>
  );
}

const LIMIT_TEXT = { candles_30s: "45 s", walls: "2 min", flow: "1 s" } as const;

function PerformanceLink({ text }: { text: string }) {
  const onClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("/performance");
  };
  return (
    <a href="/performance" onClick={onClick} className="mt-1 inline-flex min-h-[28px] items-center text-[12px] text-info underline" data-testid="to-performance">
      {text} →
    </a>
  );
}

/** The strip: one row of chips, wrapping on a narrow window. One popover is open at a time. */
export function StatusStrip({
  asset,
  view,
  account,
  market,
  desk,
  mode,
  layers,
}: {
  asset: string;
  view: StreamView;
  account: AccountStore;
  market: MarketStore;
  desk: ManualDesk;
  mode: TradingModeState;
  /** "Layers ▾" (#347), at the end of the row; it opens with `open === "layers"`. */
  layers: (open: boolean, onOpen: () => void, onClose: () => void) => ReactNode;
}) {
  useSyncExternalStore(account.subscribe, () => account.revision);
  const manual = useSyncExternalStore(market.subscribe, () => market.manual);
  const trade = useSyncExternalStore(market.subscribe, () => market.trades.open);
  const last = useSyncExternalStore(market.subscribe, () => market.get("30s").bars.at(-1)?.candle?.close ?? null);
  const latestWalls = useSyncExternalStore(market.subscribe, () => market.levels.walls.at(-1) ?? null);
  const [open, setOpen] = useState<ChipId | null>(null);
  const wide = useMediaQuery("(min-width: 768px)"); // #372: on a phone the help is inside each popover
  const close = useCallback(() => setOpen(null), []);
  const opener = (id: ChipId) => () => setOpen(id);

  const day = dayMeter(account.account);
  const pnl = pnlChip(day);
  const balance = balanceChip(account.account);
  const gamma = gammaChip(account.regime, latestWalls);
  const bot = tradeChip(trade, last);
  const data = dataChip(view);
  const auto = autoView(manual?.auto, manual?.bot_trade_open ?? false, trade?.trade_id ?? null, manual?.stale ?? false);
  const modeView = switchView(mode.view);
  const test = mode.view?.mode === "test";
  const autoTone = auto.tone === "kill" ? "border-down-text/80 text-down-text" : auto.tone === "paused" ? "border-warn/70 text-warn" : "border-line text-text";
  const stream = STREAM[view.state];
  const manualOpen = !!manual?.trade && manual.trade.open > 0;

  return (
    <header
      className="flex min-h-[54px] flex-wrap items-center gap-1.5 rounded-[var(--radius-card)] border border-line bg-surface px-1.5 py-1"
      aria-label="Status"
      data-testid="status-strip"
    >
      <div className="flex min-h-[44px] flex-col justify-center px-1.5 leading-tight" aria-label="Instrument and stream">
        <span className="text-[12px] font-semibold">{asset}-PERPETUAL</span>
        <span className="flex items-center gap-1.5 text-[12px] text-muted" data-testid="stream-state" title="The Deribit stream, via our server">
          <span className={`inline-block size-2 shrink-0 rounded-full ${stream.dot}`} aria-hidden />
          {stream.word}
        </span>
      </div>
      {wide && <HelpLink to={helpLink("the-screen#stream")} name="the stream" className="-ml-1.5 inline-flex" />}

      <Popover
        open={open === "auto"}
        onOpen={opener("auto")}
        onClose={close}
        testId="chip-auto"
        panelLabel="Auto trading and the trading mode"
        buttonClass={`${CHIP} ${autoTone} ${test ? "border-2 border-dashed border-test" : ""}`}
        button={
          <>
            <span className={NAME}>Auto · mode</span>
            <span className="whitespace-nowrap text-[13px] font-semibold" data-testid="chip-auto-text">
              {auto.label.replace(/^Auto: /, "Auto ")} · <span className={test ? "text-test" : ""}>{modeView.label.replace(/ mode$/, "")}</span>
            </span>
          </>
        }
      >
        <div className="flex flex-col gap-2">
          <AutoSwitch desk={desk} store={market} />
          <TradingModeSwitch mode={mode} />
          <HelpText to={helpLink("auto-test-paused#auto-chip")} name="Auto, Test and paused" />
        </div>
      </Popover>
      {wide && <HelpLink to={helpLink("auto-test-paused#auto-chip")} name="Auto · mode" className="-ml-1.5 inline-flex" />}

      <Popover
        open={open === "pnl"}
        onOpen={opener("pnl")}
        onClose={close}
        testId="chip-pnl"
        panelLabel="Day and week P&L"
        buttonLabel={`Day P&L ${pnl.btc}, ${pnl.progress}`}
        buttonClass={`${CHIP} w-[210px] ${METER_BORDER[day.state]}`}
        button={
          <>
            <span className={`flex w-full justify-between gap-2 whitespace-nowrap ${NAME}`}>
              <span>Day P&amp;L</span>
              <span className={FIGURE[day.state]} data-testid="chip-pnl-progress">
                {pnl.progress}
              </span>
            </span>
            <span className={`text-[13px] font-semibold ${FIGURE[day.state]}`} data-testid="chip-pnl-btc">
              {pnl.btc}
            </span>
            <span aria-hidden className="block w-full">
              <Meter view={day} thin />
            </span>
          </>
        }
        width="w-[380px]"
      >
        <div className="flex flex-col gap-2">
          <PnlMeter title="Day P&L · counted only" view={day} testId="day-pnl" />
          <PnlMeter title="Week P&L · counted only" view={weekMeter(account.account)} testId="week-pnl" />
          <PerformanceLink text="Realized and open, the BTC to the target and to the drawdown: Performance" />
          <div className="md:hidden">
            <HelpText to={helpLink("the-screen#day-pnl")} name="Day P&L" />
          </div>
        </div>
      </Popover>
      {wide && <HelpLink to={helpLink("the-screen#day-pnl")} name="Day P&L" className="-ml-1.5 inline-flex" />}

      <Popover
        open={open === "balance"}
        onOpen={opener("balance")}
        onClose={close}
        testId="chip-balance"
        panelLabel="Margin balance and B"
        buttonClass={`${CHIP} ${balance.connected ? "border-line" : "border-warn/70"}`}
        button={
          <>
            <span className={NAME}>Balance</span>
            <span className={`whitespace-nowrap text-[13px] font-semibold ${balance.connected ? "" : "text-warn"}`} data-testid="chip-balance-text">
              {balance.text}
            </span>
          </>
        }
      >
        <Balance store={account} />
        <div className="md:hidden">
          <HelpText to={helpLink("the-screen#balance")} name="Balance" />
        </div>
      </Popover>
      {wide && <HelpLink to={helpLink("the-screen#balance")} name="Balance" className="-ml-1.5 inline-flex" />}

      <Popover
        open={open === "gamma"}
        onOpen={opener("gamma")}
        onClose={close}
        testId="chip-gamma"
        panelLabel="Gamma regime"
        buttonClass={`${CHIP} ${GAMMA_TONE[gamma.tone]}`}
        button={
          <>
            <span className={NAME}>Gamma · 0DTE</span>
            <span className="whitespace-nowrap text-[13px] font-semibold" data-testid="chip-gamma-text">
              {gamma.label}
              {gamma.flip && <span className="font-normal text-text"> · {gamma.flip}</span>}
            </span>
          </>
        }
      >
        <GammaDetails store={account} market={market} />
        <div className="md:hidden">
          <HelpText to={helpLink("the-screen#gamma")} name="Gamma · 0DTE" />
        </div>
      </Popover>
      {wide && <HelpLink to={helpLink("the-screen#gamma")} name="Gamma · 0DTE" className="-ml-1.5 inline-flex" />}

      <Popover
        open={open === "trade"}
        onOpen={opener("trade")}
        onClose={close}
        testId="chip-trade"
        panelLabel="The bot's trade"
        align="right"
        width="w-[400px]"
        buttonClass={`${CHIP} border-line`}
        button={
          <>
            <span className={NAME}>Bot trade{manualOpen ? " · manual open" : ""}</span>
            <span
              className={`whitespace-nowrap text-[13px] font-semibold ${
                bot.tone === "long" ? "text-up-text" : bot.tone === "short" ? "text-down-text" : "text-muted"
              }`}
              data-testid="chip-trade-text"
            >
              {bot.text}
            </span>
          </>
        }
      >
        <OpenTradeCard store={market} />
        <div className="md:hidden">
          <HelpText to={helpLink("the-screen#bot-trade")} name="Bot trade" />
        </div>
      </Popover>
      {wide && <HelpLink to={helpLink("the-screen#bot-trade")} name="Bot trade" className="-ml-1.5 inline-flex" align="right" />}

      <Popover
        open={open === "data"}
        onOpen={opener("data")}
        onClose={close}
        testId="chip-data"
        panelLabel="Data age (C10)"
        align="right"
        width="w-[320px]"
        buttonLabel={data.label}
        buttonClass={`${CHIP} ${DATA_TONE[data.state].chip}`}
        button={
          <>
            <span className={NAME}>Data · C10</span>
            <span className="whitespace-nowrap text-[13px] font-semibold" data-testid="chip-data-text" data-state={data.state}>
              {DATA_TONE[data.state].symbol} {data.text}
            </span>
          </>
        }
      >
        <DataAge view={view} />
        <div className="md:hidden">
          <HelpText to={helpLink("the-screen#data")} name="Data · C10" />
        </div>
      </Popover>
      {wide && <HelpLink to={helpLink("the-screen#data")} name="Data · C10" className="-ml-1.5 inline-flex" align="right" />}

      {view.disk && (
        <span
          role="status"
          className={`rounded-full border px-2 py-0.5 text-[12px] ${view.disk.state === "critical" ? "border-down-text/80 text-down-text" : "border-warn/70 text-warn"}`}
          data-testid="disk-chip"
          title={view.disk.title}
        >
          {view.disk.text}
        </span>
      )}

      <div className="ml-auto flex items-center">
        {layers(open === "layers", opener("layers"), close)}
        <HelpLink to={helpLink("the-screen#layers")} name="Layers" align="right" />
      </div>
    </header>
  );
}
