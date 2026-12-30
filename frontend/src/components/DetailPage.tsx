import { Fragment, useCallback, useEffect, useState } from "react";
import {
  dayWindow,
  emptyState,
  evidenceItems,
  fetchJournal,
  isDay,
  price,
  rowView,
  shiftDay,
  todayUtc,
  tradeView,
  type RowView,
  type TradeView,
} from "../lib/journal";
import { navigate } from "../lib/route";
import {
  directionName,
  directionRows,
  entryText,
  exitsText,
  fetchShadow,
  formatR,
  isDirection,
  liveText,
  resultTone,
  sigmaText,
  signalsSummary,
  verdictText,
  type DirectionRow,
} from "../lib/shadow";
import { formatPnlBtc } from "../lib/account";
import { clock, utcExact, ZONE_LABEL } from "../lib/time";
import type { JournalDay, JournalEventData, JournalTradeData, ShadowDay, ShadowDecisionData, ShadowTradeData } from "../schema";

/** Today's journal is read again this often; an earlier day only when asked. */
export const REFRESH_MS = 30_000;
const COLUMNS = 8;
const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";

const TONE: Record<RowView["tone"], string> = {
  signal: "text-info",
  entry: "text-entry",
  exit: "text-exit",
  stop: "text-stop",
  muted: "text-muted",
};
const PNL: Record<TradeView["tone"], string> = {
  gain: "text-up-text",
  loss: "text-down-text",
  flat: "text-text",
  open: "text-muted",
};

type Load =
  | { state: "loading" }
  | { state: "ready"; data: JournalDay; failed: null }
  | { state: "stale"; data: JournalDay; failed: string; at: string }
  | { state: "error"; failed: string };

/** Which trades the page lists (#179): the bot's (live), the shadow ones, or both. */
export type Source = "all" | "live" | "shadow";
const SOURCES: { id: Source; label: string }[] = [
  { id: "all", label: "All" },
  { id: "live", label: "Live" },
  { id: "shadow", label: "Shadow" },
];

/** The filter from the URL (`/detail?date=…&source=shadow`), else all. */
function sourceFrom(search: string): Source {
  const asked = new URLSearchParams(search).get("source");
  return asked === "live" || asked === "shadow" ? asked : "all";
}

/** The day's shadow trades (#179), read again every 30 s for today; null until read. */
function useShadowDay(day: string) {
  const [result, setResult] = useState<{ day: string; data: ShadowDay | null; failed: string | null }>({
    day,
    data: null,
    failed: null,
  });
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    function read() {
      fetchShadow(day, abort.signal)
        .then((data) => {
          setResult({ day, data, failed: null });
          if (day === todayUtc()) timer = window.setTimeout(read, REFRESH_MS);
        })
        .catch((error: unknown) => {
          if (abort.signal.aborted) return;
          const failed = error instanceof Error ? error.message : String(error);
          setResult((current) => ({ day, data: current.day === day ? current.data : null, failed }));
          timer = window.setTimeout(read, REFRESH_MS);
        });
    }
    read();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [day]);
  return result.day === day ? result : { day, data: null, failed: null };
}

/** The day from the URL (`/detail?date=2026-12-18`), else today (UTC). */
function dayFrom(search: string): string {
  const asked = new URLSearchParams(search).get("date");
  return asked !== null && isDay(asked) ? asked : todayUtc();
}

function useJournal(day: string) {
  const [result, setResult] = useState<{ day: string; load: Load }>({ day, load: { state: "loading" } });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    const again = () => {
      timer = window.setTimeout(read, REFRESH_MS);
    };
    function read() {
      fetchJournal(day, abort.signal)
        .then((data) => {
          setResult({ day, load: { state: "ready", data, failed: null } });
          if (day === todayUtc()) again(); // today grows; an earlier day is read once
        })
        .catch((error: unknown) => {
          if (abort.signal.aborted) return;
          const failed = error instanceof Error ? error.message : String(error);
          const at = new Date().toISOString();
          setResult((current) => {
            const had = current.day === day ? current.load : null;
            return {
              day,
              load:
                had !== null && (had.state === "ready" || had.state === "stale")
                  ? { state: "stale", data: had.data, failed, at }
                  : { state: "error", failed },
            };
          });
          again();
        });
    }
    read();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [day, attempt]);
  // another day than the one read: loading until it comes
  const load: Load = result.day === day ? result.load : { state: "loading" };
  return { load, retry };
}

