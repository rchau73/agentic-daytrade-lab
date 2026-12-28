// The Performance page (#155): `GET /api/performance?period=…&unit=btc|usd`.
//
// The server buckets the equity snapshots, fills the days before them from the books, and
// computes every figure: the P&L from the period's first point, the drawdown, the win rate, the
// day and week against the books' target and drawdown (ADR 0008: no trading arithmetic in the
// browser). This file only turns them into the page's words and the chart's series; times go
// through time.ts.
import type {
  FeesToday,
  LimitProgress,
  PerformanceData,
  PerformancePeriod,
  PerformanceTrade,
  PerformanceUnit,
} from "../schema";
import { approxUsd, formatBtc, formatPct, formatPnlBtc, formatPnlUsd, signed } from "./account";
import { duration, feesWords } from "./journal";
import { clock, dayTime, ZONE_LABEL } from "./time";
import { takenOverAt } from "./takeover";

const DASH = "–";
const MINUS = "−";

/** The period buttons, in three groups: hours · days · Week, Month, All. */
export const PERIOD_GROUPS: readonly (readonly { id: PerformancePeriod; label: string; name: string }[])[] = [
  [
    { id: "1h", label: "1h", name: "the last hour" },
    { id: "4h", label: "4h", name: "the last 4 hours" },
    { id: "8h", label: "8h", name: "the last 8 hours" },
    { id: "12h", label: "12h", name: "the last 12 hours" },
  ],
  [
    { id: "1d", label: "1d", name: "the last day" },
    { id: "2d", label: "2d", name: "the last 2 days" },
    { id: "3d", label: "3d", name: "the last 3 days" },
  ],
  [
    { id: "1w", label: "Week", name: "the last week" },
    { id: "1M", label: "Month", name: "the last month" },
    { id: "all", label: "All", name: "everything since the first book" },
  ],
];
const PERIODS = PERIOD_GROUPS.flat();
export const UNITS: readonly { id: PerformanceUnit; label: string }[] = [
  { id: "btc", label: "BTC" },
  { id: "usd", label: "USD" },
];
export const DEFAULT_PERIOD: PerformancePeriod = "1d";
export const DEFAULT_UNIT: PerformanceUnit = "btc";

export function periodName(period: PerformancePeriod): string {
  return PERIODS.find((p) => p.id === period)?.name ?? period;
}

/** The period and unit from the URL (`/performance?period=8h&unit=usd`), else the defaults. */
export function choiceFrom(search: string): { period: PerformancePeriod; unit: PerformanceUnit } {
  const query = new URLSearchParams(search);
  const period = PERIODS.find((p) => p.id === query.get("period"))?.id ?? DEFAULT_PERIOD;
  const unit = UNITS.find((u) => u.id === query.get("unit"))?.id ?? DEFAULT_UNIT;
  return { period, unit };
}

/** The URL of a choice; the defaults are left out. */
export function choiceUrl(period: PerformancePeriod, unit: PerformanceUnit): string {
  const query = new URLSearchParams();
  if (period !== DEFAULT_PERIOD) query.set("period", period);
  if (unit !== DEFAULT_UNIT) query.set("unit", unit);
  const text = query.toString();
  return text ? `/performance?${text}` : "/performance";
}

export async function fetchPerformance(
  period: PerformancePeriod,
  unit: PerformanceUnit,
  signal?: AbortSignal,
): Promise<PerformanceData> {
  const response = await fetch(`/api/performance?period=${period}&unit=${unit}`, { signal });
  if (!response.ok) throw new Error(`GET /api/performance: ${response.status}`);
  return (await response.json()) as PerformanceData;
}

// --- the numbers --------------------------------------------------------------------------------

/** A coin amount, signed, 8 decimals: "+0.00001060 BTC". */
export function formatCoin(value: number | null, asset = "BTC"): string {
  return value === null ? DASH : `${signed(value, 8)} ${asset}`;
}

/** A P&L in the chosen unit: "+0.00001060 BTC" or "+0.82 USD". */
export function formatPnl(value: number | null, unit: PerformanceUnit, asset = "BTC"): string {
  if (value === null) return DASH;
  return unit === "btc" ? formatCoin(value, asset) : formatPnlUsd(value);
}

