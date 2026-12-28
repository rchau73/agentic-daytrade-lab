import { useCallback, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { PriceChart } from "./chart/PriceChart";
import { FlowCard } from "./components/FlowCard";
import { MacroPanel } from "./components/MacroPanel";
import { DetailPage } from "./components/DetailPage";
import { HelpPage } from "./components/HelpPage";
import { MenuBar } from "./components/MenuBar";
import { PerformancePage } from "./components/PerformancePage";
import { ResearchPage } from "./components/ResearchPage";
import { SettingsPage } from "./components/SettingsPage";
import { BookColumn } from "./components/BookColumn";
import { LayersMenu } from "./components/LayersMenu";
import { LevelsBanner } from "./components/LevelsBanner";
import { ManualMenu } from "./components/ManualMenu";
import { PanelGrid } from "./components/PanelGrid";
import { PhoneSwitch } from "./components/PhoneSwitch";
import { ShadowLegend } from "./components/ShadowLegend";
import { ShadowStrip } from "./components/ShadowStrip";
import { StatusStrip } from "./components/StatusStrip";
import { AggressionMeter, FlowTape, TapeTable } from "./components/Tape";
import { bandLabel, bigChoice, loadFlowBand, saveFlowBand, type FlowBand } from "./lib/cockpitTape";
import { useEntryGate } from "./lib/entryGate";
import { StreamBanner } from "./components/StreamStatus";
import { TestModeBanner } from "./components/TestMode";
import { TodayBooks } from "./components/TodayBooks";
import { ManualPanels, ManualToasts } from "./components/Manual";
import { ManualDesk } from "./lib/manualDesk";
import { MarketConnection } from "./lib/connection";
import { loadFlowSettings, saveFlowSettings, type FlowSettings } from "./lib/flowSettings";
import { useMediaQuery, useNow } from "./lib/hooks";
import { applyPreset, type PresetId } from "./lib/layers";
import { MarketStore, TIMEFRAMES } from "./lib/market";
import { HELP_PATH, navigate, useLocation } from "./lib/route";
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
import { StampBar } from "./components/StampBar";
import { StampBar as StampBarStore } from "./lib/stampBar";
import { resetZoom, SAVE_DELAY_MS } from "./lib/zoom";
import { debouncedSave } from "./lib/debounce";
import {
  clearLayouts,
  LANE_WORDS_COLS,
  loadLayouts,
  saveLayouts,
  type Breakpoint,
  type Layout,
  type Layouts,
  type PanelId,
} from "./lib/layout";
import { streamView } from "./lib/status";
import { serverNowMs } from "./lib/countdown";
import type { CountdownClock } from "./components/CandleCountdown";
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
import type { AccountStore } from "./lib/account";
import { useAccount } from "./lib/useAccount";
import { type TradingModeState, useTradingMode } from "./lib/useTradingMode";
import { useCases, type CasesRead } from "./lib/useCases";
import { useFlow } from "./lib/useFlow";
import { useSeen, useShadow } from "./lib/useShadow";
import { useVolumeProfile } from "./lib/useVolumeProfile";
import { fetchDayProfile } from "./lib/domProfile";
import { loadChartSpan, saveChartSpan, type ChartSpan } from "./lib/profileSpan";
import { usePlaybackProfiles } from "./lib/usePlaybackProfiles";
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

/** The width's layout (#156): md 768–1279 px, xl 1280–1599 px, 3xl from 1600 px; null on a
 * phone. #347: under 1280 px the Cockpit's columns wrap. */
function useBreakpoint(): Breakpoint | null {
  const md = useMediaQuery("(min-width: 768px)");
  const xl = useMediaQuery("(min-width: 1280px)");
  const wide = useMediaQuery("(min-width: 1600px)");
  return wide ? "3xl" : xl ? "xl" : md ? "md" : null;
}

/** The Overview's panel layouts (#156), one per desktop width, saved on this device: #218, a
 * moment after the last move or resize (an arrow key held down writes once), and at once when
 * the page goes away. "Reset layout" puts back the Cockpit (#347) and resets every chart's zoom. */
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

/** #347: the manual position and its open orders, on the Performance page. */
function ManualPosition({ desk, store }: { desk: ManualDesk; store: MarketStore }) {
  const now = useNow();
  useSyncExternalStore(store.subscribe, () => store.statusRevision);
  const view = streamView(store.link, store.freshness, now);
  const streamLive = view.state !== "lost" && view.state !== "closed" && store.link.state === "open";
  return <ManualPanels desk={desk} store={store} streamLive={streamLive} />;
}

/** #372: the `?` key opens Help from any page, except while typing in a field or in a dialog. */
function useHelpKey() {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "?" || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))) return;
      if (target?.closest("dialog, [role='dialog'], [role='alertdialog']")) return;
      event.preventDefault();
      navigate(HELP_PATH);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/** The page (#154): the menu bar, then Overview, Detail, Performance, Research (#180), Settings (#166) or Help (#372) by the URL. The Overview
 * stays mounted while another page shows, hidden, so its charts (zoom, pan, switches) and its
 * streams are as the owner left them on return. The market and account streams and the manual
 * desk are the page's (#347): the Performance page shows today's books and the manual position. */
