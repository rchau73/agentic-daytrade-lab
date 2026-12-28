import { useCallback, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { PriceChart } from "./chart/PriceChart";
import { DayRangeCard } from "./components/DayRangeCard";
import { FlowStateChip } from "./components/FlowStateChip";
import { DetailPage } from "./components/DetailPage";
import { MenuBar } from "./components/MenuBar";
import { PerformancePage } from "./components/PerformancePage";
import { ResearchPage } from "./components/ResearchPage";
import { SettingsPage } from "./components/SettingsPage";
import { OpenTradeCard } from "./components/OpenTradeCard";
import { IndicatorSwitches } from "./components/IndicatorSwitches";
import { BookColumn } from "./components/BookColumn";
import { LevelsBanner } from "./components/LevelsBanner";
import { PanelGrid } from "./components/PanelGrid";
import { PhoneSwitch } from "./components/PhoneSwitch";
import { ShadowLegend } from "./components/ShadowLegend";
import { ShadowLevels } from "./components/ShadowLevels";
import { ShadowStrip } from "./components/ShadowStrip";
import { AggressionMeter, TapeTable } from "./components/Tape";
import { StreamBanner } from "./components/StreamStatus";
import { TestModeBanner } from "./components/TestMode";
import { TopBar } from "./components/TopBar";
import { AutoSwitch, ManualPanels, ManualToasts, ManualToolbar } from "./components/Manual";
import { ManualDesk } from "./lib/manualDesk";
import { MarketConnection } from "./lib/connection";
import { debouncedSave } from "./lib/debounce";
import { loadFlowSettings, saveFlowSettings, type FlowSettings } from "./lib/flowSettings";
import { useMediaQuery, useNow } from "./lib/hooks";
import { clearLayouts, loadLayouts, saveLayouts, type Breakpoint, type Layout, type Layouts, type PanelId } from "./lib/layout";
import { MarketStore, TIMEFRAMES } from "./lib/market";
import { navigate, useLocation } from "./lib/route";
import { useReview, type ReviewState } from "./lib/useReview";
import { REVIEW_TIMEFRAMES, reviewDetail, reviewTitle } from "./lib/tradeReview";
import type { ChartReview } from "./chart/PriceChart";
import { EventLog, FlowStrip, PlaybackControls } from "./components/ReviewPlayback";
import { LiveNotice, ReplayNotice } from "./components/ReplayNotice";
import { useReplayFlow } from "./lib/useReplayFlow";
import type { ReviewPlayer } from "./lib/reviewPlayer";
import { FlowLabelControl, FlowLabelLog, openLabel } from "./components/FlowLabels";
import { flowFlags, type FlowLabels } from "./lib/flowLabels";
import { useFlowLabels } from "./lib/useFlowLabels";
import { resetZoom, SAVE_DELAY_MS } from "./lib/zoom";
import { streamView } from "./lib/status";
import { BIG_ROWS, SMALL_ROWS } from "./lib/tape";
import {
  loadSwitches,
  loadWallSet,
  saveSwitches,
  saveWallSet,
  toggle,
  type SwitchId,
  type WallSet,
} from "./lib/switches";
import {
  aggressionMin,
  formatThreshold,
  loadFilters,
  saveFilters,
  type TapeId,
} from "./lib/tapeFilters";
import { useAccount } from "./lib/useAccount";
import { type TradingModeState, useTradingMode } from "./lib/useTradingMode";
import { useCases, type CasesRead } from "./lib/useCases";
import { useFlow } from "./lib/useFlow";
import { useSeen, useShadow } from "./lib/useShadow";
import { useVolumeProfile } from "./lib/useVolumeProfile";
import { queuedWhilePaused, STRIP_MAX, stripEntries, tapeShadow, type StripEntry } from "./lib/shadowMarks";
import { liveEntries, mergeEntries, withLiveTape } from "./lib/shadowLive";
import { clock, ZONE_LABEL } from "./lib/time";
import type { CandleHistory, Timeframe, WallsHistory } from "./schema";

const HISTORY_RETRY_MS = 3000;

/** The charts that draw the bot's signals, entries, exits and stop lines (#136): the 15 min and
 * 1 h charts keep candles, indicators, swings and levels only. */
const SIGNAL_TIMEFRAMES: readonly Timeframe[] = ["5m", "30s"];

async function loadHistory(store: MarketStore, tf: Timeframe): Promise<void> {
  const response = await fetch(`/api/candles?tf=${tf}`);
  if (!response.ok) throw new Error(`GET /api/candles?tf=${tf}: ${response.status}`);
  const history = (await response.json()) as CandleHistory;
  store.asset = history.asset;
  store.loadHistory(history);
}

async function loadWalls(store: MarketStore): Promise<void> {
  const response = await fetch("/api/walls");
  if (!response.ok) throw new Error(`GET /api/walls: ${response.status}`);
  store.loadWalls((await response.json()) as WallsHistory);
}

function socketUrl(): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/ws/market`;
}

/** The live connection and the history it reloads each time it comes back. */
function useMarket(): MarketStore {
  const store = useMemo(() => new MarketStore(), []);
  useEffect(() => {
    let alive = true;
    const reload = (tf: Timeframe) =>
      loadHistory(store, tf).catch((error: unknown) => {
        console.warn(error);
        if (alive) setTimeout(() => alive && void reload(tf), HISTORY_RETRY_MS);
      });
    const reloadWalls = () =>
      loadWalls(store).catch((error: unknown) => {
        console.warn(error);
        if (alive) setTimeout(() => alive && void reloadWalls(), HISTORY_RETRY_MS);
      });
    const connection = new MarketConnection(
      socketUrl(),
      (url) => new WebSocket(url),
      {
        onMessage: (message, receivedAt) => {
          store.asset = message.asset;
          store.apply(message, receivedAt);
        },
        onOpen: () => {
          store.setLink({ state: "open", attempt: 0, retryAt: null, lostAt: null, refused: null });
          for (const tf of TIMEFRAMES) void reload(tf);
          void reloadWalls();
        },
        onConnecting: (attempt) => {
          if (attempt === 0) store.setLink({ state: "connecting" });
        },
        onLost: (info) => store.setLink({ state: "lost", ...info }),
      },
      {
        now: () => performance.now(),
        setTimeout: (fn, ms) => window.setTimeout(fn, ms),
        clearTimeout: (id) => window.clearTimeout(id as number),
      },
    );
    connection.start();
    return () => {
      alive = false;
      connection.stop();
    };
  }, [store]);
  return store;
}

/** #270: the page's manual desk, fed each `manual_state` the market stream brings. */
function useManualDesk(store: MarketStore): ManualDesk {
  const desk = useMemo(() => new ManualDesk(), []);
  useEffect(() => {
    const sync = () => desk.sync(store.manual);
    sync();
    return store.subscribe(sync);
  }, [desk, store]);
  return desk;
}

/** The width's layout (#156): md 768–1199 px, xl 1200–1599 px, 3xl from 1600 px; null on a phone. */
function useBreakpoint(): Breakpoint | null {
  const md = useMediaQuery("(min-width: 768px)");
  const xl = useMediaQuery("(min-width: 1200px)");
  const wide = useMediaQuery("(min-width: 1600px)");
  return wide ? "3xl" : xl ? "xl" : md ? "md" : null;
}

/** The Overview's panel layouts (#156), one per desktop width, saved on this device: #218, a
 * moment after the last move or resize (an arrow key held down writes once), and at once when
 * the page goes away. "Reset layout" also resets every chart's zoom. */
function useLayouts() {
  const [layouts, setLayouts] = useState(() => loadLayouts(window.localStorage));
  const [saver] = useState(() =>
    debouncedSave((next: Layouts) => saveLayouts(window.localStorage, next), SAVE_DELAY_MS),
  );
  useEffect(() => {
    const flush = () => saver.flush();
    window.addEventListener("pagehide", flush);
    return () => {
      window.removeEventListener("pagehide", flush);
      saver.flush();
    };
  }, [saver]);
  const onLayout = useCallback(
    (bp: Breakpoint, layout: Layout, commit: boolean) => {
      setLayouts((current) => {
        const next = { ...current, [bp]: layout };
        if (commit) saver.save(next);
        return next;
      });
    },
    [saver],
  );
  const reset = useCallback(() => {
    saver.cancel();
    setLayouts(clearLayouts(window.localStorage));
    resetZoom(window.localStorage);
  }, [saver]);
  return { layouts, onLayout, reset };
}

/** The page (#154): the menu bar, then Overview, Detail, Performance, Research (#180) or Settings (#166) by the URL. The Overview
 * stays mounted while another page shows, hidden, so its charts (zoom, pan, switches), its
 * streams and its panel layout (#156) are as the owner left them on return. */
export function App() {
  const { route, search } = useLocation();
  const breakpoint = useBreakpoint();
  const { layouts, onLayout, reset } = useLayouts();
  const cases = useCases(); // #203: the ★ on the charts and the list on the Research page
  const tradingMode = useTradingMode(); // #227: the test-mode switch and its banner, every page
  // #321: the Overview's own query (a reviewed trade), kept while another page shows
  const [overviewSearch, setOverviewSearch] = useState(search);
  if (route === "overview" && search !== overviewSearch) setOverviewSearch(search);
  return (
    <div className="mx-auto flex min-h-screen flex-col gap-2 p-2">
      <MenuBar current={route} onResetLayout={route === "overview" && breakpoint ? reset : undefined} />
      <TestModeBanner mode={tradingMode} />
      <div hidden={route !== "overview"} data-testid="overview">
        <Overview
          breakpoint={breakpoint}
          layout={breakpoint ? layouts[breakpoint] : null}
          onLayout={(layout, commit) => breakpoint && onLayout(breakpoint, layout, commit)}
          cases={cases}
          tradingMode={tradingMode}
          search={overviewSearch}
          visible={route === "overview"}
        />
      </div>
      {route === "detail" && <DetailPage search={search} />}
      {route === "performance" && <PerformancePage search={search} />}
      {route === "research" && <ResearchPage search={search} cases={cases} />}
      {route === "settings" && <SettingsPage />}
    </div>
  );
}

/** Today's live page (handoff "Layout"): the top bar, then the charts, the flow panels and the
 * DOM, on a grid the owner arranges (#156); on a phone, stacked. */
function Overview({
  breakpoint,
  layout,
  onLayout,
  cases,
  tradingMode,
  search,
  visible,
}: {
  breakpoint: Breakpoint | null;
  layout: Layout | null;
  onLayout: (layout: Layout, commit: boolean) => void;
  cases: CasesRead;
  tradingMode: TradingModeState;
  /** The Overview's query: `?trade=&date=` reviews a past trade (#321). */
  search: string;
  /** Whether the Overview shows (it stays mounted, hidden, under the other pages). */
  visible: boolean;
}) {
  const store = useMarket();
  const review = useReview(search);
  const reviewing = review.state === "loading" || review.state === "ready" ? review : null;
  const player = review.state === "ready" ? review.player : null;
  // #322: the targets and close known at the playback time; changes only at the trade's events
  const marks = useSyncExternalStore(player?.subscribe ?? noSubscribe, () => player?.marks ?? null);
  // #326: the owner's flow labels of the reviewed trade, flags on both review charts
  const flowLabels = useFlowLabels(review);
  const labelSnap = useSyncExternalStore(flowLabels?.subscribe ?? noSubscribe, () => flowLabels?.snap ?? null);
  const savedLabels = labelSnap?.labels ?? null;
  const flags = useMemo(() => (savedLabels ? flowFlags(savedLabels) : []), [savedLabels]);
  const reviewFrom = review.state === "ready" ? review.data.window.from : null;
  const reviewTo = review.state === "ready" ? review.data.window.to : null;
  const chartReview = useMemo<ChartReview | null>(
    () =>
      reviewFrom !== null && reviewTo !== null && marks
        ? { from: reviewFrom, to: reviewTo, targets: marks.targets, closedAt: marks.closedAt, flags }
        : null,
    [reviewFrom, reviewTo, marks, flags],
  );
  usePlaybackKeys(visible ? player : null, flowLabels);
  useEffect(() => {
    if (!visible) player?.pause(); // another page shows: the playback waits
  }, [visible, player]);
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const desk = useManualDesk(store);
  const flowStore = useFlow();
  const accountStore = useAccount();
  const now = useNow();
  useSyncExternalStore(store.subscribe, () => store.statusRevision);
  const view = streamView(store.link, store.freshness, now);
  const [switches, setSwitches] = useState(() => loadSwitches(window.localStorage));
  const onToggle = useCallback((id: SwitchId) => {
    setSwitches((current) => {
      const next = toggle(current, id);
      saveSwitches(window.localStorage, next);
      return next;
    });
  }, []);
  // #249: the 5 min chart's "Walls" selector, remembered with the switches
  const [wallSet, setWallSet] = useState(() => loadWallSet(window.localStorage));
  const onWallSet = useCallback((set: WallSet) => {
    saveWallSet(window.localStorage, set);
    setWallSet(set);
  }, []);
  const [filters, setFilters] = useState(() => loadFilters(window.localStorage));
  const onFilter = useCallback((id: TapeId, btc: number) => {
    setFilters((current) => {
      const next = { ...current, [id]: btc };
      saveFilters(window.localStorage, next);
      return next;
    });
  }, []);
  const [flowSettings, setFlowSettings] = useState(() => loadFlowSettings(window.localStorage));
  const onFlowSetting = useCallback((change: Partial<FlowSettings>) => {
    setFlowSettings((current) => {
      const next = { ...current, ...change };
      saveFlowSettings(window.localStorage, next);
      return next;
    });
  }, []);
  const { day: shadow, failedAt: shadowFailedAt } = useShadow(switches.shadow);
  // #247, #257: the VPVR, one read for the 5 min and 30 s charts (PriceChart draws it on those only)
  const profile = useVolumeProfile(switches.vpvr);
  const phone = breakpoint === null;
  const caseList = useMemo(() => cases.list?.cases ?? [], [cases.list]);
  const stale = view.state === "lost" || view.state === "closed";
  const streamLive = !stale && store.link.state === "open";

  // #182: what the shadow sees on the DOM and the tapes, the event strip, its selection, the pause
  const seen = useSeen(shadow);
  // #201: the detector's live marks, from the flow stream's `shadow` message (about once a second)
  const live = useSyncExternalStore(flowStore.subscribe, () => flowStore.live);
  const entries = useMemo(
    () => mergeEntries(stripEntries(shadow), liveEntries(live), STRIP_MAX),
    [shadow, live],
  );
  const tape = useMemo(
    () => (switches.shadow ? withLiveTape(tapeShadow(shadow), live) : null),
    [shadow, live, switches.shadow],
  );
  const [selected, setSelected] = useState<StripEntry | null>(null);
  const chosen = switches.shadow ? selected : null;
  const onSelect = useCallback((entry: StripEntry) => setSelected((cur) => (cur?.id === entry.id ? null : entry)), []);
  useEffect(() => {
    if (!chosen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chosen]);
  const [pause, setPause] = useState<{ server: number; local: number; known: Set<string> } | null>(null);
  const onPause = () =>
    setPause((current) =>
      current
        ? null
        : { server: flowStore.serverNow || Date.now(), local: performance.now(), known: new Set(entries.map((e) => e.id)) },
    );
  const queued = useMemo(() => queuedWhilePaused(entries, pause?.known ?? null), [entries, pause]);
  const shadowFooter = (compact: boolean) =>
    switches.shadow ? (
      <>
        <ShadowLegend day={shadow} open={!compact} />
        <ShadowStrip
          day={shadow}
          entries={entries}
          selectedId={chosen?.id ?? null}
          onSelect={onSelect}
          queued={queued}
          paused={pause !== null}
          failedAt={shadowFailedAt}
          flowLost={stale}
          detectorOff={live.data?.enabled === false}
        />
      </>
    ) : null;

  // On the grid a chart fills its panel; on the phone it keeps the handoff's heights.
  const chart = (tf: Timeframe, panes: boolean, height: string, grip?: ReactNode) => {
    // #321: the 5 min and 30 s charts on the reviewed trade (#322: played back); the others stay live
    return reviewing !== null && (REVIEW_TIMEFRAMES as readonly Timeframe[]).includes(tf) ? (
      <PriceChart
        key={`review-${tf}`}
        store={reviewing.store}
        tf={tf}
        switches={switches}
        shadow={null}
        panes={panes}
        signals={SIGNAL_TIMEFRAMES.includes(tf)}
        className={height}
        grip={grip}
        cases={caseList}
        casesWritable={cases.list?.writable ?? true}
        onCaseSaved={cases.reload}
        profile={review.state === "ready" ? review.data.profile : null}
        wallSet={tf === "5m" ? wallSet : undefined}
        onWallSet={tf === "5m" ? onWallSet : undefined}
        streamLive={false}
        review={chartReview}
        footer={
          player ? (
            tf === "5m" ? (
              <>
                <EventLog player={player} reducedMotion={reducedMotion} />
                {flowLabels && <FlowLabelLog labels={flowLabels} player={player} />}
              </>
            ) : (
              <FlowStrip player={player} />
            )
          ) : undefined
        }
      />
    ) : (
    <PriceChart
      key={`live-${tf}`}
      store={store}
      tf={tf}
      switches={switches}
      shadow={shadow}
      panes={panes}
      signals={SIGNAL_TIMEFRAMES.includes(tf)}
      className={height}
      grip={grip}
      selected={tf === "30s" ? chosen : null}
      cases={caseList}
      casesWritable={cases.list?.writable ?? true}
      onCaseSaved={cases.reload}
      profile={profile}
      wallSet={tf === "5m" ? wallSet : undefined}
      onWallSet={tf === "5m" ? onWallSet : undefined}
      desk={desk}
      streamLive={streamLive}
    />
    );
  };
  // #330: while a trade is played back, the DOM, the tapes and the meter replay the recorded book
  // and trades at the playback time; before that (loading, or failed) they are live and say so
  const replay = useReplayFlow(player);
  const replayView = useSyncExternalStore(replay?.subscribe ?? noSubscribe, () => replay?.view ?? null);
  const panelStore = replayView?.store ?? flowStore;
  const flowNotice = (panel: "dom" | "tape") =>
    replay ? <ReplayNotice replay={replay} panel={panel} /> : review.state !== "none" ? <LiveNotice /> : undefined;
  const livePause = replay ? null : pause; // the live DOM's pause is not the playback's
  const idle = replayView ? (replayView.status === "loading" ? "Loading the recording…" : "Nothing to replay here.") : undefined;
  const manualPanels = (grip?: ReactNode) => <ManualPanels desk={desk} store={store} streamLive={streamLive} grip={grip} />;
  const aggression = (grip?: ReactNode) => (
    <AggressionMeter
      store={panelStore}
      minBtc={aggressionMin(filters)}
      halfLife={flowSettings.halfLife}
      onHalfLife={(halfLife) => onFlowSetting({ halfLife })}
      aggregate={flowSettings.aggregate}
      onAggregate={(aggregate) => onFlowSetting({ aggregate })}
      grip={grip}
      notice={flowNotice("tape")}
      idle={idle}
    />
  );
  const bigTape = (grip?: ReactNode) => (
    <TapeTable
      store={panelStore}
      minBtc={filters.big}
      name="Big players"
      testId="tape-big"
      rows={BIG_ROWS}
      aggregate={flowSettings.aggregate}
      onChange={(btc) => onFilter("big", btc)}
      grip={grip}
      shadow={replay ? null : tape}
      paused={livePause !== null}
      notice={flowNotice("tape")}
      idle={idle}
    />
  );
  const oneTape = (grip?: ReactNode) => (
    <TapeTable
      store={panelStore}
      minBtc={filters.small}
      name="Times & Trades"
      testId="tape-small"
      rows={SMALL_ROWS}
      aggregate={flowSettings.aggregate}
      onChange={(btc) => onFilter("small", btc)}
      grip={grip}
      shadow={replay ? null : tape}
      paused={livePause !== null}
      notice={flowNotice("tape")}
      idle={idle}
    />
  );
  const ladder = (depth: number, className?: string, grip?: ReactNode) => (
    <BookColumn
      store={panelStore}
      depth={depth}
      autoCenter={flowSettings.autoCenter}
      onAutoCenter={(autoCenter) => onFlowSetting({ autoCenter })}
      className={className}
      grip={grip}
      lane={switches.shadow && !replay ? { day: shadow, seen } : null}
      compact={phone}
      paused={livePause !== null}
      onPause={replay ? undefined : onPause}
      selected={replay ? null : chosen}
      footer={replay ? null : shadowFooter(phone)}
      notice={flowNotice("dom")}
      idle={idle}
      market={replay ? null : store}
      memory={!replay}
    />
  );
  const FILL = "min-h-0 flex-1";
  const panel = (id: PanelId, grip: ReactNode): ReactNode => {
    switch (id) {
      case "chart5m":
        return chart("5m", true, FILL, grip);
      case "chart30s":
        return chart("30s", true, FILL, grip);
      case "chart15m":
        return chart("15m", false, FILL, grip);
      case "chart1h":
        return chart("1h", false, FILL, grip);
      case "range":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto">
            <DayRangeCard store={store} grip={grip} />
            <OpenTradeCard store={store} />
            <FlowStateChip store={store} />
          </div>
        );
      case "aggression":
        return aggression(grip);
      case "big":
        return bigTape(grip);
      case "small":
        return oneTape(grip);
      case "dom":
        return ladder(20, undefined, grip);
      case "manual":
        return manualPanels(grip);
    }
  };

  return (
    <main className="flex min-w-0 flex-col gap-2">
      <TopBar
        asset={store.asset}
        view={view}
        account={accountStore}
        mode={tradingMode}
        auto={<AutoSwitch desk={desk} store={store} />}
      />
      <ManualToasts desk={desk} />
      <StreamBanner view={view} />
      <LevelsBanner store={store} />
      <ReviewBanner review={review} labels={flowLabels} />
      <div className={`flex min-w-0 flex-col gap-2 ${stale ? "opacity-45" : ""}`} data-testid="below-top-bar">
        <IndicatorSwitches switches={switches} onToggle={onToggle} />
        <ShadowLevels day={shadow} />
        <ManualToolbar desk={desk} store={store} streamLive={streamLive} />
        {pause && (
          <div
            role="status"
            className="flex flex-wrap items-center gap-2 rounded-[var(--radius-card)] border border-warn/60 bg-warn/10 px-3 py-1.5 text-[12px]"
            data-testid="paused-banner"
          >
            <span>
              <b>
                DOM and tape paused at {clock(new Date(pause.server))} {ZONE_LABEL}
              </b>{" "}
              ({Math.max(0, Math.round((now - pause.local) / 1000))} s ago). Nothing moves or fades until you resume; new
              detections queue in the strip: <b data-testid="paused-queued">{queued.size} new</b>.
            </span>
            <button
              type="button"
              onClick={onPause}
              className="rounded-full border border-warn/70 px-2 py-0.5 text-text"
              data-testid="paused-resume"
            >
              ▶ Resume
            </button>
          </div>
        )}
        {phone || !layout ? (
          <>
            {chart("5m", true, "h-[420px]")}
            {chart("30s", true, "h-[420px]")}
            {manualPanels()}
            {aggression()}
            <FlowStateChip store={store} />
            <PhoneSwitch
              labels={{ big: `≥ ${formatThreshold(filters.big)} BTC`, one: `≥ ${formatThreshold(filters.small)} BTC` }}
              panels={{
                big: bigTape(),
                one: oneTape(),
                book: ladder(14),
                higher: (
                  <>
                    {chart("15m", false, "h-[260px]")}
                    {chart("1h", false, "h-[260px]")}
                  </>
                ),
              }}
            />
          </>
        ) : (
          <PanelGrid layout={layout} onChange={onLayout} render={panel} />
        )}
      </div>
    </main>
  );
}

/** #321: "Reviewing trade 5994517 · 27/12 04:05 BRT · Back to live", while a trade is reviewed;
 * #322: with the playback's controls once it loaded. */
function ReviewBanner({ review, labels }: { review: ReviewState; labels: FlowLabels | null }) {
  if (review.state === "none") return null;
  const back = (
    <a
      href="/"
      className="rounded-full border border-info/70 px-2 py-0.5 text-text no-underline"
      data-testid="review-back"
      onClick={(event) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate("/");
      }}
    >
      Back to live
    </a>
  );
  const title =
    review.state === "ready" ? reviewTitle(review.data.review) : `Reviewing trade ${review.ref.trade}`;
  return (
    <div
      className={`flex flex-wrap items-center gap-2 rounded-[var(--radius-card)] border px-3 py-1.5 text-[12px] ${
        review.state === "error" ? "border-warn/60 bg-warn/10" : "border-info/60 bg-info/10"
      }`}
      data-testid="review-banner"
    >
      {/* the status apart from the controls: the playback's clock is never read out each frame */}
      <div role="status" className="flex flex-wrap items-center gap-2">
        <b data-testid="review-title">{title}</b>
        <span aria-hidden="true">·</span>
        {back}
        <span className="text-muted" data-testid="review-detail">
          {review.state === "ready" && reviewDetail(review.data)}
          {review.state === "loading" && "Loading the trade, its candles and its walls…"}
          {review.state === "error" && `Could not load it (${review.failed}); the charts stay live.`}
        </span>
      </div>
      {review.state === "ready" && <PlaybackControls player={review.player} />}
      {review.state === "ready" && labels && <FlowLabelControl labels={labels} player={review.player} />}
    </div>
  );
}

const noSubscribe = () => () => {};

/** #322: the playback's keys while a trade is reviewed and the Overview shows: Space plays or
 * pauses, ← / → step one 30 s candle, Shift+← / Shift+→ jump to the previous or next bot event;
 * #326: L pauses and labels the moment's flow. Keys typed in a field (or Space on a focused
 * button, which presses it) are left alone. */
function usePlaybackKeys(player: ReviewPlayer | null, labels: FlowLabels | null) {
  useEffect(() => {
    if (!player) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))) return;
      if (target?.closest("dialog")) return;
      if (event.key === " ") {
        if (target && ["BUTTON", "A"].includes(target.tagName)) return;
        event.preventDefault();
        player.toggle();
      } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        const direction = event.key === "ArrowLeft" ? -1 : 1;
        if (event.shiftKey) player.jump(direction);
        else player.step(direction);
      } else if ((event.key === "l" || event.key === "L") && labels && !event.shiftKey) {
        event.preventDefault();
        openLabel(labels, player);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [player, labels]);
}