/** The Detail page (#154): every decision of the bot's journal with its evidence, one row per
 * event, a trade as a group that expands, the evidence in a panel under its row. Read only:
 * nothing here can send an order. */
export function DetailPage({ search }: { search: string }) {
  const day = dayFrom(search);
  const source = sourceFrom(search);
  const { load, retry } = useJournal(day);
  const shadow = useShadowDay(day);
  const url = (d: string, s: Source) => `/detail?date=${d}${s === "all" ? "" : `&source=${s}`}`;
  const setDay = (next: string) => {
    if (isDay(next)) navigate(url(next, source), true);
  };
  const live = source !== "shadow";
  const data = load.state === "ready" || load.state === "stale" ? load.data : null;
  const empty = data === null ? null : emptyState(data);

  return (
    <main className="flex min-w-0 flex-col gap-2" aria-labelledby="detail-title">
      <header className={`${CARD} flex flex-wrap items-end gap-x-4 gap-y-2 px-3 py-2`}>
        <div className="mr-auto">
          <h1 id="detail-title" className="text-[15px] font-semibold">
            Detail · the bot&apos;s journal
          </h1>
          <p className="text-[12px] text-muted">
            Every decision with the evidence the bot had at that moment. Read only: nothing here sends an order.
          </p>
        </div>
        <div className="flex items-end gap-1">
          <button
            type="button"
            className="min-h-[32px] rounded-md border border-line px-2 text-muted hover:text-text"
            onClick={() => setDay(shiftDay(day, -1))}
            aria-label="The day before"
          >
            ◀
          </button>
          <label className="flex flex-col text-[11px] text-muted">
            Day (UTC)
            <input
              type="date"
              value={day}
              max={todayUtc()}
              onChange={(event) => setDay(event.target.value)}
              className="min-h-[32px] rounded-md border border-line bg-bg px-2 text-[13px] text-text [color-scheme:dark]"
              data-testid="detail-date"
            />
          </label>
          <button
            type="button"
            className="min-h-[32px] rounded-md border border-line px-2 text-muted hover:text-text disabled:opacity-40"
            onClick={() => setDay(shiftDay(day, 1))}
            disabled={day >= todayUtc()}
            aria-label="The day after"
          >
            ▶
          </button>
        </div>
        <div className="flex items-end gap-1" role="group" aria-label="Which trades">
          {SOURCES.map((s) => (
            <button
              key={s.id}
              type="button"
              aria-pressed={source === s.id}
              onClick={() => navigate(url(day, s.id), true)}
              className={`min-h-[32px] rounded-full border px-2.5 text-[12px] ${
                source === s.id ? "border-info/60 bg-info/15 font-semibold text-text" : "border-line text-muted"
              }`}
              data-testid={`detail-source-${s.id}`}
            >
              {s.label}
            </button>
          ))}
        </div>
        <p className="w-full text-[12px] text-muted" data-testid="detail-window">
          {dayWindow(day)} (00:00 to 24:00 UTC)
          {data && (
            <span title={utcExact(data.as_of)}>
              {" "}
              · read at {clock(data.as_of)} {ZONE_LABEL}
              {data.last_line && ` · last line ${clock(data.last_line)} ${ZONE_LABEL}`}
            </span>
          )}
        </p>
      </header>

      {live && load.state === "stale" && (
        <div role="status" className="rounded-[var(--radius-card)] border border-warn/60 bg-warn/10 px-3 py-2 text-warn" data-testid="detail-stale">
          Could not refresh the journal at {clock(load.at)} {ZONE_LABEL} ({load.failed}). Showing it as read at{" "}
          {clock(load.data.as_of)} {ZONE_LABEL}, greyed; retrying in {REFRESH_MS / 1000} s.{" "}
          <button type="button" className="underline" onClick={retry}>
            Retry now
          </button>
        </div>
      )}

      {live && load.state === "loading" && (
        <p className={`${CARD} px-3 py-6 text-center text-muted`} role="status" data-testid="detail-loading">
          Reading the bot&apos;s journal for {day} (UTC)…
        </p>
      )}

      {live && load.state === "error" && (
        <div className={`${CARD} px-3 py-6 text-center`} role="alert" data-testid="detail-error">
          <p className="text-down-text">Could not read the journal: {load.failed}.</p>
          <p className="text-muted">
            Retrying in {REFRESH_MS / 1000} s.{" "}
            <button type="button" className="underline" onClick={retry}>
              Retry now
            </button>
          </p>
        </div>
      )}

      {live && data && empty && (
        <p className={`${CARD} px-3 py-6 text-center text-muted`} data-testid="detail-empty">
          {empty}
        </p>
      )}

      {live && data && !empty && (
        <div className={`${CARD} overflow-x-auto ${load.state === "stale" ? "opacity-45" : ""}`}>
          <JournalTable data={data} />
        </div>
      )}

      {source !== "live" && <ShadowSection day={day} data={shadow.data} failed={shadow.failed} />}
    </main>
  );
}

