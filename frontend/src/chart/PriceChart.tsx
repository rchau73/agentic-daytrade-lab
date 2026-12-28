import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import type { CandleData, CaseData, ShadowDay, Timeframe, TradeTargetChange, VolumeProfileData } from "../schema";
import type { MarketStore } from "../lib/market";
import { WALL_SETS, type Switches, type WallSet } from "../lib/switches";
import { ChartController } from "./controller";
import { chartSetup, drawsDelta, drawsManual, drawsProfile as profileOn } from "./setup";
import type { ManualDesk } from "../lib/manualDesk";
import { controls, manualLines, positionLine } from "../lib/manual";
import { botLines, botPositionLine, liveMoves, MOVE_SHOWN_MS } from "../lib/botOrders";
import { NO_MANUAL } from "./manualGestures";
import { formatPrice, sma200Legend } from "./chartData";
import { shadowNote, wallsOf } from "./levels";
import { BOOKS_RESET, ZONE_LABEL } from "../lib/time";
import { lateIv, lateNote } from "../lib/dayRange";
import { selectionText, type StripEntry } from "../lib/shadowMarks";
import { levelPrice } from "../lib/shadow";
import { candleTime, newDraft, type CaseDraft } from "../lib/cases";
import { CaseDialog } from "../components/CaseForm";
import { dayLegend, profileLegend, profileTooltip } from "../lib/volumeProfile";
import { CHART_SPANS, chartDraws, SPAN_LABEL, SPAN_WORDS, type ChartSpan } from "../lib/profileSpan";
import type { FlowFlag } from "../lib/flowLabels";
import { CandleCountdown, type CountdownClock } from "../components/CandleCountdown";

const NAMES: Record<Timeframe, string> = { "30s": "30 s", "5m": "5 min", "15m": "15 min", "1h": "1 h" };

interface Props {
  store: MarketStore;
  tf: Timeframe;
  switches: Switches;
  /** Today's defended levels and shadow trades (#179), null until read. */
  shadow: ShadowDay | null;
  /** The volume and RSI 14 panes (#416: every chart); the 5 min and 30 s charts add the delta. */
  panes: boolean;
  /** The bot's signals, entries, exits and stop lines (#136): the 5 min and 30 s charts. */
  signals: boolean;
  /** Tailwind height classes ("min-h-0 flex-1" to fill a panel of the grid, #156). */
  className: string;
  /** The panel's move handle (#156), at the end of the header. */
  grip?: ReactNode;
  /** The detection selected in the DOM's event strip (#182): the 30 s chart draws it. */
  selected?: StripEntry | null;
  /** The owner's cases (#203), drawn as ★ with the "My cases" switch; empty: none. */
  cases?: readonly CaseData[];
  /** Whether a case can be saved here (the cases folder is writable). */
  casesWritable?: boolean;
  /** A case was saved: read the journal again. */
  onCaseSaved?: (saved: CaseData) => void;
  /** The anchored volume profile (#247): the 5 min and 30 s charts draw it (#257, `setup.ts`);
   * the 15 min and 1 h charts ignore it. */
  profile?: VolumeProfileData | null;
  /** #396: the UTC day's volume profile (from 00:00 UTC), drawn as `profileSpan` says. */
  dayProfile?: VolumeProfileData | null;
  /** #396: Swing, Day or Both, and its selector in the header (the 5 min and 30 s charts). */
  profileSpan?: ChartSpan;
  onProfileSpan?: (span: ChartSpan) => void;
  /** #249: which walls this chart draws, and its "Walls" selector (the 5 min chart only). */
  wallSet?: WallSet;
  onWallSet?: (set: WallSet) => void;
  /** #270: the manual desk (the 5 min and 30 s charts draw its lines and take its gestures), and
   * whether the market stream is live (stale data disables the controls). */
  desk?: ManualDesk;
  streamLive?: boolean;
  /** #321: the trade review (the 5 min and 30 s charts): the window the chart opens on, the
   * trade's target changes and its close. `store` then holds the review's frame, not the live
   * stream; the live bot lines are not drawn. Absent: the live chart, as before. */
  review?: ChartReview | null;
  /** #322: under the chart (the review's event log and 30 s flow); absent: nothing. */
  footer?: ReactNode;
  /** #410: the candle countdown badge's clock (the server's, or the playback's); absent: none. */
  clock?: CountdownClock;
}

