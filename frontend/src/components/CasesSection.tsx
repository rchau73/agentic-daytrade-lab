import { useState } from "react";
import type { AnalystCases, CaseData, CaseFeatures, CaseList, CaseResult, CaseStudy } from "../schema";
import { candleTime, deleteCase, draftOf, SIDE_WORDS, TF_NAME } from "../lib/cases";
import { cell, PROPOSAL_NOTE, toneOf, type Tone } from "../lib/research";
import { formatPrice } from "../chart/chartData";
import { dayTime, ZONE_LABEL } from "../lib/time";
import { CaseDialog } from "./CaseForm";

const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";
const TONE: Record<Tone, string> = {
  gain: "text-up-text",
  loss: "text-down-text",
  flat: "text-text",
  unknown: "text-muted",
};

function price(value: number | null): string {
  return value === null ? "–" : formatPrice(value);
}

/** The owner's cases (#203) on the Research page: each tagged candle with its plan and note,
 * to edit or delete. Tag new ones on the Overview's charts ("★ I'd take this"). */
export function CasesList({
  list,
  failed,
  onChanged,
}: {
  list: CaseList | null;
  failed: string | null;
  onChanged: () => void;
}) {
  const [editing, setEditing] = useState<CaseData | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const writable = list?.writable ?? false;
  const remove = (c: CaseData) => {
    setError(null);
    deleteCase(c.id)
      .then(() => {
        setConfirm(null);
        onChanged();
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  };
  return (
    <section className={`${CARD} overflow-x-auto px-3 py-2`} aria-labelledby="cases-title" data-testid="cases-list">
      <h2 id="cases-title" className="text-[13px] font-semibold">
        <span className="text-case" aria-hidden="true">
          ★{" "}
        </span>
        My cases
      </h2>
      <p className="text-[12px] text-muted">
        The candles you tagged &ldquo;I&apos;d take this&rdquo; on the charts. Kept on this machine only; the bot never
        reads them. Each night the analyst finds similar moments in history and replays your plan on them (in the
        report, under &ldquo;My cases studied&rdquo;).
      </p>
      {failed && list === null && (
        <p role="alert" className="py-2 text-[13px] text-warn">
          Could not read the cases: {failed}
        </p>
      )}
      {list?.problem && (
        <p role="alert" className="py-2 text-[13px] text-warn">
          {list.problem}
        </p>
      )}
      {list && !list.writable && !list.problem && (
        <p className="py-1 text-[12px] text-warn">The cases folder is read only here: the cases cannot be changed.</p>
      )}
      {error && (
        <p role="alert" className="py-1 text-[12px] text-down-text">
          {error}
        </p>
      )}
      {list && list.cases.length === 0 && !list.problem && (
        <p className="py-2 text-[13px] text-muted" data-testid="cases-empty">
          No case yet: on the Overview, click a candle on any chart, then &ldquo;★ I&apos;d take this&rdquo;.
        </p>
      )}
      {list && list.cases.length > 0 && (
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="text-[12px] text-muted">
            <tr>
              <th scope="col" className="py-1 pr-3 font-normal">
                Candle {ZONE_LABEL}
              </th>
              <th scope="col" className="py-1 pr-3 font-normal">Chart</th>
              <th scope="col" className="py-1 pr-3 font-normal">Side</th>
              <th scope="col" className="py-1 pr-3 text-right font-normal">Entry</th>
              <th scope="col" className="py-1 pr-3 text-right font-normal">Stop</th>
              <th scope="col" className="py-1 pr-3 text-right font-normal">Target</th>
              <th scope="col" className="py-1 pr-3 font-normal">Note</th>
              <th scope="col" className="py-1 font-normal">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {list.cases.map((c) => (
              <tr key={c.id} className="border-t border-line align-top" data-testid={`case-row-${c.id}`}>
                <td className="py-1 pr-3 tabular-nums">{dayTime(c.candle, true)}</td>
                <td className="py-1 pr-3">{TF_NAME[c.tf]}</td>
                <td className={`py-1 pr-3 ${c.side === "long" ? "text-up-text" : "text-down-text"}`}>{SIDE_WORDS[c.side]}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{price(c.entry)}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{price(c.stop)}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{price(c.target)}</td>
                <td className="max-w-[28rem] py-1 pr-3 whitespace-pre-wrap">{c.note || <span className="text-muted">–</span>}</td>
                <td className="py-1 whitespace-nowrap">
                  {confirm === c.id ? (
                    <span className="flex gap-1">
                      <button
                        type="button"
                        onClick={() => remove(c)}
                        className="rounded-full border border-down/70 px-2 text-down-text"
                        data-testid={`case-delete-yes-${c.id}`}
                      >
                        Delete it
                      </button>
                      <button type="button" onClick={() => setConfirm(null)} className="rounded-full border border-line px-2">
                        Keep
                      </button>
                    </span>
                  ) : (
                    <span className="flex gap-1">
                      <button
                        type="button"
                        disabled={!writable}
                        onClick={() => setEditing(c)}
                        className="rounded-full border border-line px-2 disabled:opacity-40"
                        aria-label={`Edit the case of ${candleTime(c.candle)}`}
                        data-testid={`case-edit-${c.id}`}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={!writable}
                        onClick={() => setConfirm(c.id)}
                        className="rounded-full border border-line px-2 disabled:opacity-40"
                        aria-label={`Delete the case of ${candleTime(c.candle)}`}
                        data-testid={`case-delete-${c.id}`}
                      >
                        Delete
                      </button>
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {editing && (
        <CaseDialog
          initial={draftOf(editing)}
          caseId={editing.id}
          writable={writable}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            onChanged();
          }}
        />
      )}
    </section>
  );
}

/** "−1.02 % from the open (−0.43 σ)". */
function extension(f: CaseFeatures): string {
  const pct = `${cell(f.from_open_pct, "r")} %`;
  return f.from_open_sigma === null ? pct : `${pct} (${cell(f.from_open_sigma, "r")} σ)`;
}

/** The case's features at its moment, as a definition list: each named, each with its value. */
export function FeatureList({ f }: { f: CaseFeatures }) {
  const sweep = f.sweep_kind
    ? `${f.sweep_kind} (${price(f.sweep_level)}) by ${f.sweep_depth_bp} bp, reclaimed ${
        f.reclaim_bars === 0 ? "on the bar" : `${f.reclaim_bars} bars ago`
      }`
    : "none";
  const rows: [string, string][] = [
    ["Moment", `${dayTime(f.moment, true)} ${ZONE_LABEL} · ${f.source}`],
    ["Price", `${price(f.price)} · open ${price(f.day_open)}`],
    ["From the open", extension(f)],
    ["Beyond ±1σ today", f.beyond_1sigma ?? "σ unknown"],
    ["Sweep (last 5 min)", sweep],
    [
      "Aggression (last 5 min)",
      f.buy_share_pct === null ? "no aggressor side" : `buy ${f.buy_share_pct} %, delta ${cell(f.delta_btc, "r")} BTC`,
    ],
    ["The candle's delta", f.candle_delta_btc === null ? "–" : `${cell(f.candle_delta_btc, "r")} BTC`],
    ["Volume vs the 2 h before", f.volume_ratio === null ? "–" : `× ${f.volume_ratio}`],
    ["Trend (5 min)", `${f.trend} · EMA 9 ${price(f.ema9)} · SMA 20 ${price(f.sma20)} · VWAP ${price(f.vwap)}`],
    ["Session (UTC)", f.session],
    ["Gamma regime", f.regime ?? "unknown"],
    ["Nearest walls", `${price(f.wall_below)} below · ${price(f.wall_above)} above`],
    ["DOM", f.dom ?? "not recorded"],
    ["The bot", f.bot],
  ];
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5 text-[13px]" data-testid="case-features">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-muted">{name}</dt>
          <dd className="tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function ResultsTable({ results, testId }: { results: readonly CaseResult[]; testId: string }) {
  return (
    <table className="w-full border-collapse text-left text-[13px]" data-testid={testId}>
      <thead className="text-[12px] text-muted">
        <tr>
          <th scope="col" className="py-1 pr-3 font-normal">Sample</th>
          <th scope="col" className="py-1 pr-3 text-right font-normal">n</th>
          <th scope="col" className="py-1 pr-3 text-right font-normal">Wins</th>
          <th scope="col" className="py-1 pr-3 text-right font-normal">Win %</th>
          <th scope="col" className="py-1 pr-3 text-right font-normal" title="The mean result in R, net of fees">
            Exp. R
          </th>
          <th scope="col" className="py-1 pr-3 text-right font-normal" title="The mean result in R before fees">
            Gross R
          </th>
          <th scope="col" className="py-1 pr-3 text-right font-normal" title="What the fees cost, in R">
            Fees R
          </th>
          <th scope="col" className="py-1 text-right font-normal">Total R</th>
        </tr>
      </thead>
      <tbody>
        {results.map((r) => (
          <tr key={r.key} className="border-t border-line">
            <th scope="row" className="py-1 pr-3 font-normal">{r.key}</th>
            <td className="py-1 pr-3 text-right tabular-nums">{r.count}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{r.wins}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{cell(r.win_rate_pct, "pct")}</td>
            <td className={`py-1 pr-3 text-right tabular-nums ${TONE[toneOf(r.expectancy_r)]}`}>
              {cell(r.expectancy_r, "r")}
            </td>
            <td className="py-1 pr-3 text-right tabular-nums">{cell(r.gross_r, "r")}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{cell(r.fees_r === null ? null : -r.fees_r, "r")}</td>
            <td className={`py-1 text-right tabular-nums ${TONE[toneOf(r.total_r)]}`}>{cell(r.total_r, "r")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Study({ study }: { study: CaseStudy }) {
  const c = study.case;
  const plan = study.plan;
  return (
    <article className="border-t border-line py-2" data-testid={`case-study-${c.id}`} aria-labelledby={`study-${c.id}`}>
      <h4 id={`study-${c.id}`} className="text-[13px] font-semibold">
        <span className="text-case" aria-hidden="true">
          ★{" "}
        </span>
        {SIDE_WORDS[c.side]} · the {TF_NAME[c.tf]} candle of {candleTime(c.candle)}
      </h4>
      {c.note && <p className="text-[13px] italic">&ldquo;{c.note}&rdquo;</p>}
      {study.features && <FeatureList f={study.features} />}
      {study.pattern && (
        <p className="mt-1 text-[13px]">
          <span className="text-muted">Pattern:</span> {study.pattern}
        </p>
      )}
      {plan && (
        <p className="text-[13px]">
          <span className="text-muted">Plan replayed:</span> {SIDE_WORDS[plan.side]} from {price(plan.entry)}, stop{" "}
          {plan.stop_bp} bp{plan.stop_bp !== plan.stop_bp_case ? ` (yours ${plan.stop_bp_case} bp)` : ""}, target{" "}
          {plan.target_r} R; taker fees on every fill.
          {plan.notes.length > 0 && <span className="text-muted"> {plan.notes.join("; ")}.</span>}
        </p>
      )}
      <p className="mt-1 text-[13px]" data-testid="case-moments-count">
        <strong>{study.moments.length}</strong> similar moment{study.moments.length === 1 ? "" : "s"}, of{" "}
        {study.candidates.toLocaleString("en-US")} that share the pattern.
      </p>
      {study.results.length > 0 && <ResultsTable results={study.results} testId="case-results" />}
      {study.moments.length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer text-[13px]">The {study.moments.length} moments and their results</summary>
          <table className="w-full border-collapse text-left text-[12px]" data-testid="case-moments">
            <thead className="text-muted">
              <tr>
                <th scope="col" className="py-1 pr-3 font-normal">Moment {ZONE_LABEL}</th>
                <th scope="col" className="py-1 pr-3 font-normal">Source</th>
                <th scope="col" className="py-1 pr-3 text-right font-normal">Distance</th>
                <th scope="col" className="py-1 pr-3 text-right font-normal">From open</th>
                <th scope="col" className="py-1 pr-3 text-right font-normal">Sweep bp</th>
                <th scope="col" className="py-1 pr-3 font-normal">Session · trend</th>
                <th scope="col" className="py-1 pr-3 text-right font-normal">R</th>
                <th scope="col" className="py-1 font-normal">Exit · sample</th>
              </tr>
            </thead>
            <tbody>
              {study.moments.map((m) => (
                <tr key={`${m.source}-${m.time}`} className="border-t border-line">
                  <td className="py-0.5 pr-3 tabular-nums">{dayTime(m.time, true)}</td>
                  <td className="py-0.5 pr-3">{m.source}</td>
                  <td className="py-0.5 pr-3 text-right tabular-nums">{m.distance}</td>
                  <td className="py-0.5 pr-3 text-right tabular-nums">
                    {cell(m.from_open_pct, "r")} %{m.from_open_sigma !== null ? ` (${cell(m.from_open_sigma, "r")} σ)` : ""}
                  </td>
                  <td className="py-0.5 pr-3 text-right tabular-nums">{m.sweep_depth_bp ?? "–"}</td>
                  <td className="py-0.5 pr-3">
                    {m.session} · {m.trend}
                  </td>
                  <td className={`py-0.5 pr-3 text-right tabular-nums ${TONE[toneOf(m.r)]}`}>{cell(m.r, "r")}</td>
                  <td className="py-0.5">
                    {m.exit ?? "not entered"} · {m.sample}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {study.missing.length > 0 && (
        <ul className="ml-4 list-disc text-[12px] text-muted">
          {study.missing.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
    </article>
  );
}

/** A report's "My cases studied" (#203): how moments are matched, each case's study, and the
 * shadow hypotheses (proposals only). Computed in code: no model wrote any of it. */
export function CaseStudies({ cases }: { cases: AnalystCases }) {
  return (
    <section className={`${CARD} px-3 py-2`} aria-labelledby="case-studies-title" data-testid="case-studies">
      <h3 id="case-studies-title" className="text-[13px] font-semibold">
        My cases studied
      </h3>
      <details className="text-[12px] text-muted">
        <summary className="cursor-pointer">How similar moments are found</summary>
        <p>{cases.method}</p>
        <p>History: {cases.pools.length ? cases.pools.join("; ") : "none"}.</p>
      </details>
      {cases.studies.map((s) => (
        <Study key={s.case.id} study={s} />
      ))}
      <h4 className="mt-2 text-[13px] font-semibold">Shadow hypotheses</h4>
      {cases.hypotheses.length === 0 ? (
        <p className="text-[13px] text-muted" data-testid="case-hypotheses-none">
          None yet: a pattern becomes one when {cases.min_cases} of your cases share it.
        </p>
      ) : (
        cases.hypotheses.map((h) => (
          <div key={h.pattern} className="mt-1 rounded-md border border-warn/60 px-3 py-2" data-testid="case-hypothesis">
            <p className="text-[12px] font-semibold uppercase tracking-wide text-warn">{PROPOSAL_NOTE}</p>
            <p className="text-[13px]">
              <strong>{h.pattern}</strong>: {h.proposal}
            </p>
            <p className="text-[12px] text-muted">
              {h.cases.length} cases; their similar moments: n = {h.result.count}, win {cell(h.result.win_rate_pct, "pct")} %,
              expectancy {cell(h.result.expectancy_r, "r")} R net of fees.
            </p>
          </div>
        ))
      )}
      {cases.missing.length > 0 && (
        <ul className="ml-4 list-disc text-[12px] text-muted">
          {cases.missing.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
