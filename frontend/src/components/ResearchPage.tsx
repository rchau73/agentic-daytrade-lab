import { useCallback, useEffect, useState, type MouseEvent } from "react";
import {
  changeRow,
  checkView,
  cell,
  COLUMNS,
  fetchReport,
  fetchReports,
  periodWords,
  PROPOSAL_NOTE,
  reportFrom,
  reportUrl,
  sections,
  toneOf,
  type CheckTone,
  type Tone,
} from "../lib/research";
import { navigate } from "../lib/route";
import { dayTime, utcExact, ZONE_LABEL } from "../lib/time";
import type { AnalystReport, AnalystReportList, AnalystTables, NarrativeCheck } from "../schema";
import type { CasesRead } from "../lib/useCases";
import { CasesList, CaseStudies } from "./CasesSection";
import { MarketsSection, WeekMarkets } from "./MarketsSection";

const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";
const CHECK_CLASS: Record<CheckTone, string> = {
  ok: "border-up/60 text-up-text",
  warn: "border-warn/60 bg-warn/10 text-warn",
  muted: "border-line text-muted",
};
const TONE: Record<Tone, string> = {
  gain: "text-up-text",
  loss: "text-down-text",
  flat: "text-text",
  unknown: "text-muted",
};

type Load<T> = { state: "loading" } | { state: "ready"; data: T } | { state: "error"; failed: string };

