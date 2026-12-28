// The Detail page (#154): the bot's journal of one UTC day, `GET /api/journal?date=YYYY-MM-DD`.
//
// The server reads the journal and computes every figure: the amounts in BTC, the average entry,
// the P&L in USD, BTC and % of B, the duration, the stop's basis (ADR 0008: no trading arithmetic
// in the browser). This file only turns them into the table's words; times go through time.ts.
import type { FeeSource, JournalDay, JournalEventData, JournalEvidence, JournalTradeData, TradeSide } from "../schema";
import { formatPct, formatPnlUsd, signed } from "./account";
import { clock, dayTime, hhmm, utcExact, ZONE_LABEL } from "./time";
import { anchorText, positionText } from "./volumeProfile";

const DASH = "–";

function grouped(value: number, digits: number): string {
  return value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** A price as the journal's rows show it: "45,626.5". */
export function price(value: number | null | undefined): string {
  return value === null || value === undefined ? DASH : grouped(value, 1);
}

/** USD, whole: "7,910". */
export function usd(value: number | null | undefined): string {
  return value === null || value === undefined ? DASH : grouped(value, 0);
}

/** BTC, 4 decimals: "0.1734". */
export function btc(value: number | null | undefined): string {
  return value === null || value === undefined ? DASH : grouped(value, 4);
}

/** A side as a word with its arrow, so colour is never the only signal. */
export function sideLabel(side: TradeSide | null): string {
  if (side === null) return DASH;
  return side === "buy" ? "▲ Buy" : "▼ Sell";
}

/** A duration: "24 min 40 s", "1 h 05 min", "35 s". */
export function duration(seconds: number | null): string {
  if (seconds === null) return DASH;
  const s = Math.round(seconds);
  if (s < 60) return `${s} s`;
  const minutes = Math.floor(s / 60);
  if (minutes < 60) return `${minutes} min ${String(s % 60).padStart(2, "0")} s`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

// --- the day ------------------------------------------------------------------------------------

/** Today's UTC day, "2026-12-18": the journal's files are UTC days (#114). */
export function todayUtc(now: Date = new Date()): string {
  return now.toISOString().slice(0, 10);
}

/** The UTC day before or after `day` ("2026-12-18" → "2026-12-17"). */
export function shiftDay(day: string, by: number): string {
  const t = Date.parse(`${day}T00:00:00Z`) + by * 86_400_000;
  return new Date(t).toISOString().slice(0, 10);
}

/** A day the picker may send: YYYY-MM-DD and a real date. */
export function isDay(text: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(`${text}T00:00:00Z`)) &&
    new Date(`${text}T00:00:00Z`).toISOString().startsWith(text);
}

/** The UTC day in BRT words: "17/12 21:00 to 18/12 21:00 BRT". */
export function dayWindow(day: string): string {
  return `${dayTime(`${day}T00:00:00Z`)} to ${dayTime(`${shiftDay(day, 1)}T00:00:00Z`)} ${ZONE_LABEL}`;
}

export async function fetchJournal(day: string, signal?: AbortSignal): Promise<JournalDay> {
  const response = await fetch(`/api/journal?date=${encodeURIComponent(day)}`, { signal });
  if (!response.ok) throw new Error(`GET /api/journal: ${response.status}`);
  return (await response.json()) as JournalDay;
}

/** What the page shows instead of a table, or null when there are rows. */
export function emptyState(day: JournalDay): string | null {
  if (!day.journal_found) {
    return "No journal found: the monitor reads the bot's journal volume read only, and it is empty or not mounted (--journal-root).";
  }
  if (day.trades.length > 0 || day.test_trades.length > 0 || day.events.length > 0) return null;
  if (!day.day_found) {
    return `No journal for ${day.day} (UTC): the bot wrote nothing that day. It was not running, or the day has not started.`;
  }
  return `No decisions on ${day.day} (UTC): no look-to signal, entry or exit. The bot watched; every 5-minute close was "nothing".`;
}

// --- the rows -----------------------------------------------------------------------------------

export interface RowView {
  time: string;
  /** The exact UTC time, for the tooltip. */
  timeTitle: string;
  label: string;
  side: string;
  price: string;
  usd: string;
  btc: string;
  stop: string;
  /** The rule and its reason, in one line. */
  why: string;
  tone: "signal" | "entry" | "exit" | "stop" | "muted";
}

const TONE: Record<JournalEventData["kind"], RowView["tone"]> = {
  signal: "signal",
  entry: "entry",
  exit: "exit",
  stop: "stop",
  build: "muted",
  refused: "stop",
  continuation: "signal",
  close: "exit",
  closed: "muted",
  takeover: "signal",
};

export function rowView(event: JournalEventData): RowView {
  const rule = event.rule ? `${event.rule}: ` : "";
  return {
    time: clock(event.time),
    timeTitle: utcExact(event.time),
    label: event.label,
    side: sideLabel(event.side),
    price: price(event.price),
    usd: usd(event.amount_usd),
    btc: btc(event.amount_btc),
    stop: price(event.stop),
    why: event.reason ? `${rule}${event.reason}` : rule.replace(/: $/, "") || DASH,
    tone: TONE[event.kind],
  };
}

/** "E1 · buy 7,910 USD (0.1734 BTC) at 45,626.5 · stop 45,462.0": a fill in one line. */
export function fillLine(event: JournalEventData): string {
  const side = event.side === "sell" ? "sell" : "buy";
  const stop = event.stop === null ? "" : ` · stop ${price(event.stop)}`;
  return `${event.label} · ${side} ${usd(event.amount_usd)} USD (${btc(event.amount_btc)} BTC) at ${price(event.price)}${stop}`;
}

// --- the trade ----------------------------------------------------------------------------------

const SOURCE_WORDS: Record<FeeSource, string> = {
  exchange: "the exchange's",
  estimated: "estimated: taker 0.05 % of each fill, the exchange's fee was not journaled",
  mixed: "the exchange's where journaled, else estimated at taker 0.05 %",
};

/** What a net P&L is made of (#215): "Net of fees: gross +12.40 USD, fees −8.10 USD (the
 * exchange's)". The server computes every figure; this only says them. */
export function feesWords(gross: number | null, fees: number | null, source: FeeSource | null): string {
  if (fees === null) return "Net of fees: no fill yet";
  const paid = formatPnlUsd(-fees);
  const from = source === null ? "" : ` (${SOURCE_WORDS[source]})`;
  return `Net of fees: gross ${gross === null ? DASH : formatPnlUsd(gross)}, fees ${paid}${from}`;
}

export interface TradeView {
  title: string;
  side: string;
  decided: string;
  decidedTitle: string;
  range: string;
  average: string;
  slices: string;
  pnl: string;
  pnlBtc: string;
  pnlB: string;
  /** "Net of fees: gross +12.40 USD, fees −8.10 USD (the exchange's)": the P&L's tooltip. */
  pnlTitle: string;
  tone: "gain" | "loss" | "flat" | "open";
  duration: string;
  status: string;
}

export function tradeView(trade: JournalTradeData): TradeView {
  const pnl = trade.pnl_usd;
  return {
    title: `Trade ${trade.trade_id}`,
    side: trade.side === "buy" ? "▲ Long" : "▼ Short",
    decided: `${hhmm(trade.decided_at)} ${ZONE_LABEL}`,
    decidedTitle: utcExact(trade.decided_at),
    range: `${price(trade.range_low)}–${price(trade.range_high)}`,
    average: price(trade.average_entry),
    slices: `${trade.slices} · ${usd(trade.filled_usd)} USD`,
    pnl: pnl === null ? DASH : formatPnlUsd(pnl),
    pnlBtc: trade.pnl_btc === null ? DASH : `${signed(trade.pnl_btc, 6)} BTC`,
    pnlB: trade.pnl_b_pct === null ? "% of B unknown" : formatPct(trade.pnl_b_pct),
    pnlTitle: feesWords(trade.gross_pnl_usd, trade.fees_usd, trade.fees_source),
    tone: pnl === null ? "open" : pnl > 0 ? "gain" : pnl < 0 ? "loss" : "flat",
    duration: trade.status === "open" ? "open" : duration(trade.duration_s),
    status: trade.status === "open" ? "open" : "closed",
  };
}

// --- the evidence -------------------------------------------------------------------------------

export interface EvidenceItem {
  label: string;
  value: string;
  title?: string;
}

function at(time: string | null): string {
  return time === null ? "" : ` · ${hhmm(time)} ${ZONE_LABEL}`;
}

function stopWhy(e: JournalEvidence): string {
  if (e.stop_basis === "swing" && e.stop_swing_time !== null) {
    return `swing ${e.range_side === "call" ? "high" : "low"} ${hhmm(e.stop_swing_time)} ${ZONE_LABEL}`;
  }
  if (e.stop_basis === "edge") return "the edge";
  return e.stop_reason ?? "";
}

/** The evidence panel's lines, in the order the owner reads a decision: the candle, the
 * indicators, the swings, the range, the regime, the flow, the stop, the money. A value the
 * journal did not hold at that moment reads "not journaled". */
export function evidenceItems(e: JournalEvidence): EvidenceItem[] {
  const no = "not journaled";
  const n = (v: number | null, digits = 1) => (v === null ? no : grouped(v, digits));
  const items: EvidenceItem[] = [];
  items.push({
    label: "5 min close",
    value: e.close === null ? no : `${price(e.close)}${at(e.candle_time)}`,
    title: e.candle_time === null ? undefined : `the 5-minute candle that closed ${utcExact(e.candle_time)}`,
  });
  items.push({ label: "EMA 9", value: n(e.ema9) });
  items.push({ label: "SMA 20", value: n(e.sma20) });
  items.push({ label: "VWAP", value: n(e.vwap) });
  items.push({ label: "RSI 14", value: n(e.rsi14) });
  items.push({
    label: "Swing high (5/5)",
    value: e.swing_high === null ? no : `${price(e.swing_high)}${at(e.swing_high_time)}`,
    title: e.swing_high_time === null ? undefined : `pivot candle ${utcExact(e.swing_high_time)}`,
  });
  items.push({
    label: "Swing low (5/5)",
    value: e.swing_low === null ? no : `${price(e.swing_low)}${at(e.swing_low_time)}`,
    title: e.swing_low_time === null ? undefined : `pivot candle ${utcExact(e.swing_low_time)}`,
  });
  const side = e.range_side === "call" ? "Call" : "Put";
  items.push({
    label: "Range",
    value:
      e.range_low === null || e.range_high === null
        ? no
        : `${side} ${price(e.range_low)}–${price(e.range_high)}` +
          (e.zone_low !== null && e.zone_high !== null ? ` · zone ${price(e.zone_low)}–${price(e.zone_high)}` : "") +
          (e.edge !== null ? ` · stop edge ${price(e.edge)}` : ""),
    title: "the wall range the rule used; the zone is the range and its edge (the entries' chase limit)",
  });
  const regime = e.regime === null ? no : e.regime === "positive" ? "▲ Positive gamma" : e.regime === "negative" ? "▼ Negative gamma" : `${e.regime} gamma`;
  items.push({ label: "Regime", value: `${regime}${e.flip === null ? "" : ` · flip ${price(e.flip)}`}` });
  items.push({
    label: "Flow gate",
    value:
      e.gate === null
        ? no
        : `${e.gate ? "✓ go" : "× no-go"}` +
          (e.our_volume !== null && e.their_volume !== null
            ? ` · ours ${usd(e.our_volume)} vs theirs ${usd(e.their_volume)} USD`
            : "") +
          (e.net_volume !== null ? ` · net ${signed(e.net_volume, 0)} USD` : ""),
    title: e.gate_reason ?? "the decayed aggressor volume on our side and theirs (half-life in the reason)",
  });
  items.push({
    label: "Stop",
    value: e.stop === null ? no : `${price(e.stop)}${stopWhy(e) ? ` · ${stopWhy(e)}` : ""}`,
    title: e.stop_reason ?? undefined,
  });
  // The drawdown left is in BTC since #168 (USD at the index beside it); older lines have USD only.
  const left =
    e.drawdown_left_btc !== null
      ? `${grouped(e.drawdown_left_btc, 8)} BTC` + (e.drawdown_left === null ? "" : ` (≈ ${grouped(e.drawdown_left, 2)} USD)`)
      : e.drawdown_left === null
        ? DASH
        : `${grouped(e.drawdown_left, 2)} USD`;
  items.push({
    label: "B · slice · drawdown left",
    value: e.b === null ? no : `${usd(e.b)} · ${usd(e.slice_usd)} · ${left}`,
    title: "B and the slice in USD notional; the drawdown left in BTC, as the constitution counts it (#168)",
  });
  // #247: the anchored volume profile at that 5-minute close (recorded only; older lines have none)
  items.push({
    label: "Volume profile",
    value:
      e.vp_poc === null
        ? no
        : `POC ${price(e.vp_poc)}` +
          (e.vp_node_low !== null && e.vp_node_high !== null ? ` · node ${price(e.vp_node_low)}–${price(e.vp_node_high)}` : "") +
          (e.vp_position !== null ? ` · ${positionText(e.vp_position)}` : "") +
          (e.vp_anchor_kind !== null
            ? ` · from ${anchorText({ anchor_kind: e.vp_anchor_kind, anchor_price: e.vp_anchor_price, anchor_time: e.vp_anchor_time, ranges_crossed: e.vp_ranges_crossed })}`
            : ""),
    title:
      e.vp_va_low !== null && e.vp_va_high !== null
        ? `value area (70 %) ${price(e.vp_va_low)}–${price(e.vp_va_high)}; the profile is anchored where the move started (recorded only, no rule reads it)`
        : "the profile is anchored where the move started (recorded only, no rule reads it)",
  });
  return items;
}
