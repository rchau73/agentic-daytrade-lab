import { useEffect, useState } from "react";
import type { AnalystMarkets, MarketData, MarketSeries } from "../schema";
import { CorrelationChart, CORR_COLORS } from "../chart/CorrelationChart";
import { ageLine, corr, fetchMarkets, flagWords, pct, regimeLine } from "../lib/markets";

const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";

/** "BTC and markets" (#217) on the Research page: read once when the page opens. */
export function MarketsSection() {
  const [state, setState] = useState<{ data: MarketData | null; failed: string | null }>({ data: null, failed: null });
  useEffect(() => {
    const abort = new AbortController();
    fetchMarkets(abort.signal)
      .then((data) => setState({ data, failed: null }))
      .catch((error: unknown) => {
        if (!abort.signal.aborted) setState({ data: null, failed: error instanceof Error ? error.message : String(error) });
      });
    return () => abort.abort();
  }, []);
  if (state.failed !== null) {
    return (
      <p className={`${CARD} px-3 py-2 text-[13px] text-muted`} role="status" data-testid="markets-error">
        BTC and markets: could not read it ({state.failed}).
      </p>
    );
  }
  if (state.data === null) return null;
  return <MarketsView data={state.data} />;
}

function Legend() {
  return (
    <p className="flex flex-wrap gap-3 text-[12px] text-muted" data-testid="markets-legend">
      <span className="inline-flex items-center gap-1">
        <span aria-hidden className="inline-block h-[2px] w-4" style={{ background: CORR_COLORS.c30 }} />
        30 days (solid)
      </span>
      <span className="inline-flex items-center gap-1">
        <span aria-hidden className="inline-block w-4 border-t-2 border-dashed" style={{ borderColor: CORR_COLORS.c90 }} />
        90 days (dashed)
      </span>
      <span>Dotted lines at ±0.5: the regime levels.</span>
    </p>
  );
}

