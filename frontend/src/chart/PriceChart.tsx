import { useEffect, useRef, useSyncExternalStore, type ReactNode } from "react";
import type { ShadowDay, Timeframe } from "../schema";
import type { MarketStore } from "../lib/market";
import type { Switches } from "../lib/switches";
import { ChartController } from "./controller";
import { formatPrice } from "./chartData";
import { BOOKS_RESET, ZONE_LABEL } from "../lib/time";
import { lateIv, lateNote } from "../lib/dayRange";
import { selectionText, type StripEntry } from "../lib/shadowMarks";
import { levelPrice } from "../lib/shadow";

const NAMES: Record<Timeframe, string> = { "30s": "30 s", "5m": "5 min", "15m": "15 min", "1h": "1 h" };
const STEP: Record<Timeframe, number> = { "30s": 30, "5m": 300, "15m": 900, "1h": 3600 };
const OPEN_SPAN: Record<Timeframe, number> = {
  "30s": 3600,
  "5m": 6 * 3600,
  "15m": 24 * 3600,
  "1h": 5 * 24 * 3600,
};

interface Props {
  store: MarketStore;
  tf: Timeframe;
  switches: Switches;
  /** Today's defended levels and shadow trades (#179), null until read. */
  shadow: ShadowDay | null;
  /** The volume, RSI 14 and delta panes: the 5 min and 30 s charts. */
  panes: boolean;
  /** The bot's signals, entries, exits and stop lines (#136): the 5 min and 30 s charts. */
  signals: boolean;
  /** Tailwind height classes ("min-h-0 flex-1" to fill a panel of the grid, #156). */
  className: string;
  /** The panel's move handle (#156), at the end of the header. */
  grip?: ReactNode;
  /** The detection selected in the DOM's event strip (#182): the 30 s chart draws it. */
  selected?: StripEntry | null;
}

/** `PriceChart` and `HigherTimeframeChart` of the handoff: one component, panes or not. */
export function PriceChart({ store, tf, switches, shadow, panes, signals, className, grip, selected = null }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const controller = useRef<ChartController | null>(null);
  const series = useSyncExternalStore(store.subscribe, () => store.get(tf));
  const levels = useSyncExternalStore(store.subscribe, () => store.levels);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const chart = new ChartController(element, {
      panes,
      seconds: tf === "30s",
      signals,
      openSpan: OPEN_SPAN[tf],
      step: STEP[tf],
      name: tf,
    });
    controller.current = chart;
    const sync = () => {
      chart.sync(store.get(tf));
      chart.syncLevels(store.levels);
      chart.syncTrades(store.trades);
    };
    sync();
    const unsubscribe = store.subscribe(sync);
    return () => {
      unsubscribe();
      chart.destroy();
      controller.current = null;
    };
  }, [store, tf, panes, signals]);

  useEffect(() => controller.current?.applySwitches(switches), [switches, tf, panes, signals]);
  useEffect(() => controller.current?.syncShadow(shadow), [shadow, tf, panes, signals]);
  useEffect(
    () =>
      controller.current?.selectShadow(
        selected ? { price: selected.price, time: Date.parse(selected.time) / 1000, text: selectionText(selected) } : null,
      ),
    [selected, tf, panes, signals],
  );

  const hasWalls = levels.walls.some((w) => w.put.length > 0 || w.call.length > 0);
  const hasFlip = levels.walls.some((w) => w.flip !== null);
  const last = series.bars.at(-1);
  const sigmaShown = switches.daySigma ? levels.sigma : null;
  const late = sigmaShown ? lateIv(sigmaShown) : null;
  const name = NAMES[tf];
  const drawn = [
    "EMA 9",
    "SMA 20",
    "VWAP",
    switches.vwapBands && "VWAP σ bands",
    sigmaShown && (late ? `the day σ lines (${late})` : "the day σ lines"),
    switches.openPct && levels.sigma && "the open's ±0.5 to 2 % levels",
    hasWalls && switches.walls && "the call and put walls",
    hasWalls && switches.wallRanges && "their ranges",
    hasFlip && switches.flip && "the gamma flip",
    switches.swings && "swings",
    signals && switches.trades && "the bot's signals, entries, exits and stops",
    switches.shadow && shadow && shadow.signals.length > 0 && "the defended levels with their scores (shadow mode)",
    signals && switches.shadow && shadow && shadow.trades.length > 0 && "the shadow trades, hollow, labelled Shadow",
  ].filter(Boolean);
  const label =
    `${name} chart, time in ${ZONE_LABEL}: candles` +
    (drawn.length ? `, ${drawn.join(", ")}` : "") +
    (panes ? "; panes: volume in BTC, RSI 14 with guides at 70, 50 and 30, delta in BTC" : "");

  return (
    <section
      className="flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-2"
      data-testid={`chart-${tf}`}
    >
      <header className="mb-1 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-[12px]">
        <h2 className="text-[13px] font-semibold text-text">{name}</h2>
        <span
          className="text-muted"
          data-testid={`zone-${tf}`}
          title={`Times in Brasília time (UTC−3). The candles keep their UTC boundaries; the day starts ${BOOKS_RESET}.`}
        >
          {ZONE_LABEL}
        </span>
        <span className="text-muted" data-testid={`legend-${tf}`}>
          {last?.candle ? (
            <>
              O {formatPrice(last.candle.open)} H {formatPrice(last.candle.high)} L{" "}
              {formatPrice(last.candle.low)} C{" "}
              <span className="text-text" data-testid={`close-${tf}`}>
                {formatPrice(last.candle.close)}
              </span>
            </>
          ) : (
            "–"
          )}
        </span>
        {late && sigmaShown && (
          <span className="text-sigma" data-testid={`late-sigma-${tf}`} title={lateNote(sigmaShown) ?? undefined}>
            σ · {late}
          </span>
        )}
        {last?.indicator && (
          <span className="flex gap-2">
            <span className="text-ema9">EMA 9 {formatPrice(last.indicator.ema9)}</span>
            <span className="text-sma20">SMA 20 {formatPrice(last.indicator.sma20)}</span>
            <span className="text-vwap">VWAP {formatPrice(last.indicator.vwap)}</span>
          </span>
        )}
        {selected && (
          <span className="text-shadow" data-testid={`selected-${tf}`}>
            Selected: {selected.title} {levelPrice(selected.price)} · Esc clears
          </span>
        )}
        {grip && <span className="ml-auto self-start">{grip}</span>}
      </header>
      <div className={`relative overflow-hidden rounded-[var(--radius-chart)] ${className}`}>
        <div ref={box} className="absolute inset-0" role="img" aria-label={label} />
        {!series.loaded && (
          <div className="absolute inset-0 grid place-items-center bg-chart/80 text-muted">
            Loading the {name} history…
          </div>
        )}
      </div>
    </section>
  );
}