/** Reads once per key; "Try again" reads again. */
function useRead<T>(key: string, read: (signal: AbortSignal) => Promise<T>) {
  const [result, setResult] = useState<{ key: string; load: Load<T> }>({ key, load: { state: "loading" } });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => {
    const abort = new AbortController();
    read(abort.signal)
      .then((data) => setResult({ key, load: { state: "ready", data } }))
      .catch((error: unknown) => {
        if (abort.signal.aborted) return;
        setResult({ key, load: { state: "error", failed: error instanceof Error ? error.message : String(error) } });
      });
    return () => abort.abort();
    // `read` is the key's reader: the key says when it changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt]);
  return { load: result.key === key ? result.load : ({ state: "loading" } as Load<T>), retry };
}

function go(path: string) {
  return (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(path);
  };
}

/** The Research page (#180): the AI analyst's reports, each night's and each week's, on the
 * live and shadow trades. The statistics are computed in code; the narrative is a model's,
 * checked number by number; a proposal needs the owner's approval. Read only. */
export function ResearchPage({ search, cases }: { search: string; cases?: CasesRead }) {
  const id = reportFrom(search);
  return (
    <main className="flex min-w-0 flex-col gap-2" aria-labelledby="research-title" data-testid="research-page">
      <header className={`${CARD} px-3 py-2`}>
        <h1 id="research-title" className="text-[15px] font-semibold">
          Research · the analyst&apos;s reports
        </h1>
        <p className="text-[12px] text-muted">
          Each night (01:00–06:00 {ZONE_LABEL}) a report on the day&apos;s live and shadow trades, and the week&apos;s
          on Saturday night. The statistics are computed in code from the journal, the books and the studies; the
          narrative is a model&apos;s, and every number in it is checked against them. Read only: the analyst
          changes nothing in the bot.
        </p>
      </header>
      {id === null && <MarketsSection />}
      {id === null && cases && <CasesList list={cases.list} failed={cases.failed} onChanged={cases.reload} />}
      {id === null ? <ReportList /> : <ReportDetail id={id} />}
    </main>
  );
}

function Failed({ failed, retry, testId }: { failed: string; retry: () => void; testId: string }) {
  return (
    <div className={`${CARD} px-3 py-6 text-center`} role="alert" data-testid={testId}>
      <p>Could not read it: {failed}</p>
      <button type="button" onClick={retry} className="mt-2 min-h-[32px] rounded-full border border-line px-3 text-[13px]">
        Try again
      </button>
    </div>
  );
}

function Loading() {
  return (
    <p className={`${CARD} px-3 py-6 text-center text-muted`} role="status" data-testid="research-loading">
      Reading…
    </p>
  );
}

function ReportList() {
  const { load, retry } = useRead("list", fetchReports);
  if (load.state === "loading") return <Loading />;
  if (load.state === "error") return <Failed failed={load.failed} retry={retry} testId="research-error" />;
  return <ReportListView list={load.data} />;
}

function CheckBadge({ check }: { check: NarrativeCheck }) {
  const view = checkView(check);
  return (
    <span className={`inline-flex rounded-full border px-2 text-[12px] ${CHECK_CLASS[view.tone]}`} title={view.text}>
      {view.label}
    </span>
  );
}

/** The list of reports, newest first. */
export function ReportListView({ list }: { list: AnalystReportList }) {
  if (list.reports.length === 0) {
    return (
      <p className={`${CARD} px-3 py-6 text-center text-muted`} role="status" data-testid="research-empty">
        {list.found
          ? "No report yet."
          : "No reports yet: the analyst writes the first one tonight, between 01:00 and 06:00 BRT."}
      </p>
    );
  }
  return (
    <section className={`${CARD} overflow-x-auto`} aria-labelledby="research-list-title">
      <h2 id="research-list-title" className="px-3 pt-2 text-[13px] font-semibold">
        Reports
      </h2>
      <table className="w-full border-collapse text-left text-[13px]" data-testid="research-list">
        <thead className="text-[12px] text-muted">
          <tr>
            <th scope="col" className="px-3 py-1 font-normal">Report</th>
            <th scope="col" className="px-3 py-1 font-normal">Narrative</th>
            <th scope="col" className="px-3 py-1 text-right font-normal">Live trades</th>
            <th scope="col" className="px-3 py-1 text-right font-normal">Live exp. R</th>
            <th scope="col" className="px-3 py-1 text-right font-normal">Shadow trades</th>
            <th scope="col" className="px-3 py-1 text-right font-normal">Shadow exp. R</th>
            <th scope="col" className="px-3 py-1 text-right font-normal">Proposals</th>
          </tr>
        </thead>
        <tbody>
          {list.reports.map((r) => (
            <tr key={r.id} className="border-t border-line" data-testid={`research-row-${r.id}`}>
              <td className="px-3 py-1">
                <a href={reportUrl(r.id)} onClick={go(reportUrl(r.id))} className="text-info underline">
                  {periodWords(r.period, r.day)}
                </a>
              </td>
              <td className="px-3 py-1">
                <CheckBadge check={r.check} />
              </td>
              <td className="px-3 py-1 text-right tabular-nums">{r.live_trades}</td>
              <td className={`px-3 py-1 text-right tabular-nums ${TONE[toneOf(r.live_expectancy_r)]}`}>
                {cell(r.live_expectancy_r, "r")}
              </td>
              <td className="px-3 py-1 text-right tabular-nums">{r.shadow_trades}</td>
              <td className={`px-3 py-1 text-right tabular-nums ${TONE[toneOf(r.shadow_expectancy_r)]}`}>
                {cell(r.shadow_expectancy_r, "r")}
              </td>
              <td className="px-3 py-1 text-right tabular-nums">{r.proposals}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {list.unreadable.length > 0 && (
        <p className="px-3 py-2 text-[12px] text-warn">Could not read: {list.unreadable.join(", ")}</p>
      )}
    </section>
  );
}

function ReportDetail({ id }: { id: string }) {
  const { load, retry } = useRead(id, (signal) => fetchReport(id, signal));
  return (
    <>
      <p>
        <a href={reportUrl(null)} onClick={go(reportUrl(null))} className="text-[13px] text-info underline" data-testid="research-back">
          ← All reports
        </a>
      </p>
      {load.state === "loading" && <Loading />}
      {load.state === "error" && <Failed failed={load.failed} retry={retry} testId="research-error" />}
      {load.state === "ready" && <ReportView report={load.data} />}
    </>
  );
}

/** One report: the check, the narrative (only when it passed), then the statistics. */
export function ReportView({ report }: { report: AnalystReport }) {
  const stats = report.statistics;
  const narrative = report.narrative;
  const check = checkView(narrative.check, narrative);
  return (
    <article className="flex min-w-0 flex-col gap-2" aria-labelledby="research-report-title" data-testid="research-report">
      <header className={`${CARD} px-3 py-2`}>
        <h2 id="research-report-title" className="text-[14px] font-semibold">
          {periodWords(report.period, report.day)} · {stats.asset}
        </h2>
        <p className="text-[12px] text-muted" title={utcExact(report.generated_at)}>
          Written {dayTime(report.generated_at)} {ZONE_LABEL}. Against {stats.previous_first_day}
          {stats.previous_first_day === stats.previous_last_day ? "" : ` to ${stats.previous_last_day}`}.
        </p>
      </header>
      <div role="status" className={`${CARD} px-3 py-2 ${CHECK_CLASS[check.tone]}`} data-testid="research-check">
        <strong>{check.label}.</strong> {check.text}
      </div>
      {narrative.check === "passed" && (
        <section className={`${CARD} flex flex-col gap-2 px-3 py-2`} aria-label="Narrative" data-testid="research-narrative">
          <h3 className="text-[13px] font-semibold">What worked</h3>
          <Bullets items={narrative.worked} />
          <h3 className="text-[13px] font-semibold">What failed</h3>
          <Bullets items={narrative.failed} />
          <h3 className="text-[13px] font-semibold">Proposals</h3>
          {narrative.proposals.length === 0 && <p className="text-[13px] text-muted">None.</p>}
          {narrative.proposals.map((p, i) => (
            <div key={i} className="rounded-md border border-warn/60 px-3 py-2" data-testid="research-proposal">
              <p className="text-[12px] font-semibold uppercase tracking-wide text-warn">{PROPOSAL_NOTE}</p>
              <p className="text-[13px]">
                <strong>{p.parameter}</strong>: {p.change}
              </p>
              <p className="text-[12px] text-muted">Evidence: {p.evidence}</p>
            </div>
          ))}
        </section>
      )}
      <Tables tables={stats.live} title="Live trades" note="The bot's own trades; they count in the books." />
      <Tables
        tables={stats.shadow}
        title="Shadow trades"
        note="Hypothetical: a setup in shadow mode places no order and never counts in the books."
      />
      <section className={`${CARD} overflow-x-auto px-3 py-2`} aria-labelledby="research-changes-title">
        <h3 id="research-changes-title" className="text-[13px] font-semibold">
          Against the previous period
        </h3>
        <table className="w-full border-collapse text-left text-[13px]" data-testid="research-changes">
          <thead className="text-[12px] text-muted">
            <tr>
              <th scope="col" className="py-1 pr-3 font-normal">Source</th>
              <th scope="col" className="py-1 pr-3 font-normal">Figure</th>
              <th scope="col" className="py-1 pr-3 text-right font-normal">Now</th>
              <th scope="col" className="py-1 pr-3 text-right font-normal">Before</th>
              <th scope="col" className="py-1 text-right font-normal">Change</th>
            </tr>
          </thead>
          <tbody>
            {stats.changes.map((c) => {
              const row = changeRow(c);
              return (
                <tr key={`${c.source}-${c.metric}`} className="border-t border-line">
                  <td className="py-1 pr-3">{c.source}</td>
                  <td className="py-1 pr-3">{row.label}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{row.now}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">{row.before}</td>
                  <td className={`py-1 text-right tabular-nums ${TONE[toneOf(c.change)]}`}>{row.change}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
      <section className={`${CARD} px-3 py-2 text-[13px]`} aria-label="The books" data-testid="research-books">
        <strong>The books:</strong> {stats.books.days} day{stats.books.days === 1 ? "" : "s"} with a book, mean B{" "}
        {cell(stats.books.b_btc, "count")} BTC; the live result {cell(stats.books.live_pnl_btc, "btc")} BTC (
        {cell(stats.books.live_pnl_b_pct, "pct")} % of B). Shadow trades never count here.
      </section>
      <section className={`${CARD} px-3 py-2`} aria-labelledby="research-trades-title">
        <h3 id="research-trades-title" className="text-[13px] font-semibold">
          Trades and their journal lines
        </h3>
        {stats.trades.length === 0 ? (
          <p className="text-[13px] text-muted">No closed trade in the period.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-[13px]" data-testid="research-trades">
            {stats.trades.map((t) => (
              <li key={`${t.source}-${t.trade_id}`}>
                <details>
                  <summary className="cursor-pointer">
                    {t.source === "shadow" ? "Shadow " : ""}
                    {t.trade_id} · {t.setup} · {t.side === "buy" ? "▲ Long" : "▼ Short"} · {t.session} · {t.regime} ·{" "}
                    <span className={TONE[toneOf(t.pnl_btc)]}>
                      {cell(t.pnl_btc, "btc")} BTC, {cell(t.r, "r")} R
                    </span>{" "}
                    · exit {t.exit}
                  </summary>
                  <ul className="ml-4 font-mono text-[12px] text-muted">
                    {t.lines.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </details>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className={`${CARD} px-3 py-2 text-[13px]`} aria-labelledby="research-studies-title" data-testid="research-studies">
        <h3 id="research-studies-title" className="text-[13px] font-semibold">
          Studies
        </h3>
        {stats.studies.length === 0 && <p className="text-muted">No study summary yet (docs/research/&lt;name&gt;.json).</p>}
        {stats.studies.map((s) => (
          <div key={s.study} className="py-1">
            <p>
              <strong>{s.title}</strong> · {s.status}
              {s.updated ? ` · ${s.updated}` : ""} <span className="text-muted">({s.doc})</span>
            </p>
            {s.summary && <p className="text-muted">{s.summary}</p>}
            <ul className="ml-4 list-disc">
              {s.findings.map((f) => (
                <li key={f.name}>
                  {f.name}: {cell(f.value, "count")} {f.unit ?? ""}
                  {f.low !== null && f.high !== null ? ` [${f.low}, ${f.high}]` : ""}
                  {f.n !== null ? `, n = ${f.n}` : ""}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
      {report.markets && <WeekMarkets markets={report.markets} />}
      {report.cases && <CaseStudies cases={report.cases} />}
      {stats.missing.length > 0 && (
        <section className={`${CARD} px-3 py-2 text-[12px] text-muted`} aria-label="Not known" data-testid="research-missing">
          <Bullets items={stats.missing} />
        </section>
      )}
    </article>
  );
}

function Bullets({ items }: { items: string[] }) {
  if (items.length === 0) return <p className="text-[13px] text-muted">None.</p>;
  return (
    <ul className="ml-4 list-disc text-[13px]">
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  );
}

function Tables({ tables, title, note }: { tables: AnalystTables; title: string; note: string }) {
  const id = `research-table-${tables.source}`;
  return (
    <section className={`${CARD} overflow-x-auto px-3 py-2`} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} className="text-[13px] font-semibold">
        {title}
      </h3>
      <p className="text-[12px] text-muted">{note}</p>
      {tables.all.count === 0 ? (
        <p className="py-2 text-[13px] text-muted" data-testid={`${id}-empty`}>
          None in the period.
        </p>
      ) : (
        <table className="w-full border-collapse text-left text-[13px]" data-testid={id}>
          <thead className="text-[12px] text-muted">
            <tr>
              <th scope="col" className="py-1 pr-3 font-normal">By</th>
              <th scope="col" className="py-1 pr-3 font-normal">Key</th>
              {COLUMNS.map((c) => (
                <th key={c.field} scope="col" title={c.title} className="py-1 pr-3 text-right font-normal">
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sections(tables).flatMap((s) =>
              s.rows.map((g, i) => (
                <tr key={`${s.by}-${g.key}`} className="border-t border-line">
                  <th scope="row" className="py-1 pr-3 font-normal text-muted">
                    {i === 0 ? s.by : ""}
                  </th>
                  <td className="py-1 pr-3">{g.key}</td>
                  {COLUMNS.map((c) => (
                    <td key={c.field} className="py-1 pr-3 text-right tabular-nums">
                      {cell(g[c.field], c.kind)}
                    </td>
                  ))}
                </tr>
              )),
            )}
          </tbody>
        </table>
      )}
    </section>
  );
}