function SeriesTable({ series, testId }: { series: MarketSeries[]; testId: string }) {
  return (
    <table className="w-full border-collapse text-left text-[13px]" data-testid={testId}>
      <thead className="text-[12px] text-muted">
        <tr>
          <th scope="col" className="py-1 pr-3 font-normal">BTC against</th>
          <th scope="col" className="py-1 pr-3 text-right font-normal">30 d</th>
          <th scope="col" className="py-1 pr-3 text-right font-normal">90 d</th>
          <th scope="col" className="py-1 pr-3 font-normal">As of</th>
          <th scope="col" className="py-1 font-normal">Source</th>
        </tr>
      </thead>
      <tbody>
        {series.map((s) => (
          <tr key={s.id} className="border-t border-line" data-testid={`markets-row-${s.id}`}>
            <td className="py-1 pr-3">{s.label}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{corr(s.corr_30)}</td>
            <td className="py-1 pr-3 text-right tabular-nums">{corr(s.corr_90)}</td>
            <td className="py-1 pr-3 tabular-nums">{s.day ?? "–"}</td>
            <td className="py-1 text-muted">{s.source}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The section: regime, current values with their date and source, the small multiples, the
 * flags and the large equity moves. Says when the data is stale or missing. */
export function MarketsView({ data }: { data: MarketData }) {
  const s = data.summary;
  if (!data.found || s === null) {
    return (
      <section className={`${CARD} px-3 py-2 text-[13px]`} aria-labelledby="markets-title" data-testid="markets-empty">
        <h2 id="markets-title" className="text-[13px] font-semibold">
          BTC and markets
        </h2>
        <p className="text-muted">
          {data.problem ?? "No data yet: the markets job (adl-research markets) writes it after its first run."}
        </p>
      </section>
    );
  }
  const nasdaq = s.series.find((x) => x.id === "NASDAQ100");
  const moves = s.big_moves;
  return (
    <section className={`${CARD} flex min-w-0 flex-col gap-2 px-3 py-2`} aria-labelledby="markets-title" data-testid="markets">
      <header>
        <h2 id="markets-title" className="text-[13px] font-semibold">
          BTC and markets
        </h2>
        <p className={`text-[12px] ${data.stale ? "text-warn" : "text-muted"}`} data-testid="markets-age" role={data.stale ? "alert" : undefined}>
          {data.stale ? "⚠ " : ""}
          {ageLine(s.as_of, data.trading_days_old, data.stale)}
        </p>
      </header>
      <p className="text-[13px]" data-testid="markets-regime">
        <strong>{regimeLine(s.regime, s.regime_since, nasdaq?.corr_30 ?? null)}</strong> Beta to the Nasdaq-100{" "}
        {corr(s.beta_30)} (30 d), {corr(s.beta_90)} (90 d).
      </p>
      <div className="overflow-x-auto">
        <SeriesTable series={s.series} testId="markets-table" />
      </div>
      <Legend />
      <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3" data-testid="markets-multiples">
        {s.series.map((x) => (
          <figure key={x.id} className="min-w-0">
            <figcaption className="text-[12px]">
              {x.label} <span className="text-muted">· {corr(x.corr_30)} / {corr(x.corr_90)}</span>
            </figcaption>
            <CorrelationChart series={x} />
          </figure>
        ))}
      </div>
      <details className="text-[13px]" data-testid="markets-flags">
        <summary className="cursor-pointer">
          Regime flags since {s.first_day ?? "–"}: {s.flags.length}
        </summary>
        <ul className="ml-4 list-disc">
          {[...s.flags].reverse().map((f) => (
            <li key={`${f.day}-${f.kind}`}>{flagWords(f)}</li>
          ))}
        </ul>
      </details>
      <p className="text-[13px]" data-testid="markets-moves">
        Nasdaq-100 moves over {moves.threshold_pct} %: {moves.days} days; BTC moved the same way on {moves.same_direction}. BTC&apos;s
        median move {pct(moves.btc_median_down_pct)} on the down days, {pct(moves.btc_median_up_pct)} on the up days.
      </p>
      <p className="text-[12px] text-muted">
        {s.method} {s.btc_source}. Read only: the bot never reads it.
      </p>
      {s.missing.length > 0 && (
        <ul className="ml-4 list-disc text-[12px] text-warn" data-testid="markets-missing">
          {s.missing.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** The week's report section (#217): the cycle label (#232), the regime and the week's flags. */
export function WeekMarkets({ markets }: { markets: AnalystMarkets }) {
  return (
    <section className={`${CARD} flex flex-col gap-1 px-3 py-2 text-[13px]`} aria-labelledby="week-markets-title" data-testid="research-markets">
      <h3 id="week-markets-title" className="text-[13px] font-semibold">
        BTC and markets
      </h3>
      {markets.cycle && <p data-testid="research-cycle">{markets.cycle}</p>}
      {markets.as_of !== null && (
        <>
          <p>
            <strong>{regimeLine(markets.regime, markets.regime_since, markets.corr_30)}</strong> As of the US close of{" "}
            {markets.as_of}
            {markets.stale ? " (stale)" : ""}; 90-day correlation {corr(markets.corr_90)}, beta {corr(markets.beta_90)}.
          </p>
          <div className="overflow-x-auto">
            <SeriesTable series={markets.series} testId="research-markets-table" />
          </div>
          <p>{markets.flags.length === 0 ? "No regime flag in the week." : "Flags in the week:"}</p>
          {markets.flags.length > 0 && (
            <ul className="ml-4 list-disc">
              {markets.flags.map((f) => (
                <li key={`${f.day}-${f.kind}`}>{flagWords(f)}</li>
              ))}
            </ul>
          )}
          {markets.big_moves.map((m) => (
            <p key={m.day}>
              {m.day}: Nasdaq-100 {pct(m.nasdaq_pct)}, BTC {pct(m.btc_pct)}.
            </p>
          ))}
        </>
      )}
      {markets.missing.length > 0 && (
        <ul className="ml-4 list-disc text-[12px] text-muted">
          {markets.missing.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