export type Tone = "gain" | "loss" | "flat" | "unknown";

export function toneOf(value: number | null): Tone {
  if (value === null) return "unknown";
  return value > 0 ? "gain" : value < 0 ? "loss" : "flat";
}

// --- the tiles ----------------------------------------------------------------------------------

export interface Tile {
  label: string;
  value: string;
  detail: string;
  tone: Tone;
  title?: string;
}

/** Today's fees (#215): what today's closed trades paid, and their net sum against the account's
 * change since 00:00 UTC, the rest being "funding & other". Null when the server sent none. */
export function feesTile(today: FeesToday | null): Tile | null {
  if (today === null) return null;
  const words = (v: number | null) => (v === null ? DASH : formatPnlUsd(v));
  const trades = today.trades === 1 ? "1 trade" : `${today.trades} trades`;
  return {
    label: "Fees today",
    value: today.fees_usd === null ? DASH : formatPnlUsd(-today.fees_usd),
    detail: `${trades} net ${words(today.net_usd)} · funding & other ${words(today.other_usd)}`,
    tone: today.fees_usd === null ? "unknown" : today.fees_usd > 0 ? "loss" : "flat",
    title:
      `Since 00:00 UTC (21:00 BRT). ${trades} closed: gross ${words(today.gross_usd)}, fees ${today.fees_usd === null ? DASH : formatPnlUsd(-today.fees_usd)}, ` +
      `net ${words(today.net_usd)}. The account's change: ${words(today.account_usd)}. ` +
      `Funding & other ${words(today.other_usd)}: the account less the trades, i.e. funding, the open trade's P&L and fees, rounding.` +
      (today.fees_source === null ? "" : ` Fees: ${today.fees_source === "exchange" ? "the exchange's" : today.fees_source === "estimated" ? "estimated at taker 0.05 %" : "the exchange's where journaled, else estimated"}.`),
  };
}

/** The P&L of one closed trade, net, with what it is made of for the tooltip (#215). */
export function tradeFees(t: PerformanceTrade): string {
  return feesWords(t.gross_pnl_usd, t.fees_usd, t.fees_source);
}

/** The period's P&L, trades and win rate, and largest drawdown. */
export function periodTiles(data: PerformanceData): Tile[] {
  const t = data.tiles;
  const asset = data.asset;
  const closed = t.wins + t.losses;
  return [
    {
      label: `P&L · ${periodName(data.period)}`,
      value: formatCoin(t.pnl_btc, asset),
      detail: `${t.pnl_usd === null ? DASH : formatPnlUsd(t.pnl_usd)} · ${t.pnl_b_pct === null ? "% of B unknown" : formatPct(t.pnl_b_pct)}`,
      tone: toneOf(t.pnl_btc),
      title:
        "From the period's first point. USD is the equity in USD: it carries the BTC price move on the balance, which is why the books count in BTC. % of B is the BTC P&L of today's B in BTC" +
        (t.b === null
          ? "."
          : ` (${t.b.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD` +
            (t.b_btc === null ? ")." : `, ${t.b_btc.toFixed(8)} BTC at the book).`)),
    },
    {
      label: "Trades · win rate",
      value: t.trades === 1 ? "1 trade" : `${t.trades} trades`,
      detail:
        t.win_rate_pct === null
          ? "no closed trade with a P&L"
          : `${t.win_rate_pct.toLocaleString("en-US", { maximumFractionDigits: 1 })} % won · ${t.wins} won, ${t.losses} lost${closed < t.trades ? `, ${t.trades - closed} even` : ""}`,
      tone: "unknown",
      title: "The bot's closed trades whose last fill is in the period, from its journal; won or lost net of fees.",
    },
    {
      label: "Largest drawdown",
      value: formatCoin(t.max_drawdown_btc, asset),
      detail: t.max_drawdown_usd === null ? DASH : formatPnlUsd(t.max_drawdown_usd),
      tone: t.max_drawdown_btc !== null && t.max_drawdown_btc < 0 ? "loss" : "flat",
      title: "The largest fall of the line from a peak to a later trough in the period, on every snapshot.",
    },
  ];
}