export interface ChartReview {
  from: number;
  to: number;
  targets: readonly TradeTargetChange[];
  closedAt: number | null;
  /** #326: the owner's flow labels, flags on the time axis. */
  flags?: readonly FlowFlag[];
}

const noSubscribe = () => () => {};
const noSnapshot = () => null;

/** `PriceChart` and `HigherTimeframeChart` of the handoff: one component, panes or not. */
const NO_CASES: readonly CaseData[] = [];
const NO_FLAGS: readonly FlowFlag[] = [];

export function PriceChart({
  store,
  tf,
  switches,
  shadow,
  panes,
  signals,
  className,
  grip,
  selected = null,
  cases = NO_CASES,
  casesWritable = true,
  onCaseSaved,
  profile: profileData,
  dayProfile: dayData,
  profileSpan = "swing",
  onProfileSpan,
  wallSet = "today",
  onWallSet,
  desk: deskProp,
  streamLive = true,
  review = null,
  footer,
  clock,
}: Props) {
  const desk = drawsManual(tf) ? deskProp : undefined;
  const drawsProfile = profileOn(tf);
  const profile = drawsProfile ? (profileData ?? null) : null;
  const dayProfile = drawsProfile ? (dayData ?? null) : null;
  const draws = chartDraws(profileSpan);
  const box = useRef<HTMLDivElement>(null);
  const controller = useRef<ChartController | null>(null);
  const series = useSyncExternalStore(store.subscribe, () => store.get(tf));
  const levels = useSyncExternalStore(store.subscribe, () => store.levels);
  const manual = useSyncExternalStore(store.subscribe, () => store.manual);
  // the position line's P&L follows the last trade price, not only the desk's own messages
  const lastClose = series.bars.at(-1)?.candle?.close ?? null;
  const deskSnap = useSyncExternalStore(desk?.subscribe ?? noSubscribe, desk?.snapshot ?? noSnapshot);
  // the bot's own trade lines (5 min and 30 s, with the bot's signals): its orders and its card
  const drawsBot = drawsManual(tf) && signals && review === null;
  const reviewFrom = review?.from ?? null;
  const reviewTo = review?.to ?? null;
  const botOrders = useSyncExternalStore(store.subscribe, () => store.botOrders);
  const botMoves = useSyncExternalStore(store.subscribe, () => store.botMoves);
  const botTrade = useSyncExternalStore(store.subscribe, () => store.trades.open);
  // a moved line's tag fades: draw again until the last fresh move is old
  const [fadeTick, setFadeTick] = useState(0);
  // #203: the candle a click picked, and the "I'd take this" form
  const [picked, setPicked] = useState<number | null>(null);
  const [draft, setDraft] = useState<CaseDraft | null>(null);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const setup = chartSetup(tf, panes, signals);
    const chart = new ChartController(
      element,
      reviewFrom !== null && reviewTo !== null ? { ...setup, review: { from: reviewFrom, to: reviewTo } } : setup,
    );
    controller.current = chart;
    chart.setOnPick((time) => setPicked((current) => (current === time ? null : time)));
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
  }, [store, tf, panes, signals, drawsProfile, reviewFrom, reviewTo]);

  useEffect(() => controller.current?.applySwitches(switches), [switches, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo]);
  const reviewTargets = review?.targets ?? null;
  const reviewClosed = review?.closedAt ?? null;
  useEffect(
    () =>
      controller.current?.syncReview(reviewTargets === null ? null : { targets: reviewTargets, closedAt: reviewClosed }),
    [reviewTargets, reviewClosed, store, tf, panes, signals, drawsProfile, reviewFrom, reviewTo],
  );
  const reviewFlags = review?.flags ?? NO_FLAGS;
  useEffect(
    () => controller.current?.syncFlowFlags(reviewFlags),
    [reviewFlags, store, tf, panes, signals, drawsProfile, reviewFrom, reviewTo],
  );
  useEffect(() => controller.current?.setWallSet(wallSet), [wallSet, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo]);
  useEffect(
    () => controller.current?.syncVolumeProfile(profile),
    [profile, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo],
  );
  useEffect(
    () => controller.current?.syncDayProfile(dayProfile),
    [dayProfile, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo],
  );
  useEffect(
    () => controller.current?.setProfileSpan(profileSpan),
    [profileSpan, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo],
  );
  useEffect(() => controller.current?.syncShadow(shadow), [shadow, tf, panes, signals, store, reviewFrom, reviewTo]);
  useEffect(() => controller.current?.syncCases(cases), [cases, tf, panes, signals, store, reviewFrom, reviewTo]);
  // #270: the manual desk's handlers and lines (the 5 min and 30 s charts)
  useEffect(() => {
    controller.current?.setManualHandlers(
      desk
        ? {
            order: (side, price) => void desk.order(side, price),
            move: (label, from, to) => void desk.move(label, from, to),
            cancel: (label) => void desk.cancel(label),
            disarm: () => desk.arm(null),
          }
        : null,
    );
  }, [desk, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo]);
  useEffect(() => {
    if (!desk || !deskSnap) {
      controller.current?.syncManual(NO_MANUAL);
      return;
    }
    const allowed = controls(manual, streamLive);
    controller.current?.syncManual({
      lines: manualLines(manual, deskSnap.moves, deskSnap.cancelled),
      last: manual?.last_price ?? null,
      armed: deskSnap.armed,
      position: positionLine(manual, lastClose ?? manual?.last_price),
      orders: allowed.orders === null,
      manage: allowed.manage === null,
    });
  }, [desk, deskSnap, manual, lastClose, streamLive, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo]);
  useEffect(() => {
    if (!drawsBot) return;
    const now = performance.now();
    // PRD E9: a taken-over trade's orders are the owner's lines (the manual desk's), not BOT's
    const taken = manual?.taken_over && manual.taken_over.trade_id === botOrders?.trade_id;
    controller.current?.syncBot({
      lines: taken ? [] : botLines(botOrders, botMoves, now, botTrade && botTrade.trade_id === botOrders?.trade_id ? botTrade.slices : null),
      position: taken ? null : botPositionLine(botTrade, lastClose),
    });
    const fresh = liveMoves(botMoves, now);
    if (fresh.length === 0) return;
    const timer = setTimeout(() => setFadeTick((n) => n + 1), Math.min(500, MOVE_SHOWN_MS));
    return () => clearTimeout(timer);
  }, [drawsBot, botOrders, botMoves, botTrade, lastClose, fadeTick, manual, tf, panes, signals, drawsProfile, store, reviewFrom, reviewTo]);
  useEffect(
    () =>
      controller.current?.selectShadow(
        selected ? { price: selected.price, time: Date.parse(selected.time) / 1000, text: selectionText(selected) } : null,
      ),
    [selected, tf, panes, signals, store, reviewFrom, reviewTo],
  );

  const candles = useMemo(
    () => series.bars.flatMap((b) => (b.candle ? [b.candle] : [])),
    [series],
  );
  const pickedCandle = picked === null ? null : (candles.find((c) => Date.parse(c.start) / 1000 === picked) ?? null);
  const lastClosed = candles.findLast((c) => c.closed) ?? null;
  const target: CandleData | null = pickedCandle ?? lastClosed;
  const openForm = () => target && setDraft(newDraft("long", target, levels.walls));

  const drawnWalls = useMemo(() => wallsOf(levels.walls, wallSet), [levels.walls, wallSet]);
  const hasWalls = drawnWalls.some((w) => w.put.length > 0 || w.call.length > 0);
  const note = shadowNote(wallSet); // #249: a stable set is shadow, never traded
  const setName = WALL_SETS.find((s) => s.id === wallSet)?.name ?? wallSet;
  const wallsName = note ? `the ${setName} call and put walls (shadow, not traded)` : "the call and put walls";
  const hasFlip = levels.walls.some((w) => w.flip !== null);
  const last = series.bars.at(-1);
  const sigmaShown = switches.daySigma ? levels.sigma : null;
  const late = sigmaShown ? lateIv(sigmaShown) : null;
  const name = NAMES[tf];
  const sma200 = sma200Legend(last?.indicator);
  const drawn = [
    "EMA 9",
    "SMA 20",
    last?.indicator &&
      (typeof last.indicator.sma200 === "number"
        ? "SMA200 (purple)"
        : `no SMA200 yet (it starts at the 200th closed bar: ${last.indicator.sma200_needs} more)`),
    "VWAP",
    switches.vwapBands && "VWAP σ bands",
    sigmaShown && (late ? `the day σ lines (${late})` : "the day σ lines"),
    switches.openPct && levels.sigma && "the open's ±0.5 to 2 % levels",
    hasWalls && switches.walls && wallsName,
    hasWalls && switches.wallRanges && "their ranges",
    hasFlip && switches.flip && "the gamma flip",
    switches.swings && "swings",
    signals && switches.trades && "the bot's signals, entries, exits and stops",
    review && switches.trades && "the reviewed trade's stops (red, dashed) and targets (green, dashed) where they rested over time",
    !!review?.flags?.length && `your ${review.flags.length} flow labels, flagged on the time axis`,
    switches.shadow && shadow && shadow.signals.length > 0 && "the defended levels with their scores (shadow mode)",
    signals && switches.shadow && shadow && shadow.trades.length > 0 && "the shadow trades, hollow, labelled Shadow",
    switches.cases && cases.length > 0 && "your cases, a ★ at each tagged candle",
    switches.vpvr &&
      draws.swing &&
      profile?.found &&
      "the anchored volume profile at the right edge, its POC (red), VAH (pink) and VAL (orange) lines and its node band",
    switches.vpvr &&
      draws.day &&
      dayProfile?.found &&
      `the day's volume profile since 00:00 UTC${draws.swing ? ", gray, beside it" : " at the right edge"}, its POC, VAH and VAL lines dashed`,
    drawsBot &&
      switches.trades &&
      botLines(botOrders).length > 0 &&
      "the bot's own orders, read only and labelled BOT: stops red, targets green, resting entries blue, dashed",
        desk &&
      (manual?.orders.length ?? 0) > 0 &&
      "your manual orders: entries dashed blue with an X to cancel, stops red, targets green (drag a line to move it)",
  ].filter(Boolean);
  const legend = switches.vpvr && drawsProfile && draws.swing ? profileLegend(profile) : null;
  const legendDay = switches.vpvr && drawsProfile && draws.day ? dayLegend(dayProfile) : null;
  const label =
    `${name} chart, time in ${ZONE_LABEL}: candles` +
    (drawn.length ? `, ${drawn.join(", ")}` : "") +
    (panes
      ? `; panes: volume in BTC, RSI 14 with guides at 70, 50 and 30${drawsDelta(tf) ? ", delta in BTC" : ""}`
      : "");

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
        {review && (
          <span className="rounded-full border border-info/60 px-1.5 text-info" data-testid={`review-chip-${tf}`}>
            Review · replay
          </span>
        )}
        {late && sigmaShown && (
          <span className="text-sigma" data-testid={`late-sigma-${tf}`} title={lateNote(sigmaShown) ?? undefined}>
            σ · {late}
          </span>
        )}
        {last?.indicator && (
          // #416: each average wraps whole (a narrow chart puts the next one on a new line, never
          // its name apart from its value)
          <span className="flex flex-wrap gap-x-2">
            <span className="whitespace-nowrap text-ema9">EMA 9 {formatPrice(last.indicator.ema9)}</span>
            <span className="whitespace-nowrap text-sma20">SMA 20 {formatPrice(last.indicator.sma20)}</span>
            {sma200 && (
              <span className="whitespace-nowrap text-sma200" data-testid={`sma200-${tf}`}>
                {sma200}
              </span>
            )}
            <span className="whitespace-nowrap text-vwap">VWAP {formatPrice(last.indicator.vwap)}</span>
          </span>
        )}
        {switches.vpvr && drawsProfile && onProfileSpan && (
          <span className="flex items-center gap-1" role="group" aria-label="Volume profile" data-testid={`vp-span-${tf}`}>
            <span className="text-muted">VP:</span>
            {CHART_SPANS.map((span) => (
              <button
                key={span}
                type="button"
                aria-pressed={profileSpan === span}
                title={`Volume profile: ${SPAN_WORDS[span]}`}
                onClick={() => onProfileSpan(span)}
                className={`rounded-full border px-1.5 py-0 text-[12px] ${
                  profileSpan === span ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
                }`}
              >
                {SPAN_LABEL[span]}
              </button>
            ))}
          </span>
        )}
        {legend && profile && (
          <span className="text-profile" data-testid={`vpvr-${tf}`} title={profileTooltip(profile)}>
            {legend}
          </span>
        )}
        {legendDay && dayProfile && (
          <span className="text-muted" data-testid={`vpvr-day-${tf}`} title={profileTooltip(dayProfile)}>
            {legendDay}
          </span>
        )}
        {onWallSet && (
          <span className="flex items-center gap-1" role="group" aria-label="Walls" data-testid={`wall-set-${tf}`}>
            <span className="text-muted">Walls:</span>
            {WALL_SETS.map((set, i) => (
              <span key={set.id} className="flex items-center gap-1">
                {i > 0 && (
                  <span className="text-muted" aria-hidden="true">
                    ·
                  </span>
                )}
                <button
                  type="button"
                  aria-pressed={wallSet === set.id}
                  onClick={() => onWallSet(set.id)}
                  className={`rounded-full border px-1.5 py-0 text-[12px] ${
                    wallSet === set.id ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
                  }`}
                >
                  {set.label}
                </button>
              </span>
            ))}
          </span>
        )}
        {note && (
          <span
            className="rounded-full border border-shadow/60 px-1.5 text-shadow"
            data-testid={`wall-set-note-${tf}`}
            title="Shadow walls (#249): recorded beside today's walls to compare them. The bot trades today's walls only."
          >
            Shadow · not traded{hasWalls ? "" : " · none recorded in this window"}
          </span>
        )}
        {desk && deskSnap?.armed && (
          <span className="text-info" data-testid={`armed-${tf}`}>
            Click the chart to {deskSnap.armed === "buy" ? "buy" : "sell"} one slice · Esc disarms
          </span>
        )}
        {selected && (
          <span className="text-shadow" data-testid={`selected-${tf}`}>
            Selected: {selected.title} {levelPrice(selected.price)} · Esc clears
          </span>
        )}
        {pickedCandle && (
          <span className="flex items-center gap-1 text-case" data-testid={`picked-${tf}`}>
            Candle {candleTime(pickedCandle.start)}
            <button
              type="button"
              onClick={() => setPicked(null)}
              className="rounded-full px-1 text-muted"
              aria-label={`Clear the picked candle of ${candleTime(pickedCandle.start)}`}
            >
              ×
            </button>
          </span>
        )}
        <span className={grip ? "ml-auto flex items-center gap-1 self-start" : "ml-auto self-start"}>
          <button
            type="button"
            onClick={openForm}
            disabled={!target}
            className="rounded-full border border-case/50 px-2 py-0.5 text-[12px] text-text hover:bg-case/10 disabled:opacity-40"
            title={
              target
                ? `Tag the ${name} candle of ${candleTime(target.start)} as a case${pickedCandle ? "" : " (the last closed one: click a candle to pick another)"}`
                : undefined
            }
            data-testid={`take-${tf}`}
          >
            <span className="text-case" aria-hidden="true">
              ★{" "}
            </span>
            I&apos;d take this
            <span className="sr-only">
              {target ? `: the ${name} candle of ${candleTime(target.start)}` : ""}
            </span>
          </button>
          {grip}
        </span>
      </header>
      {draft && (
        <CaseDialog
          initial={draft}
          caseId={null}
          candles={candles}
          walls={levels.walls}
          writable={casesWritable}
          onClose={() => setDraft(null)}
          onSaved={(saved) => {
            setDraft(null);
            setPicked(null);
            onCaseSaved?.(saved);
          }}
        />
      )}
      <div className={`relative overflow-hidden rounded-[var(--radius-chart)] ${className}`}>
        <div ref={box} className="absolute inset-0" role="img" aria-label={label} />
        {clock && <CandleCountdown tf={tf} clock={clock} controller={controller} />}
        {!series.loaded && (
          <div className="absolute inset-0 grid place-items-center bg-chart/80 text-muted">
            Loading the {name} history…
          </div>
        )}
      </div>
      {footer}
    </section>
  );
}