function JournalTable({ data }: { data: JournalDay }) {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const toggle = (key: string) =>
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  return (
    <table className="w-full min-w-[960px] border-collapse text-left" data-testid="journal-table">
      <caption className="sr-only">The bot&apos;s journal of {data.day} (UTC), one row per event</caption>
      <thead>
        <tr className="border-b border-line text-[11px] text-muted">
          <th scope="col" className="px-2 py-1 font-normal">Time {ZONE_LABEL}</th>
          <th scope="col" className="px-2 py-1 font-normal">Event</th>
          <th scope="col" className="px-2 py-1 font-normal">Side</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Price</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">USD</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">BTC</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Stop</th>
          <th scope="col" className="px-2 py-1 font-normal">Rule and reason</th>
        </tr>
      </thead>
      {data.trades.map((trade) => (
        <TradeGroup
          key={trade.trade_id}
          trade={trade}
          expanded={open.has(trade.trade_id)}
          onToggle={() => toggle(trade.trade_id)}
          open={open}
          onEvidence={toggle}
        />
      ))}
      {data.test_trades.length > 0 && (
        <tbody data-testid="journal-test-heading">
          <tr className="border-t-2 border-dashed border-test/70">
            <th scope="colgroup" colSpan={COLUMNS} className="px-2 py-1.5 text-[12px] font-semibold">
              <span className="mr-2 rounded-sm bg-test px-1.5 text-[11px] tracking-wide text-bg">TEST</span>
              Test trades · real testnet orders, in no metric (#227)
            </th>
          </tr>
        </tbody>
      )}
      {data.test_trades.map((trade) => (
        <TradeGroup
          key={`test-${trade.trade_id}`}
          trade={trade}
          expanded={open.has(trade.trade_id)}
          onToggle={() => toggle(trade.trade_id)}
          open={open}
          onEvidence={toggle}
        />
      ))}
      {data.events.length > 0 && (
        <tbody data-testid="journal-loose">
          <tr className="border-t border-line">
            <th scope="colgroup" colSpan={COLUMNS} className="px-2 py-1.5 text-[12px] font-semibold text-muted">
              Outside a trade
            </th>
          </tr>
          {data.events.map((event, i) => (
            <EventRows key={`loose-${i}`} id={`loose-${i}`} event={event} open={open} onEvidence={toggle} />
          ))}
        </tbody>
      )}
    </table>
  );
}

function TradeGroup({
  trade,
  expanded,
  onToggle,
  open,
  onEvidence,
}: {
  trade: JournalTradeData;
  expanded: boolean;
  onToggle: () => void;
  open: ReadonlySet<string>;
  onEvidence: (key: string) => void;
}) {
  const view = tradeView(trade);
  const rows = `trade-${trade.trade_id}-rows`;
  return (
    <tbody data-testid={`trade-${trade.trade_id}`}>
      <tr className="border-t border-line bg-bg/40">
        <td colSpan={COLUMNS} className="p-0">
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={expanded}
            aria-controls={rows}
            className="flex w-full flex-wrap items-baseline gap-x-4 gap-y-0.5 px-2 py-2 text-left hover:bg-line/40"
            data-testid={`trade-${trade.trade_id}-toggle`}
          >
            <span aria-hidden="true" className="w-3 text-muted">
              {expanded ? "▾" : "▸"}
            </span>
            {trade.mode === "test" && (
              <span className="rounded-sm bg-test px-1.5 text-[11px] font-semibold tracking-wide text-bg" data-testid="trade-test">
                TEST
              </span>
            )}
            <span className="font-semibold">{view.title}</span>
            <span className={trade.side === "buy" ? "text-up-text" : "text-down-text"}>{view.side}</span>
            <span className="text-muted" title={view.decidedTitle}>
              decided {view.decided}
            </span>
            <span>
              <span className="text-muted">range</span> {view.range}
            </span>
            <span>
              <span className="text-muted">avg entry</span> <span data-testid="trade-average">{view.average}</span>
            </span>
            <span>
              <span className="text-muted">slices</span> {view.slices}
            </span>
            <span className={`font-semibold ${PNL[view.tone]}`} data-testid="trade-pnl" title={view.pnlTitle}>
              {view.pnlBtc} <span className="font-normal">({view.pnl} · {view.pnlB})</span>
            </span>
            <span>
              <span className="text-muted">duration</span> {view.duration}
            </span>
            <span className="text-muted">· {view.status}</span>
          </button>
        </td>
      </tr>
      {expanded &&
        trade.events.map((event, i) => (
          <EventRows
            key={i}
            id={`${trade.trade_id}-${i}`}
            event={event}
            open={open}
            onEvidence={onEvidence}
            rowsId={i === 0 ? rows : undefined}
          />
        ))}
    </tbody>
  );
}

function EventRows({
  id,
  event,
  open,
  onEvidence,
  rowsId,
}: {
  id: string;
  event: JournalEventData;
  open: ReadonlySet<string>;
  onEvidence: (key: string) => void;
  rowsId?: string;
}) {
  const view = rowView(event);
  const key = `evidence-${id}`;
  const shown = event.evidence !== null && open.has(key);
  return (
    <Fragment>
      <tr id={rowsId} className="border-t border-line/60 align-top" data-testid={`row-${event.label}`}>
        <td className="whitespace-nowrap px-2 py-1" title={view.timeTitle}>
          {view.time}
        </td>
        <td className={`whitespace-nowrap px-2 py-1 font-semibold ${TONE[view.tone]}`}>
          {event.evidence !== null ? (
            <button
              type="button"
              onClick={() => onEvidence(key)}
              aria-expanded={shown}
              aria-controls={key}
              className="inline-flex items-baseline gap-1 underline decoration-dotted underline-offset-2"
            >
              {view.label}
              <span className="text-[11px] font-normal text-muted">{shown ? "▾ evidence" : "▸ evidence"}</span>
            </button>
          ) : (
            view.label
          )}
        </td>
        <td className={`whitespace-nowrap px-2 py-1 ${event.side === "buy" ? "text-up-text" : event.side === "sell" ? "text-down-text" : "text-muted"}`}>
          {view.side}
        </td>
        <td className="whitespace-nowrap px-2 py-1 text-right">{view.price}</td>
        <td className="whitespace-nowrap px-2 py-1 text-right">{view.usd}</td>
        <td className="whitespace-nowrap px-2 py-1 text-right">{view.btc}</td>
        <td className="whitespace-nowrap px-2 py-1 text-right">{view.stop}</td>
        <td className="px-2 py-1 text-muted">{view.why}</td>
      </tr>
      {shown && event.evidence && (
        <tr id={key} data-testid={`evidence-${event.label}`}>
          <td colSpan={COLUMNS} className="px-2 pb-2">
            <dl className="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-x-4 gap-y-1 rounded-md border border-line bg-bg px-3 py-2">
              {evidenceItems(event.evidence).map((item) => (
                <div key={item.label} className="flex gap-2" title={item.title}>
                  <dt className="shrink-0 text-muted">{item.label}</dt>
                  <dd>{item.value}</dd>
                </div>
              ))}
            </dl>
          </td>
        </tr>
      )}
    </Fragment>
  );
}

/** The shadow trades of the day (#179): hypothetical, never an order, never in the P&L or the
 * Performance page. Each with its exits and its result in R and BTC, as the runner journaled it. */
function ShadowSection({ day, data, failed }: { day: string; data: ShadowDay | null; failed: string | null }) {
  return (
    <section className={`${CARD} overflow-x-auto border-dashed border-shadow/50`} aria-labelledby="shadow-title" data-testid="shadow-section">
      <header className="flex flex-wrap items-baseline gap-x-3 px-3 py-2">
        <h2 id="shadow-title" className="text-[14px] font-semibold text-shadow">
          Shadow trades · defended levels, sweeps and direction shadows
        </h2>
        <p className="text-[12px] text-muted">
          Hypothetical: the bot placed no order. Never counted in the P&amp;L or on Performance.
        </p>
        {data && (
          <p className="w-full text-[12px] text-muted" data-testid="shadow-summary">
            {signalsSummary(data)}
          </p>
        )}
      </header>
      {failed && (
        <p role="status" className="px-3 pb-2 text-warn" data-testid="shadow-error">
          Could not read the shadow trades ({failed}); retrying in {REFRESH_MS / 1000} s.
        </p>
      )}
      {!data && !failed && (
        <p role="status" className="px-3 pb-3 text-muted">
          Reading the shadow trades for {day} (UTC)…
        </p>
      )}
      {data && data.trades.length === 0 && (
        <p className="px-3 pb-3 text-muted" data-testid="shadow-empty">
          No shadow trade on {day} (UTC).
        </p>
      )}
      {data && data.trades.length > 0 && <ShadowTable trades={data.trades} />}
      {data && data.decisions.length > 0 && <DirectionTable rows={directionRows(data)} />}
    </section>
  );
}

/** One direction shadow's cell: its side and verdict, its reason on hover. */
function DirectionCell({ d, testid }: { d: ShadowDecisionData | null; testid: string }) {
  if (d === null) return <td className="px-2 py-1 text-muted">–</td>;
  const tone = d.side === "buy" ? "text-up-text" : d.side === "sell" ? "text-down-text" : "text-muted";
  return (
    <td className={`whitespace-nowrap px-2 py-1 ${tone}`} title={d.reason} data-testid={testid}>
      {verdictText(d)}
    </td>
  );
}

/** The direction shadows (PRD v3.48) beside each live 5-minute decision at a wall range: what
 * "σ defence" and "phase A" decided, the σ distance and the Wyckoff phase recorded, the regime. */
function DirectionTable({ rows }: { rows: DirectionRow[] }) {
  return (
    <div className="border-t border-dashed border-shadow/50" data-testid="direction-shadows">
      <h3 className="px-3 pt-2 text-[13px] font-semibold text-shadow">
        Direction shadows · σ defence and phase A, beside the live decision
      </h3>
      <p className="px-3 text-[12px] text-muted">
        Shadow: each simulates its own trade on today&apos;s rules and places no order. σ defence takes the
        wall&apos;s defence within one range width of ±1σ or ±2σ; phase A takes the live decision only in
        Wyckoff phase A.
      </p>
      <table className="w-full min-w-[960px] border-collapse text-left">
        <caption className="sr-only">Each 5-minute decision at a wall range: the live one and both shadows&apos;</caption>
        <thead>
          <tr className="border-b border-line text-[11px] text-muted">
            <th scope="col" className="px-2 py-1 font-normal">Close {ZONE_LABEL}</th>
            <th scope="col" className="px-2 py-1 font-normal">Live decision</th>
            <th scope="col" className="px-2 py-1 font-normal">Shadow σ defence</th>
            <th scope="col" className="px-2 py-1 font-normal">Shadow phase A</th>
            <th scope="col" className="px-2 py-1 font-normal">Nearest σ</th>
            <th scope="col" className="px-2 py-1 font-normal">Wyckoff</th>
            <th scope="col" className="px-2 py-1 font-normal">Gamma</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.time} className="border-t border-line/60 align-top" data-testid={`direction-${row.time}`}>
              <td className="whitespace-nowrap px-2 py-1" title={utcExact(row.time)}>
                {clock(row.time)}
              </td>
              <td className="px-2 py-1" title={row.live.live_reason}>
                {liveText(row.live)}
              </td>
              <DirectionCell d={row.sigma} testid="direction-sigma" />
              <DirectionCell d={row.phaseA} testid="direction-phase-a" />
              <td className="whitespace-nowrap px-2 py-1 text-muted" data-testid="direction-sigma-distance">
                {sigmaText(row.live)}
              </td>
              <td className="whitespace-nowrap px-2 py-1 text-muted">
                {row.live.wyckoff_phase ?? "–"}
                {row.live.wyckoff_event ? ` · ${row.live.wyckoff_event}` : ""}
              </td>
              <td className="whitespace-nowrap px-2 py-1 text-muted">{row.live.regime ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ShadowTable({ trades }: { trades: ShadowTradeData[] }) {
  return (
    <table className="w-full min-w-[960px] border-collapse text-left" data-testid="shadow-table">
      <caption className="sr-only">The day&apos;s shadow trades, hypothetical, one row per trade</caption>
      <thead>
        <tr className="border-b border-line text-[11px] text-muted">
          <th scope="col" className="px-2 py-1 font-normal">Entry {ZONE_LABEL}</th>
          <th scope="col" className="px-2 py-1 font-normal">Side</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Score</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Entry</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Stop</th>
          <th scope="col" className="px-2 py-1 font-normal">Exits</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Result R</th>
          <th scope="col" className="px-2 py-1 text-right font-normal">Result BTC</th>
          <th scope="col" className="px-2 py-1 font-normal">Status</th>
        </tr>
      </thead>
      <tbody>
        {trades.map((t) => {
          const tone = PNL[resultTone(t)];
          const closed = t.status === "closed";
          return (
            <tr key={t.id} className="border-t border-line/60 align-top" data-testid={`shadow-trade-${t.id}`} title={entryText(t)}>
              <td className="whitespace-nowrap px-2 py-1" title={utcExact(t.entry_time)}>
                {clock(t.entry_time)}
              </td>
              <td className={`whitespace-nowrap px-2 py-1 ${t.side === "buy" ? "text-up-text" : "text-down-text"}`}>
                Shadow {t.side === "buy" ? "▲ Long" : "▼ Short"}
                {t.setup === "sweep reclaim"
                  ? " · sweep"
                  : t.setup === "flow exit"
                    ? " · flow exits"
                    : t.setup === "edge first exit"
                      ? ` · edge first exit (live ${t.live_trade ?? "?"})`
                      : isDirection(t)
                        ? ` · ${directionName(t)}${t.sigma_band ? ` (${t.sigma_band}, ${t.regime ?? "?"} gamma)` : ""}`
                        : ""}
              </td>
              <td className="whitespace-nowrap px-2 py-1 text-right">{Math.round(t.score)}</td>
              <td className="whitespace-nowrap px-2 py-1 text-right">{price(t.entry)}</td>
              <td className="whitespace-nowrap px-2 py-1 text-right">{price(t.initial_stop)}</td>
              <td className="px-2 py-1 text-muted">{exitsText(t)}</td>
              <td className={`whitespace-nowrap px-2 py-1 text-right font-semibold ${tone}`} data-testid="shadow-r">
                {closed && t.result_r !== null ? formatR(t.result_r) : "–"}
              </td>
              <td className={`whitespace-nowrap px-2 py-1 text-right ${tone}`} data-testid="shadow-btc">
                {closed && t.result_btc !== null ? formatPnlBtc(t.result_btc, 6) : "–"}
              </td>
              <td className="whitespace-nowrap px-2 py-1 text-muted">{closed ? "closed" : "open"}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
