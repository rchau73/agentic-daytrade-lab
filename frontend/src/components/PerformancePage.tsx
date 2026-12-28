import { useCallback, useEffect, useState, type ReactNode } from "react";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";
import { PerformanceChart } from "../chart/PerformanceChart";
import {
  bucketWords,
  choiceFrom,
  choiceUrl,
  emptyState,
  fetchPerformance,
  lineStart,
  lineWindow,
  PERIOD_GROUPS,
  feesTile,
  periodTiles,
  progress,
  staleState,
  tradeFees,
  tradeLine,
  UNITS,
  type Progress,
  type Tile,
  type Tone,
} from "../lib/performance";
import { navigate } from "../lib/route";
import { reviewUrl } from "../lib/tradeReview";
import { clock, utcExact, ZONE_LABEL } from "../lib/time";
import { testPanel } from "../lib/tradingMode";
import type { PerformanceData, PerformancePeriod, PerformanceTest, PerformanceUnit } from "../schema";

/** The snapshots come once a minute: the page reads them again as often. */
export const REFRESH_MS = 60_000;
const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";
const TONE: Record<Tone, string> = {
  gain: "text-up-text",
  loss: "text-down-text",
  flat: "text-text",
  unknown: "text-text",
};

type Load =
  | { state: "loading" }
  | { state: "ready"; data: PerformanceData }
  | { state: "failed"; data: PerformanceData; failed: string; at: string }
  | { state: "error"; failed: string };

function usePerformance(period: PerformancePeriod, unit: PerformanceUnit) {
  const key = `${period}|${unit}`;
  const [result, setResult] = useState<{ key: string; load: Load }>({ key, load: { state: "loading" } });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    function read() {
      fetchPerformance(period, unit, abort.signal)
        .then((data) => setResult({ key, load: { state: "ready", data } }))
        .catch((error: unknown) => {
          if (abort.signal.aborted) return;
          const failed = error instanceof Error ? error.message : String(error);
          const at = new Date().toISOString();
          setResult((current) => {
            const had = current.key === key ? current.load : null;
            return {
              key,
              load:
                had !== null && (had.state === "ready" || had.state === "failed")
                  ? { state: "failed", data: had.data, failed, at }
                  : { state: "error", failed },
            };
          });
        })
        .finally(() => {
          if (!abort.signal.aborted) timer = window.setTimeout(read, REFRESH_MS);
        });
    }
    read();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [key, period, unit, attempt]);
  // another choice than the one read: keep showing the last one, greyed, until it comes
  const load: Load = result.key === key ? result.load : { state: "loading" };
  const previous = result.key !== key && (result.load.state === "ready" || result.load.state === "failed") ? result.load.data : null;
  return { load, previous, retry };
}

/** The Performance page (#155): the bot's accumulated P&L and its BTC balance over a period,
 * its closed trades, and the day and week against the books' limits. Read only. */
