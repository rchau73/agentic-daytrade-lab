// The macro panes under the 5 min chart (#350, Cockpit column 1): DVOL, VIX, DXY, the US yields and
// the ETF volume, each with its last value, 30-minute change, ρ with BTC, source flag and state, on
// the 5 min chart's time axis. Context, not a signal.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { MacroData, MacroSeries } from "../schema";
import { MacroChart, MACRO_COLORS } from "../chart/MacroChart";
import {
  changeText,
  fetchMacro,
  grid,
  lastValue,
  MACRO_POLL_MS,
  PANES,
  paneLabel,
  paneState,
  rhoText,
  rhoTitle,
  seriesOf,
  sourceFlag,
  stateText,
  valueText,
  type PaneDef,
  type PaneState,
} from "../lib/macro";
import { tokens } from "../lib/tokens";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";

/** `GET /api/macro` now and once a minute; a failed read keeps what was shown and says so. */
export function useMacro(): { data: MacroData | null; error: string | null } {
  const [data, setData] = useState<MacroData | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    const go = () => {
      fetchMacro(Date.now(), abort.signal)
        .then((next) => {
          setData(next);
          setError(null);
        })
        .catch((e: unknown) => {
          if (abort.signal.aborted) return;
          console.warn(e);
          setError("The macro bars could not be read; retrying in a minute.");
        })
        .finally(() => {
          if (!abort.signal.aborted) timer = window.setTimeout(go, MACRO_POLL_MS);
        });
    };
    go();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, []);
  return { data, error };
}

const STATE_CLASS: Record<PaneState, string> = {
  live: "text-up-text",
  stale: "text-warn",
  closed: "text-muted",
  waiting: "text-muted",
  loading: "text-muted",
};

function Legend({ s }: { s: MacroSeries }) {
  const v = lastValue(s);
  return (
    <span className="flex items-baseline gap-1.5 whitespace-nowrap" data-testid={`macro-legend-${s.key}`}>
      <span aria-hidden className="inline-block h-2 w-2 rounded-full" style={{ background: MACRO_COLORS[s.key] ?? tokens.text }} />
      <span className="text-text">{s.label}</span>
      <b className="text-text" data-testid={`macro-last-${s.key}`}>
        {v === null ? "—" : valueText(s, v)}
      </b>
      <span className="text-muted">{changeText(s)}</span>
      <span className="text-muted" title={rhoTitle(s)} data-testid={`macro-rho-${s.key}`}>
        {rhoText(s)}
      </span>
    </span>
  );
}

function Pane({ def, series, slots, last }: { def: PaneDef; series: MacroSeries[]; slots: number[]; last: boolean }) {
  const state = paneState(series);
  const shown = series.filter((s) => s.source !== null);
  const unit = shown[0]?.unit ?? series[0]?.unit ?? "";
  const notes = [...new Set(shown.map((s) => s.note).filter((n): n is string => n !== null))];
  return (
    <section
      className={`flex min-h-0 flex-col ${last ? "flex-[1.35]" : "flex-1"}`}
      aria-label={paneLabel(def, series)}
      data-testid={`macro-pane-${def.pane}`}
      data-state={state}
    >
      <header className="flex flex-wrap items-baseline gap-x-2 px-1 text-[11px] tabular-nums">
        <b className="text-text">{def.title}</b>
        <span
          className="rounded-full border border-line px-1.5 text-[10px] text-muted"
          title={notes.join(" ")}
          data-testid={`macro-source-${def.pane}`}
        >
          {sourceFlag(series)}
        </span>
        <span className={STATE_CLASS[state]} data-testid={`macro-state-${def.pane}`}>
          {state === "waiting" ? "waiting" : stateText(series, def.title)}
        </span>
        {shown.map((s) => (
          <Legend key={s.key} s={s} />
        ))}
        {unit && (
          <span className="ml-auto text-[10px] text-muted" title="The Y axis' unit" data-testid={`macro-unit-${def.pane}`}>
            Y: {unit}
          </span>
        )}
      </header>
      <div className="relative min-h-[48px] flex-1 overflow-hidden rounded-[var(--radius-chart)]">
        <MacroChart pane={def.pane} series={series} slots={slots} axis={last} label={`${def.title} chart, ${unit}`} />
        {state === "waiting" && (
          <p
            className="pointer-events-none absolute inset-x-2 top-1/2 z-10 -translate-y-1/2 text-center text-[11px] text-muted"
            data-testid={`macro-waiting-${def.pane}`}
          >
            {stateText(series, def.title)}
          </p>
        )}
      </div>
    </section>
  );
}

export function MacroPanel({ grip }: { grip?: ReactNode }) {
  const { data, error } = useMacro();
  const slots = useMemo(() => (data ? grid(Date.parse(data.start) / 1000, Date.parse(data.end) / 1000) : []), [data]);
  // the same arrays until new data: the charts redraw only then, not on every page render
  const byPane = useMemo(() => PANES.map((def) => seriesOf(data, def.pane)), [data]);
  return (
    <section className="flex h-full min-h-0 min-w-0 flex-col gap-1" aria-label="Macro panes" data-testid="macro-panel">
      <div className="flex items-center gap-2 text-[12px]">
        <b className="text-text">Macro</b>
        <HelpLink to={helpLink("the-screen#macro")} name="Macro panes" />
        <span className="text-muted" data-testid="macro-caption">
          context, not a signal
        </span>
        <span className="ml-auto" />
        {grip}
      </div>
      {error && (
        <p role="status" className="text-[11px] text-warn" data-testid="macro-error">
          {error}
        </p>
      )}
      {PANES.map((def, i) => (
        <Pane key={def.pane} def={def} series={byPane[i] ?? []} slots={slots} last={i === PANES.length - 1} />
      ))}
    </section>
  );
}