export function App() {
  const { route, search, path, hash } = useLocation();
  useHelpKey();
  const breakpoint = useBreakpoint();
  const { layouts, onLayout, reset } = useLayouts();
  const cases = useCases(); // #203: the ★ on the charts and the list on the Research page
  const tradingMode = useTradingMode(); // #227: the test-mode switch and its banner, every page
  const store = useMarket();
  const desk = useManualDesk(store);
  const account = useAccount();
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
          store={store}
          desk={desk}
          account={account}
          cases={cases}
          tradingMode={tradingMode}
          search={overviewSearch}
          visible={route === "overview"}
        />
      </div>
      {route === "detail" && <DetailPage search={search} />}
      {route === "performance" && (
        <PerformancePage search={search} today={<TodayBooks account={account} manual={<ManualPosition desk={desk} store={store} />} />} />
      )}
      {route === "research" && <ResearchPage search={search} cases={cases} />}
      {route === "settings" && <SettingsPage />}
      {route === "help" && <HelpPage path={path} hash={hash} />}
    </div>
  );
}

const HIGHER_TABS: readonly Timeframe[] = ["5m", "15m", "1h"];
const TAB_NAME: Record<string, string> = { "5m": "5 min", "15m": "15 min", "1h": "1 h" };

/** Today's live page (#347, design "Cockpit"): the status strip, then the panel grid (#156) with
 * the Cockpit as its default: the 5 min chart (15 min and 1 h as tabs), the 30 s chart and the
 * Flow card, the DOM, the two tapes, each moved and resized by the owner. Under 1280 px the
 * columns wrap; on a phone, stacked. */
