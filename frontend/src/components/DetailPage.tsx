import { Fragment, useCallback, useEffect, useState } from "react";
import {
  dayWindow,
  emptyState,
  evidenceItems,
  fetchJournal,
  isDay,
  rowView,
  shiftDay,
  todayUtc,
  tradeView,
  type RowView,
  type TradeView,
} from "../lib/journal";
import { navigate } from "../lib/route";
import { clock, utcExact, ZONE_LABEL } from "../lib/time";
import type { JournalDay, JournalEventData, JournalTradeData } from "../schema";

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
  const { load, retry } = useJournal(day);
  const setDay = (next: string) => {
    if (isDay(next)) navigate(`/detail?date=${next}`, true);
  };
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

      {load.state === "stale" && (
        <div role="status" className="rounded-[var(--radius-card)] border border-warn/60 bg-warn/10 px-3 py-2 text-warn" data-testid="detail-stale">
          Could not refresh the journal at {clock(load.at)} {ZONE_LABEL} ({load.failed}). Showing it as read at{" "}
          {clock(load.data.as_of)} {ZONE_LABEL}, greyed; retrying in {REFRESH_MS / 1000} s.{" "}
          <button type="button" className="underline" onClick={retry}>
            Retry now
          </button>
        </div>
      )}

      {load.state === "loading" && (
        <p className={`${CARD} px-3 py-6 text-center text-muted`} role="status" data-testid="detail-loading">
          Reading the bot&apos;s journal for {day} (UTC)…
        </p>
      )}

      {load.state === "error" && (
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

      {data && empty && (
        <p className={`${CARD} px-3 py-6 text-center text-muted`} data-testid="detail-empty">
          {empty}
        </p>
      )}

      {data && !empty && (
        <div className={`${CARD} overflow-x-auto ${load.state === "stale" ? "opacity-45" : ""}`}>
          <JournalTable data={data} />
        </div>
      )}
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
            <span className={`font-semibold ${PNL[view.tone]}`} data-testid="trade-pnl">
              {view.pnl} <span className="font-normal">({view.pnlBtc} · {view.pnlB})</span>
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