export interface Progress {
  label: string;
  value: string;
  /** "38 % of the daily target", "⚠ 80 % of the daily drawdown", "Daily loss limit reached". */
  state: string;
  distances: string;
  tone: Tone;
  warn: boolean;
}

function limitWord(pct: number, sign: "+" | "−"): string {
  return `${sign}${pct.toLocaleString("en-US", { maximumFractionDigits: 1 })} %`;
}

/** Today's or this week's P&L against the books' target and drawdown (C3–C5), in BTC (#168), with
 * USD at the index now as a reference. */
export function progress(p: LimitProgress, which: "day" | "week"): Progress {
  const label =
    which === "day"
      ? `Today · target ${limitWord(p.target_pct, "+")}, drawdown ${limitWord(p.drawdown_pct, MINUS)} of B`
      : `This week · goal ${limitWord(p.target_pct, "+")}, drawdown ${limitWord(p.drawdown_pct, MINUS)} of B`;
  const goal = which === "day" ? "daily target" : "weekly goal";
  const limit = which === "day" ? "daily drawdown" : "weekly drawdown";
  if (p.pnl_btc === null) {
    return { label, value: DASH, state: "unknown: no book or no balance (see below)", distances: "", tone: "unknown", warn: false };
  }
  const value =
    formatPnlBtc(p.pnl_btc, 8) +
    (p.pnl_b_pct === null ? "" : ` · ${formatPct(p.pnl_b_pct)}`) +
    (p.pnl_usd === null ? "" : ` · ${approxUsd(p.pnl_usd)}`);
  let state = "flat";
  let warn = false;
  if (p.limit_reached) {
    state = which === "day" ? "Daily loss limit reached" : "Weekly loss limit reached";
    warn = true;
  } else if (p.of_drawdown_pct !== null) {
    warn = p.of_drawdown_pct >= 75;
    state = `${warn ? "⚠ " : ""}${Math.round(p.of_drawdown_pct)} % of the ${limit}`;
  } else if (p.of_target_pct !== null) {
    const reached = which === "day" ? "Daily target reached" : "Weekly goal reached";
    state = p.of_target_pct >= 100 ? reached : `${Math.round(p.of_target_pct)} % of the ${goal}`;
  }
  const parts = [];
  if (p.to_target_btc !== null) parts.push(`${formatBtc(p.to_target_btc, 8)} to the ${which === "day" ? "target" : "goal"}`);
  if (p.to_drawdown_btc !== null) parts.push(`${formatBtc(p.to_drawdown_btc, 8)} to the drawdown`);
  return { label, value, state, distances: parts.join(" · "), tone: toneOf(p.pnl_btc), warn };
}

// --- the states ---------------------------------------------------------------------------------

/** What the page shows instead of the chart, or null when there are points. */
export function emptyState(data: PerformanceData): string | null {
  if (data.points.length > 0) return null;
  if (!data.books_found && !data.snapshots_found) {
    return "No history yet: the books service writes the day's book at 21:00 BRT (00:00 UTC) and an equity snapshot every minute; nothing is recorded yet.";
  }
  const last = data.last_snapshot === null ? "" : ` The last snapshot is from ${dayTime(data.last_snapshot)} ${ZONE_LABEL}.`;
  return `No equity reading in ${periodName(data.period)}.${last} Pick a longer period.`;
}

/** The amber line of a stale snapshot, with its age; null when fresh. */
export function staleState(data: PerformanceData): string | null {
  if (!data.stale || data.last_snapshot === null || data.age_s === null) return null;
  return (
    `The last equity snapshot is ${duration(data.age_s)} old (${clock(data.last_snapshot)} ${ZONE_LABEL}): ` +
    `the books service stores one a minute, so it is not writing. Showing the data as it is; the line ends there.`
  );
}

/** "17/12 21:00 to 18/12 18:00 BRT": the line's first and last points. */
export function lineWindow(data: PerformanceData): string {
  const first = data.points[0];
  const last = data.points.at(-1);
  if (!first || !last) return DASH;
  return `${dayTime(first.time)} to ${dayTime(last.time)} ${ZONE_LABEL}`;
}