function Overview({
  breakpoint,
  layout,
  onLayout,
  store,
  desk,
  account,
  cases,
  tradingMode,
  search,
  visible,
}: {
  breakpoint: Breakpoint | null;
  layout: Layout | null;
  onLayout: (layout: Layout, commit: boolean) => void;
  store: MarketStore;
  desk: ManualDesk;
  account: AccountStore;
  cases: CasesRead;
  tradingMode: TradingModeState;
  /** The Overview's query: `?trade=&date=` reviews a past trade (#321). */
  search: string;
  /** Whether the Overview shows (it stays mounted, hidden, under the other pages). */
  visible: boolean;
}) {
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
  const flowStore = useFlow();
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
  // #347: a preset of the Layers menu sets every layer at once
  const onPreset = useCallback((id: PresetId) => {
    const next = applyPreset(id);
    saveSwitches(window.localStorage, next);
    setSwitches(next);
  }, []);
  // #347: the 5 min chart's tabs, 15 min and 1 h
  const [higher, setHigher] = useState<Timeframe>("5m");
  // #249: the 5 min chart's "Walls" selector, remembered with the switches
  const [wallSet, setWallSet] = useState(() => loadWallSet(window.localStorage));
  const onWallSet = useCallback((set: WallSet) => {
    saveWallSet(window.localStorage, set);
    setWallSet(set);
  }, []);
  // #396: each chart's volume profile span (Swing, Day or Both), saved per chart
  const [chartSpans, setChartSpans] = useState<Partial<Record<Timeframe, ChartSpan>>>(() => ({
    "5m": loadChartSpan(window.localStorage, "5m"),
    "30s": loadChartSpan(window.localStorage, "30s"),
  }));
  const onChartSpan = useCallback((tf: Timeframe, span: ChartSpan) => {
    saveChartSpan(window.localStorage, tf, span);
    setChartSpans((current) => ({ ...current, [tf]: span }));
  }, []);
  const [filters, setFilters] = useState(() => loadFilters(window.localStorage));
  const onFilter = useCallback((id: TapeId, btc: number) => {
    setFilters((current) => {
      const next = { ...current, [id]: btc };
      saveFilters(window.localStorage, next);
      return next;
    });
  }, []);
  // #358: the flow tape's size band, held here so the phone's tab names it (#347)
  const [flowBand, setFlowBand] = useState(() => loadFlowBand(window.localStorage));
  const onFlowBand = useCallback((band: FlowBand) => {
    saveFlowBand(window.localStorage, band);
    setFlowBand(band);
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
  // #247, #257: the VPVR, one read for the 5 min and 30 s charts (PriceChart draws it on those only,
  // with the switch on); #390: and the DOM's left column, always, with the day's profile
  const profile = useVolumeProfile(true);
  const dayProfile = useVolumeProfile(true, fetchDayProfile);
  // #396: while a trade is played back, both profiles as of the playback time
  const playbackProfiles = usePlaybackProfiles(player);
  const phone = breakpoint === null;
  const caseList = useMemo(() => cases.list?.cases ?? [], [cases.list]);
  const stale = view.state === "lost" || view.state === "closed";
  const streamLive = !stale && store.link.state === "open";
  // #410: the charts' candle countdown: live on the server's clock (its last freshness, aged on
  // this page's monotonic clock), dimmed while the stream is stale; in a review, the playback time
  const hasServerClock = store.freshness !== null;
  const liveClock = useMemo<CountdownClock>(
    () => ({
      now: () => serverNowMs(store.freshness, performance.now()),
      stale: stale
        ? `the stream is ${view.state === "closed" ? "closed" : "lost"} (stale data)`
        : hasServerClock
          ? null
          : "waiting for the server's clock",
      kind: "server",
    }),
    [store, stale, view.state, hasServerClock],
  );
  const playbackClock = useMemo<CountdownClock>(
    () => ({
      now: () => (player ? player.state.t * 1000 : null),
      stale: player ? null : "loading the trade's review",
      kind: "playback",
    }),
    [player],
  );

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
        profile={playbackProfiles?.swing ?? null}
        dayProfile={playbackProfiles?.day ?? null}
        profileSpan={chartSpans[tf]}
        onProfileSpan={(span) => onChartSpan(tf, span)}
        wallSet={tf === "5m" ? wallSet : undefined}
        onWallSet={tf === "5m" ? onWallSet : undefined}
        streamLive={false}
        review={chartReview}
        clock={playbackClock}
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
      profile={switches.vpvr ? profile : null}
      dayProfile={switches.vpvr ? dayProfile : null}
      profileSpan={chartSpans[tf]}
      onProfileSpan={(span) => onChartSpan(tf, span)}
      wallSet={tf === "5m" ? wallSet : undefined}
      onWallSet={tf === "5m" ? onWallSet : undefined}
      desk={desk}
      streamLive={streamLive}
      clock={liveClock}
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
  const aggression = (
    <AggressionMeter
      store={panelStore}
      minBtc={aggressionMin(filters)}
      halfLife={flowSettings.halfLife}
      onHalfLife={(halfLife) => onFlowSetting({ halfLife })}
      aggregate={flowSettings.aggregate}
      onAggregate={(aggregate) => onFlowSetting({ aggregate })}
      notice={flowNotice("tape")}
      idle={idle}
    />
  );
  const gate = useEntryGate();
  // #371: the stamp bar, on the live Cockpit (a trade's review keeps L for its own label form)
  const reloadCases = cases.reload;
  const stampBar = useMemo(
    () => new StampBarStore(undefined, window.localStorage, null, reloadCases),
    [reloadCases],
  );
  useEffect(() => {
    const abort = new AbortController();
    void stampBar.loadCoverage(abort.signal);
    return () => abort.abort();
  }, [stampBar]);
  const liveCockpit = review.state === "none";
  const stampInputs = {
    flow: flowStore,
    market: store,
    view,
    minBtc: aggressionMin(filters),
    halfLife: flowSettings.halfLife,
    bigMin: filters.big,
    band: flowBand,
    gate,
  };
  const flowCard = (grip?: ReactNode) => (
    <FlowCard
      grip={grip}
      flow={panelStore}
      market={store}
      minBtc={aggressionMin(filters)}
      halfLife={flowSettings.halfLife}
      bigMin={filters.big}
      aggregate={flowSettings.aggregate}
      aggression={aggression}
      gate={gate}
    />
  );
  // #397: in the Cockpit's grid (`fill`) a tape is as tall as its panel; on the phone, `rows` tall
  const bigTape = (grip?: ReactNode, fill = false) => (
    <TapeTable
      grip={grip}
      fill={fill}
      store={panelStore}
      minBtc={bigChoice(filters.big)}
      testId="tape-big"
      rows={BIG_ROWS}
      aggregate={flowSettings.aggregate}
      onChange={(btc) => onFilter("big", btc)}
      shadow={replay ? null : tape}
      paused={livePause !== null}
      notice={flowNotice("tape")}
      idle={idle}
    />
  );
  const oneTape = (grip?: ReactNode, fill = false) => (
    <FlowTape
      grip={grip}
      fill={fill}
      band={flowBand}
      onBand={onFlowBand}
      store={panelStore}
      testId="tape-small"
      rows={SMALL_ROWS}
      shadow={replay ? null : tape}
      paused={livePause !== null}
      notice={flowNotice("tape")}
      idle={idle}
    />
  );
  // #347: on a narrow DOM panel the Shadow lane shows glyphs only, so it never outgrows its column
  const ladder = (depth: number, className?: string, grip?: ReactNode, narrow = false, instance = "panel") => (
    <BookColumn
      grip={grip}
      store={panelStore}
      depth={depth}
      autoCenter={flowSettings.autoCenter}
      onAutoCenter={(autoCenter) => onFlowSetting({ autoCenter })}
      returnS={flowSettings.returnS}
      onReturnS={(returnS) => onFlowSetting({ returnS })}
      className={className}
      lane={switches.shadow && !replay ? { day: shadow, seen } : null}
      compact={phone || narrow}
      paused={livePause !== null}
      onPause={replay ? undefined : onPause}
      selected={replay ? null : chosen}
      footer={replay ? null : shadowFooter(phone)}
      notice={flowNotice("dom")}
      idle={idle}
      market={replay ? null : store}
      memory={!replay}
      profile={replay ? (playbackProfiles?.swing ?? null) : profile}
      dayProfile={replay ? (playbackProfiles?.day ?? null) : dayProfile}
      instance={instance}
    />
  );
  // #347: "Manual ▾" on the 30 s chart, where an armed Buy or Sell is placed
  const manualMenu = <ManualMenu desk={desk} store={store} streamLive={streamLive} />;
  // #347: the 5 min chart's tabs: 15 min and 1 h show in its place (each keeps its own zoom)
  const tabs = (
    <span role="tablist" aria-label="Timeframe of the main chart" className="flex gap-1" data-testid="chart-tabs">
      {HIGHER_TABS.map((tf) => (
        <button
          key={tf}
          type="button"
          role="tab"
          aria-selected={higher === tf}
          tabIndex={higher === tf ? 0 : -1}
          onClick={() => setHigher(tf)}
          onKeyDown={(event) => {
            if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
            event.preventDefault();
            const at = HIGHER_TABS.indexOf(higher);
            const next = HIGHER_TABS[(at + (event.key === "ArrowRight" ? 1 : HIGHER_TABS.length - 1)) % HIGHER_TABS.length];
            if (!next) return;
            setHigher(next);
            // the tabs move to the chart now shown: keep the focus on the chosen one
            requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-testid="tab-${next}"]`)?.focus());
          }}
          className={`min-h-[28px] rounded-full border px-2.5 text-[12px] ${
            higher === tf ? "border-info bg-info/15 font-semibold text-text" : "border-line text-muted hover:text-text"
          }`}
          data-testid={`tab-${tf}`}
        >
          {TAB_NAME[tf]}
        </button>
      ))}
    </span>
  );
  /** A chart that fills its box on the grid: the box sets the height. */
  const filled = (tf: Timeframe, panes: boolean, box: string, header?: ReactNode, hidden = false) => (
    <div
      key={tf}
      className={`flex min-h-0 min-w-0 flex-col [&>section]:min-h-0 [&>section]:flex-1 ${box} ${hidden ? "hidden" : ""}`}
      data-testid={`box-${tf}`}
    >
      {chart(tf, panes, "min-h-0 flex-1", header)}
    </div>
  );
  /** One panel of the grid (#156) with its move handle; #347: the Cockpit's panels. */
  const panel = (id: PanelId, grip: ReactNode): ReactNode => {
    switch (id) {
      case "chart5m":
        // the 5 min chart with 15 min and 1 h as its tabs, each kept mounted (its own zoom)
        return HIGHER_TABS.map((tf) =>
          // #416: the 15 min and 1 h charts have the volume and RSI 14 panes too
          filled(tf, true, "min-h-0 flex-1", higher === tf ? <>{tabs}{grip}</> : undefined, higher !== tf),
        );
      case "chart30s":
        return chart("30s", true, "min-h-0 flex-1", <>{manualMenu}{grip}</>);
      case "flow":
        return flowCard(grip);
      case "big":
        return bigTape(grip, true);
      case "small":
        return oneTape(grip, true);
      case "macro":
        return <MacroPanel grip={grip} />;
      case "dom": {
        const cols = layout?.find((i) => i.id === "dom")?.w ?? LANE_WORDS_COLS;
        return ladder(20, undefined, grip, cols < LANE_WORDS_COLS);
      }
    }
  };
  const strip = (
    <StatusStrip
      asset={store.asset}
      view={view}
      account={account}
      market={store}
      desk={desk}
      mode={tradingMode}
      layers={(open, onOpen, onClose) => (
        <LayersMenu
          switches={switches}
          onToggle={onToggle}
          onPreset={onPreset}
          shadow={shadow}
          open={open}
          onOpen={onOpen}
          onClose={onClose}
        />
      )}
    />
  );

  return (
    <main className="flex min-w-0 flex-col gap-2">
      {strip}
      <ManualToasts desk={desk} />
      <StreamBanner view={view} />
      <LevelsBanner store={store} />
      <ReviewBanner review={review} labels={flowLabels} />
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
      {/* stale data looks stale: the grid greys out while the stream is lost (the Data chip says which feed) */}
      <div className={`min-w-0 ${stale ? "opacity-45" : ""}`} data-testid="below-top-bar">
        {phone || !layout ? (
          <div className="flex min-w-0 flex-col gap-2">
            {chart("5m", true, "h-[420px]")}
            {chart("30s", true, "h-[420px]", manualMenu)}
            {flowCard()}
            <PhoneSwitch
              labels={{ big: `≥ ${formatThreshold(bigChoice(filters.big))} BTC`, one: bandLabel(flowBand) }}
              panels={{
                big: bigTape(),
                one: oneTape(),
                book: ladder(14, undefined, undefined, false, "phone"),
                higher: (
                  <>
                    {chart("15m", true, "h-[360px]")}
                    {chart("1h", true, "h-[360px]")}
                  </>
                ),
              }}
            />
          </div>
        ) : (
          layout && <PanelGrid layout={layout} onChange={onLayout} render={panel} />
        )}
      </div>
      {liveCockpit && <StampBar bar={stampBar} inputs={stampInputs} active={visible} />}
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
