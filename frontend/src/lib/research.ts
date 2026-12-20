// The Research page (#180): the AI analyst's reports, as the server sends them (ADR 0008: the
// server computes every figure; this file only chooses words and formats numbers).
//
// The numbers are shown as the statistics hold them (R to 3 decimals, BTC to 8, % to 1), so
// the owner can find each number the narrative cites in the tables below it.
import type {
  AnalystChange,
  AnalystGroup,
  AnalystNarrative,
  AnalystPeriod,
  AnalystReport,
  AnalystReportList,
  AnalystTables,
  NarrativeCheck,
} from "../schema";

export const PROPOSAL_NOTE = "proposal — needs the owner's approval";
const DASH = "–";
const REPORT_ID = /^\d{4}-\d{2}-\d{2}(-week)?$/;

// --- the URL ------------------------------------------------------------------------------------

/** The report the URL opens (`/research?report=2026-12-20-week`), or null: the list. */
export function reportFrom(search: string): string | null {
  const id = new URLSearchParams(search).get("report");
  return id !== null && REPORT_ID.test(id) ? id : null;
}

export function reportUrl(id: string | null): string {
  return id === null ? "/research" : `/research?report=${id}`;
}

export async function fetchReports(signal?: AbortSignal): Promise<AnalystReportList> {
  const response = await fetch("/api/analyst/reports", { signal });
  if (!response.ok) throw new Error(`GET /api/analyst/reports: ${response.status}`);
  return (await response.json()) as AnalystReportList;
}

export async function fetchReport(id: string, signal?: AbortSignal): Promise<AnalystReport> {
  const response = await fetch(`/api/analyst/reports/${id}`, { signal });
  if (response.status === 404) throw new Error(`No report ${id}`);
  if (!response.ok) throw new Error(`GET /api/analyst/reports/${id}: ${response.status}`);
  return (await response.json()) as AnalystReport;
}

// --- the words ----------------------------------------------------------------------------------

/** "Day · 2026-12-17" or "Week · 2026-12-14 to 2026-12-20". */
export function periodWords(period: AnalystPeriod, day: string): string {
  if (period === "day") return `Day · ${day}`;
  const last = new Date(`${day}T00:00:00Z`);
  const first = new Date(last.getTime() - 6 * 86_400_000).toISOString().slice(0, 10);
  return `Week · ${first} to ${day}`;
}

export type CheckTone = "ok" | "warn" | "muted";

export interface CheckView {
  label: string;
  tone: CheckTone;
  text: string;
}

/** The narrative's number check, in words: never colour alone. */
export function checkView(check: NarrativeCheck, narrative?: AnalystNarrative): CheckView {
  if (check === "passed") {
    return {
      label: "✓ Check passed",
      tone: "ok",
      text: `Every number in the narrative is in the statistics${narrative?.model ? ` (model ${narrative.model})` : ""}.`,
    };
  }
  if (check === "failed") {
    return {
      label: "✗ Check failed",
      tone: "warn",
      text: `The narrative cited numbers that are not in the statistics${
        narrative?.unmatched.length ? ` (${narrative.unmatched.join(", ")})` : ""
      }, so it is not shown: this report is the statistics only.`,
    };
  }
  return {
    label: "Statistics only",
    tone: "muted",
    text: `No narrative${narrative?.reason ? `: ${narrative.reason}` : ""}. The statistics are complete without it.`,
  };
}

// --- the numbers --------------------------------------------------------------------------------

export type CellKind = "count" | "pct" | "r" | "btc";

export const COLUMNS: readonly { label: string; field: keyof AnalystGroup; kind: CellKind; title: string }[] = [
  { label: "Trades", field: "count", kind: "count", title: "Closed trades" },
  { label: "Win %", field: "win_rate_pct", kind: "pct", title: "Wins over trades" },
  { label: "Exp. R", field: "expectancy_r", kind: "r", title: "Expectancy: the mean result in R" },
  { label: "Exp. BTC", field: "expectancy_btc", kind: "btc", title: "Expectancy: the mean result in BTC" },
  { label: "Exp. % B", field: "expectancy_b_pct", kind: "pct", title: "The mean result in % of the day's B" },
  { label: "Total BTC", field: "total_btc", kind: "btc", title: "The sum of the results in BTC" },
  { label: "Avg win R", field: "avg_win_r", kind: "r", title: "The mean win in R" },
  { label: "Avg loss R", field: "avg_loss_r", kind: "r", title: "The mean loss in R" },
  { label: "MAE R", field: "mae_r", kind: "r", title: "Mean adverse excursion, where journaled" },
  { label: "MFE R", field: "mfe_r", kind: "r", title: "Mean favourable excursion, where journaled" },
  { label: "Stops BTC", field: "stops_btc", kind: "btc", title: "What the stop fills cost (or made after break-even)" },
  { label: "Runners BTC", field: "runners_btc", kind: "btc", title: "What the runners earned" },
];

/** A figure as the statistics hold it: R and BTC signed, null as a dash. */
export function cell(value: number | string | null | undefined, kind: CellKind): string {
  if (value === null || value === undefined || typeof value === "string") return value ?? DASH;
  if (kind === "count") return String(value);
  if (kind === "pct") return `${value}`;
  const text = kind === "btc" ? trim(value.toFixed(8)) : `${value}`;
  return value > 0 ? `+${text}` : text.replace("-", "−");
}

function trim(text: string): string {
  return text.includes(".") ? text.replace(/0+$/, "").replace(/\.$/, "") : text;
}

export type Tone = "gain" | "loss" | "flat" | "unknown";

export function toneOf(value: number | null): Tone {
  if (value === null) return "unknown";
  return value > 0 ? "gain" : value < 0 ? "loss" : "flat";
}

/** The tables of one source, in the order the page shows them. */
export function sections(tables: AnalystTables): { by: string; rows: AnalystGroup[] }[] {
  return [
    { by: "All", rows: [tables.all] },
    { by: "Setup", rows: tables.by_setup },
    { by: "Session (UTC)", rows: tables.by_session },
    { by: "Gamma regime", rows: tables.by_regime },
    { by: "Day", rows: tables.by_day_type },
  ];
}

const METRICS: Record<string, { label: string; kind: CellKind }> = {
  count: { label: "Trades", kind: "count" },
  win_rate_pct: { label: "Win %", kind: "pct" },
  expectancy_r: { label: "Expectancy R", kind: "r" },
  expectancy_btc: { label: "Expectancy BTC", kind: "btc" },
  total_btc: { label: "Total BTC", kind: "btc" },
};

/** One row of "against the previous period": "Expectancy R · +0.227 (before −1, +1.227)". */
export function changeRow(change: AnalystChange): { label: string; now: string; before: string; change: string } {
  const metric = METRICS[change.metric] ?? { label: change.metric, kind: "r" as CellKind };
  return {
    label: metric.label,
    now: cell(change.current, metric.kind),
    before: cell(change.previous, metric.kind),
    change: change.change === null ? DASH : cell(change.change, metric.kind === "count" ? "r" : metric.kind),
  };
}
