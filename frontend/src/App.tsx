import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { PriceChart } from "./chart/PriceChart";
import { DayRangeCard } from "./components/DayRangeCard";
import { DetailPage } from "./components/DetailPage";
import { MenuBar } from "./components/MenuBar";
import { PerformancePage } from "./components/PerformancePage";
import { SettingsPage } from "./components/SettingsPage";
import { OpenTradeCard } from "./components/OpenTradeCard";
import { IndicatorSwitches } from "./components/IndicatorSwitches";
import { BookColumn } from "./components/BookColumn";
import { LevelsBanner } from "./components/LevelsBanner";
import { PhoneSwitch } from "./components/PhoneSwitch";
import { AggressionMeter, TapeTable } from "./components/Tape";
import { StreamBanner } from "./components/StreamStatus";
import { TopBar } from "./components/TopBar";
import { MarketConnection } from "./lib/connection";
import { loadFlowSettings, saveFlowSettings, type FlowSettings } from "./lib/flowSettings";
import { useMediaQuery, useNow } from "./lib/hooks";
import { MarketStore, TIMEFRAMES } from "./lib/market";
import { useLocation } from "./lib/route";
import { streamView } from "./lib/status";
import { BIG_ROWS, SMALL_ROWS } from "./lib/tape";
import { loadSwitches, saveSwitches, toggle, type SwitchId } from "./lib/switches";
import {
  aggressionMin,
  formatThreshold,
  loadFilters,
  saveFilters,
  type TapeId,
} from "./lib/tapeFilters";
import { useAccount } from "./lib/useAccount";
import { useFlow } from "./lib/useFlow";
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

/** The page (#154): the menu bar, then Overview, Detail, Performance or Settings (#166) by the URL. The Overview
 * stays mounted while another page shows, hidden, so its charts (zoom, pan, switches) and its
 * streams are as the owner left them on return. */
export function App() {
  const { route, search } = useLocation();
  return (
    <div className="mx-auto flex min-h-screen flex-col gap-2 p-2">
      <MenuBar current={route} />
      <div hidden={route !== "overview"} data-testid="overview">
        <Overview />
      </div>
      {route === "detail" && <DetailPage search={search} />}
      {route === "performance" && <PerformancePage search={search} />}
      {route === "settings" && <SettingsPage />}
    </div>
  );
}

/** Today's live page (handoff "Layout"): the top bar, the charts, the flow column and the DOM. */
function Overview() {
  const store = useMarket();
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
  const phone = !useMediaQuery("(min-width: 768px)");
  // The live tapes and the DOM are mounted once, where the width puts them (not hidden copies).
  const xl = useMediaQuery("(min-width: 1200px)");
  const wide = useMediaQuery("(min-width: 1600px)");
  const stale = view.state === "lost" || view.state === "closed";

  const chart = (tf: Timeframe, panes: boolean, height: string) => (
    <PriceChart
      store={store}
      tf={tf}
      switches={switches}
      panes={panes}
      signals={SIGNAL_TIMEFRAMES.includes(tf)}
      className={height}
    />
  );
  const higher = (
    <>
      {chart("15m", false, "h-[260px]")}
      {chart("1h", false, "h-[260px]")}
    </>
  );
  const aggression = (
    <AggressionMeter
      store={flowStore}
      minBtc={aggressionMin(filters)}
      halfLife={flowSettings.halfLife}
      onHalfLife={(halfLife) => onFlowSetting({ halfLife })}
      aggregate={flowSettings.aggregate}
      onAggregate={(aggregate) => onFlowSetting({ aggregate })}
    />
  );
  const bigTape = (
    <TapeTable
      store={flowStore}
      minBtc={filters.big}
      name="Big players"
      testId="tape-big"
      rows={BIG_ROWS}
      aggregate={flowSettings.aggregate}
      onChange={(btc) => onFilter("big", btc)}
    />
  );
  const oneTape = (
    <TapeTable
      store={flowStore}
      minBtc={filters.small}
      name="Times & Trades"
      testId="tape-small"
      rows={SMALL_ROWS}
      aggregate={flowSettings.aggregate}
      onChange={(btc) => onFilter("small", btc)}
    />
  );
  const ladder = (depth: number, className?: string) => (
    <BookColumn
      store={flowStore}
      depth={depth}
      autoCenter={flowSettings.autoCenter}
      onAutoCenter={(autoCenter) => onFlowSetting({ autoCenter })}
      className={className}
    />
  );
  const flow = (
    <>
      <DayRangeCard store={store} />
      <OpenTradeCard store={store} />
      {aggression}
      {bigTape}
      {oneTape}
    </>
  );
  const dom = ladder(20, "h-full");

  return (
    <div className="grid gap-2 xl:grid-cols-[minmax(0,1fr)_300px] 3xl:grid-cols-[minmax(0,1fr)_360px_300px]">
      <main className="flex min-w-0 flex-col gap-2">
        <TopBar asset={store.asset} view={view} account={accountStore} />
        <StreamBanner view={view} />
        <LevelsBanner store={store} />
        <div className={`flex min-w-0 flex-col gap-2 ${stale ? "opacity-45" : ""}`} data-testid="below-top-bar">
          <IndicatorSwitches switches={switches} onToggle={onToggle} />
          <div className="grid min-w-0 gap-2 md:grid-cols-2">
            {chart("5m", true, phone ? "h-[420px]" : "h-[480px]")}
            {chart("30s", true, phone ? "h-[420px]" : "h-[480px]")}
          </div>
          {phone ? (
            <>
              {aggression}
              <PhoneSwitch
                labels={{ big: `≥ ${formatThreshold(filters.big)} BTC`, one: `≥ ${formatThreshold(filters.small)} BTC` }}
                panels={{
                  big: bigTape,
                  one: oneTape,
                  book: ladder(14),
                  higher,
                }}
              />
            </>
          ) : (
            <>
              <div className="grid min-w-0 gap-2 md:grid-cols-2">{higher}</div>
              {/* under 1600 px the middle column drops under the charts */}
              {!wide && <div className="grid gap-2 md:grid-cols-2 3xl:hidden">{flow}</div>}
              {/* under 1200 px the DOM drops under everything */}
              {!xl && <div className="xl:hidden">{dom}</div>}
            </>
          )}
        </div>
      </main>
      {!phone && (
        <>
          {wide && <aside className={`hidden flex-col gap-2 3xl:flex ${stale ? "opacity-45" : ""}`}>{flow}</aside>}
          {xl && <aside className={`hidden xl:block ${stale ? "opacity-45" : ""}`}>{dom}</aside>}
        </>
      )}
    </div>
  );
}