/** Where the line starts and from what: "Starts at 0 on 17/12 21:00 BRT, the first book (2026-12-18)". */
export function lineStart(data: PerformanceData): string {
  const first = data.points[0];
  if (!first) return DASH;
  const from =
    first.source === "book"
      ? `the book of ${first.time.slice(0, 10)} (UTC)`
      : "the period's first equity snapshot";
  return `Starts at 0 on ${dayTime(first.time)} ${ZONE_LABEL}, ${from}`;
}

/** How the points were thinned: "one point per 2 min", "per 30 min", "per 1 h". */
export function bucketWords(seconds: number): string {
  if (seconds < 3600) return `one point per ${seconds / 60} min`;
  if (seconds < 86_400) return `one point per ${seconds / 3600} h`;
  return `one point per ${seconds / 86_400} day`;
}

// --- the chart ----------------------------------------------------------------------------------

export interface LinePoint {
  time: number;
  value: number;
}

function seconds(iso: string): number {
  return Math.floor(Date.parse(iso) / 1000);
}

/** The P&L line and the balance line, in UTC seconds (the chart's labels go through time.ts). */
export function series(data: PerformanceData): { pnl: LinePoint[]; balance: LinePoint[] } {
  return {
    pnl: data.points.map((p) => ({ time: seconds(p.time), value: p.pnl })),
    balance: data.points.map((p) => ({ time: seconds(p.time), value: p.balance })),
  };
}

export interface TradeMarker {
  time: number;
  position: "aboveBar" | "belowBar";
  shape: "arrowUp" | "arrowDown" | "circle";
  tone: Tone;
  text: string;
  id: string;
}

/** One marker per closed trade, on the point the server placed it: a gain above the line (▲),
 * a loss below it (▼), the signed USD as its text, so colour is never the only signal. */
export function tradeMarkers(data: PerformanceData): TradeMarker[] {
  return data.trades.map((t) => {
    const tone = toneOf(t.pnl_usd);
    return {
      time: seconds(t.at),
      position: tone === "loss" ? "belowBar" : "aboveBar",
      shape: tone === "loss" ? "arrowDown" : tone === "gain" ? "arrowUp" : "circle",
      tone,
      text: t.pnl_usd === null ? "?" : signed(t.pnl_usd),
      id: t.trade_id,
    };
  });
}

/** A trade in one line, for the marker's tooltip and the trades table:
 * "Trade 5992083 · ▲ Long · closed 17:40:10 BRT · −43.06 USD (−0.00094715 BTC · −0.11 % of B)";
 * a bot trade the owner took over (PRD E9) adds "· taken over at 17:20 BRT": still the bot's. */
export function tradeLine(t: PerformanceTrade, asset = "BTC"): string {
  const side = t.side === "buy" ? "▲ Long" : "▼ Short";
  const pnl = t.pnl_usd === null ? "P&L unknown" : formatPnlUsd(t.pnl_usd);
  const extra = [t.pnl_btc === null ? null : formatCoin(t.pnl_btc, asset), t.pnl_b_pct === null ? null : formatPct(t.pnl_b_pct)]
    .filter(Boolean)
    .join(" · ");
  const taken = t.taken_over_at ? ` · ${takenOverAt(t.taken_over_at).replace(/^T/, "t")}` : "";
  return `Trade ${t.trade_id} · ${side} · closed ${dayTime(t.closed_at, true)} ${ZONE_LABEL} · ${pnl}${extra ? ` (${extra})` : ""}${taken}`;
}

/** The trades whose marker sits at a chart time (the crosshair's), for the tooltip. */
export function tradesAt(data: PerformanceData, time: number): PerformanceTrade[] {
  return data.trades.filter((t) => seconds(t.at) === time);
}

/** The chart's accessible name. */
export function chartLabel(data: PerformanceData): string {
  const unit = data.unit === "btc" ? data.asset : "USD";
  return (
    `Accumulated P&L in ${unit} over ${periodName(data.period)}, time in ${ZONE_LABEL}, with a zero baseline; ` +
    `the ${data.asset} balance as a second line on the left scale; ` +
    `${data.trades.length} closed trade${data.trades.length === 1 ? "" : "s"} as markers (listed under the chart).`
  );
}