/** `today`: today's books and the manual position (#347), moved here from the Overview. */
export function PerformancePage({ search, today }: { search: string; today?: ReactNode }) {
  const { period, unit } = choiceFrom(search);
  const { load, previous, retry } = usePerformance(period, unit);
  const choose = (next: { period?: PerformancePeriod; unit?: PerformanceUnit }) =>
    navigate(choiceUrl(next.period ?? period, next.unit ?? unit), true);
  const data = load.state === "ready" || load.state === "failed" ? load.data : previous;
  const empty = data === null ? null : emptyState(data);
  const fees = data === null ? null : feesTile(data.tiles.fees_today);
  const stale = data === null ? null : staleState(data);
  const greyed = load.state !== "ready" || stale !== null;

  return (
    <main className="flex min-w-0 flex-col gap-2" aria-labelledby="performance-title" data-testid="performance-page">
      <header className={`${CARD} flex flex-wrap items-end gap-x-4 gap-y-2 px-3 py-2`}>
        <div className="mr-auto">
          <h1 id="performance-title" className="text-[15px] font-semibold">
            Performance · the bot&apos;s accumulated P&amp;L
          </h1>
          <p className="text-[12px] text-muted">
            The account&apos;s equity every minute (before that, the daily books), the BTC balance and the closed
            trades. Read only.
          </p>
        </div>
        <div role="group" aria-label="Period" className="flex flex-wrap items-center gap-1" data-testid="performance-periods">
          {PERIOD_GROUPS.map((group, g) => (
            <span key={g} className="flex gap-1">
              {g > 0 && (
                <span aria-hidden="true" className="px-0.5 text-muted">
                  ·
                </span>
              )}
              {group.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={p.id === period}
                  title={p.name}
                  onClick={() => choose({ period: p.id })}
                  data-testid={`period-${p.id}`}
                  className={`min-h-[32px] min-w-[40px] rounded-md border px-2 text-[13px] ${
                    p.id === period ? "border-info bg-info/15 font-semibold text-text" : "border-line text-muted hover:text-text"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </span>
          ))}
        </div>
        <div role="group" aria-label="Unit" className="flex gap-1" data-testid="performance-units">
          {UNITS.map((u) => (
            <button
              key={u.id}
              type="button"
              aria-pressed={u.id === unit}
              onClick={() => choose({ unit: u.id })}
              data-testid={`unit-${u.id}`}
              className={`min-h-[32px] rounded-full border px-3 text-[13px] ${
                u.id === unit ? "border-info bg-info/15 font-semibold text-text" : "border-line text-muted hover:text-text"
              }`}
            >
              {u.label}
            </button>
          ))}
        </div>
      </header>

      {today}

      {stale && (
        <div role="status" className={`${CARD} border-warn/60 bg-warn/10 px-3 py-2 text-warn`} data-testid="performance-stale">
          {stale}
        </div>
      )}

      {load.state === "failed" && (
        <div role="status" className={`${CARD} border-warn/60 bg-warn/10 px-3 py-2 text-warn`} data-testid="performance-failed">
          Could not refresh at {clock(load.at)} {ZONE_LABEL} ({load.failed}). Showing it as read at {clock(load.data.as_of)}{" "}
          {ZONE_LABEL}, greyed; retrying in {REFRESH_MS / 1000} s.{" "}
          <button type="button" className="underline" onClick={retry}>
            Retry now
          </button>
        </div>
      )}

      {load.state === "error" && (
        <div className={`${CARD} px-3 py-6 text-center`} role="alert" data-testid="performance-error">
          <p className="text-down-text">Could not read the performance: {load.failed}.</p>
          <p className="text-muted">
            Retrying in {REFRESH_MS / 1000} s.{" "}
            <button type="button" className="underline" onClick={retry}>
              Retry now
            </button>
          </p>
        </div>
      )}

      {load.state === "loading" && data === null && (
        <p className={`${CARD} px-3 py-6 text-center text-muted`} role="status" data-testid="performance-loading">
          Reading the equity snapshots and the books…
        </p>
      )}

      {data && (
        <div className={`flex min-w-0 flex-col gap-2 ${greyed ? "opacity-45" : ""}`} aria-busy={load.state === "loading"}>
          {load.state === "loading" && (
            <p className="sr-only" role="status">
              Loading the new period…
            </p>
          )}
          <p className="text-[12px] text-muted" data-testid="performance-counted-only">
            <strong className="font-semibold text-text">Counted only:</strong> the line, the tiles and the trades leave the test
            trades out (#227); they are in the Test panel below.
          </p>
          <section className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6" aria-label="Summary (counted only)" data-testid="performance-tiles">
            {periodTiles(data).map((tile) => (
              <TileCard key={tile.label} tile={tile} />
            ))}
            {fees && <TileCard tile={fees} testId="tile-fees-today" />}
            <ProgressCard p={progress(data.tiles.today, "day")} testId="tile-today" />
            <ProgressCard p={progress(data.tiles.week, "week")} testId="tile-week" />
          </section>

          <section className={`${CARD} flex min-w-0 flex-col p-2`} aria-labelledby="performance-chart-title">
            <header className="mb-1 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-[12px]">
              <h2 id="performance-chart-title" className="text-[13px] font-semibold">
                Accumulated P&amp;L in {unit === "btc" ? data.asset : "USD"}
              </h2>
              <span className="text-muted">{ZONE_LABEL}</span>
              <span className="text-muted" data-testid="performance-window">
                {lineWindow(data)}
              </span>
              {!empty && (
                <span className="text-muted" data-testid="performance-start">
                  {lineStart(data)} · {bucketWords(data.bucket_s)}
                </span>
              )}
              <span className="ml-auto flex gap-3 text-muted">
                <span>
                  <span aria-hidden="true" className="text-up-text">━</span>/<span aria-hidden="true" className="text-down-text">━</span> P&amp;L
                  above / below 0
                </span>
                <span>
                  <span aria-hidden="true" className="text-info">┄</span> {data.asset} balance (left scale)
                </span>
              </span>
            </header>
            {empty ? (
              <p className="px-3 py-10 text-center text-muted" data-testid="performance-empty">
                {empty}
              </p>
            ) : (
              <PerformanceChart data={data} className="h-[420px]" />
            )}
          </section>

          <TradesTable data={data} />

          {data.test && <TestPanel test={data.test} asset={data.asset} />}

          {data.missing.length > 0 && (
            <section className={`${CARD} px-3 py-2 text-[12px] text-muted`} aria-label="Not known" data-testid="performance-missing">
              <ul className="list-disc pl-4">
                {data.missing.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </section>
          )}
          <p className="text-[11px] text-muted" title={utcExact(data.as_of)}>
            Read at {clock(data.as_of)} {ZONE_LABEL}
            {data.last_snapshot && ` · last snapshot ${clock(data.last_snapshot)} ${ZONE_LABEL}`}
            {data.first_book && ` · books since ${data.first_book} (UTC)`}
          </p>
        </div>
      )}
    </main>
  );
}

function TileCard({ tile, testId }: { tile: Tile; testId?: string }) {
  return (
    <div className={`${CARD} px-3 py-2`} title={tile.title} data-testid={testId}>
      <h2 className="text-[11px] text-muted">{tile.label}</h2>
      <p className={`text-[20px] font-semibold ${TONE[tile.tone]}`}>{tile.value}</p>
      <p className="text-[12px] text-muted">{tile.detail}</p>
    </div>
  );
}

function ProgressCard({ p, testId }: { p: Progress; testId: string }) {
  return (
    <div className={`${CARD} px-3 py-2 ${p.warn ? "border-warn/60" : ""}`} data-testid={testId}>
      <h2 className="text-[11px] text-muted">{p.label}</h2>
      <p className={`text-[20px] font-semibold ${TONE[p.tone]}`}>{p.value}</p>
      <p className={`text-[12px] ${p.warn ? "text-warn" : "text-text"}`}>{p.state}</p>
      {p.distances && <p className="text-[12px] text-muted">{p.distances}</p>}
    </div>
  );
}

function TradesTable({ data }: { data: PerformanceData }) {
  if (data.trades.length === 0) {
    return (
      <p className={`${CARD} px-3 py-2 text-[12px] text-muted`} data-testid="performance-no-trades">
        No closed trade in this period.
      </p>
    );
  }
  return (
    <section className={`${CARD} overflow-x-auto`} aria-labelledby="performance-trades-title">
      <h2 id="performance-trades-title" className="px-3 pt-2 text-[13px] font-semibold">
        Closed trades (the chart&apos;s markers)
      </h2>
      <table className="w-full border-collapse text-left" data-testid="performance-trades">
        <thead>
          <tr className="border-b border-line text-[11px] text-muted">
            <th scope="col" className="px-3 py-1 font-normal">
              Trade
            </th>
            <th scope="col" className="px-3 py-1 font-normal">
              Closed, side and P&amp;L (net of fees)
            </th>
            <th scope="col" className="px-3 py-1 font-normal">
              Detail
            </th>
          </tr>
        </thead>
        <tbody>
          {data.trades.map((t) => (
            <tr key={t.trade_id} className="border-t border-line/60" title={`${utcExact(t.closed_at)} · ${tradeFees(t)}`}>
              <td className="whitespace-nowrap px-3 py-1">{t.trade_id}</td>
              <td className={`px-3 py-1 ${t.pnl_usd === null ? "" : t.pnl_usd < 0 ? "text-down-text" : t.pnl_usd > 0 ? "text-up-text" : ""}`}>
                {tradeLine(t, data.asset).replace(`Trade ${t.trade_id} · `, "")}
              </td>
              <td className="whitespace-nowrap px-3 py-1">
                <a
                  href={`/detail?date=${t.day}`}
                  className="text-info underline"
                  onClick={(event) => {
                    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                    event.preventDefault();
                    navigate(`/detail?date=${t.day}`);
                  }}
                >
                  Open {t.day} in Detail
                </a>
                {" · "}
                <a
                  href={reviewUrl({ trade: t.trade_id, day: t.day })}
                  className="text-info underline"
                  data-testid={`review-${t.trade_id}`}
                  onClick={(event) => {
                    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                    event.preventDefault();
                    navigate(reviewUrl({ trade: t.trade_id, day: t.day }));
                  }}
                >
                  See it on the charts
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** The Test panel (#227, PRD C12): the test trades, their P&L after fees, and the test limits
 * used. Apart from every counted figure on this page. */
function TestPanel({ test, asset }: { test: PerformanceTest; asset: string }) {
  const view = testPanel(test);
  return (
    <section
      className={`${CARD} border-2 border-dashed border-test/70 px-3 py-2`}
      aria-labelledby="performance-test-title"
      data-testid="performance-test"
    >
      <h2 id="performance-test-title" className="flex flex-wrap items-baseline gap-2 text-[13px] font-semibold">
        <span className="rounded-sm bg-test px-1.5 text-[11px] tracking-wide text-bg">TEST</span>
        Test trades · in no metric above
        <HelpLink to={helpLink("reviewing#test-panel")} name="Test trades" />
        {test.mode === "test" && <span className="text-[12px] font-normal text-test">the switch is on test now</span>}
      </h2>
      <dl className="mt-1 grid gap-x-4 gap-y-1 text-[12px] sm:grid-cols-2 xl:grid-cols-4">
        <div>
          <dt className="text-muted">Today (test trades, after fees)</dt>
          <dd className="font-semibold" data-testid="test-today">
            {view.today}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Test daily drawdown</dt>
          <dd data-testid="test-daily">{view.daily}</dd>
        </div>
        <div>
          <dt className="text-muted">This week (test trades)</dt>
          <dd className="font-semibold" data-testid="test-week">
            {view.week}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Test weekly drawdown</dt>
          <dd data-testid="test-weekly">{view.weekly}</dd>
        </div>
        <div>
          <dt className="text-muted">Closed in the period</dt>
          <dd data-testid="test-trades">{view.trades}</dd>
        </div>
        <div>
          <dt className="text-muted">Their P&amp;L, net · fees</dt>
          <dd data-testid="test-pnl">
            {view.pnl} · fees {view.fees}
          </dd>
        </div>
      </dl>
      {view.reached && (
        <p role="status" className="mt-1 text-[12px] font-semibold text-warn" data-testid="test-reached">
          ⚠ {view.reached}
        </p>
      )}
      {test.trades.length > 0 && (
        <ul className="mt-1 text-[12px]" data-testid="test-trade-list">
          {test.trades.map((t) => (
            <li key={t.trade_id} title={tradeFees(t)}>
              {tradeLine(t, asset)}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
