// The top bar's stream, `WS /ws/account` (#30): the account and the gamma regime. (The day's range
// card reads #28's `sigma` message on `/ws/market`.)
// The server computes B, the P&L in B and the limits with the constitution (ADR 0008: the browser
// does no trading arithmetic); this file only turns its numbers into words, meters and colours.
import {
  SCHEMA_VERSION,
  type AccountData,
  type AccountStreamMessage,
  type RegimeData,
} from "../schema";
import type { ParsedAs } from "./connection";
import { bothZones, BOOKS_RESET, dayTime, hhmm, utcExact, WEEK_RESET, ZONE_LABEL } from "./time";

const MINUS = "−";
/** From this share of a loss limit the meter turns amber (handoff "Bad day"). */
export const WARN_AT = 0.75;

// --- formatting -------------------------------------------------------------------------------

function grouped(value: number, digits: number): string {
  return value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** "−150.00", "+12.30", "0.00": a real minus sign, and a plus on gains. */
export function signed(value: number, digits = 2): string {
  const text = grouped(Math.abs(value), digits);
  if (Number(text.replace(/,/g, "")) === 0) return grouped(0, digits);
  return `${value < 0 ? MINUS : "+"}${text}`;
}

/** A P&L in USD: "−150.00 USD". */
export function formatPnlUsd(value: number): string {
  return `${signed(value)} USD`;
}

/** A P&L in B: "−0.75 B". */
export function formatB(value: number): string {
  return `${signed(value)} B`;
}

/** A limit in B, as the constitution states it: "−1 B", "+2 B" (decimals only when needed). */
export function formatLimit(value: number): string {
  return `${signed(value, Number.isInteger(value) ? 0 : 2)} B`;
}

/** An amount of money: "1,034.50 USD". */
export function formatUsd(value: number): string {
  return `${grouped(value, 2)} USD`;
}

/** A price level: "99,100". */
export function formatPrice(value: number): string {
  return grouped(value, 0);
}

/** A whole percent, rounded down so "75 %" is never shown before the 75 % mark is reached. */
function percentOf(share: number): number {
  return Math.max(0, Math.floor(share * 100 + 1e-9));
}

// --- the P&L meters ------------------------------------------------------------------------------

export type MeterState = "unavailable" | "gain" | "target" | "loss" | "warn" | "limit";

export interface MeterView {
  state: MeterState;
  usd: string | null;
  b: string | null;
  /** The text state (handoff): "21 % of the daily target", "⚠ 75 % of the daily loss limit"… */
  text: string;
  min: number;
  max: number;
  minLabel: string;
  maxLabel: string;
  /** Where the value and zero sit on the meter, 0…1 from the loss end. */
  position: number;
  zero: number;
  ariaLabel: string;
}

interface MeterInput {
  pnl: number | null;
  pnlB: number | null;
  limit: number;
  goal: number | null;
  limitReached: boolean | null;
}

function meter(
  input: MeterInput,
  words: {
    period: string;
    limit: string;
    goal: string;
    goalName: string;
    limitText: string;
    goalText: string;
  },
): MeterView {
  const min = -input.limit;
  const max = input.goal ?? input.limit;
  const minLabel = `loss limit ${formatLimit(min)}`;
  const maxLabel = input.goal === null ? formatLimit(max) : `${words.goal} ${formatLimit(max)}`;
  const zero = -min / (max - min);
  if (input.pnl === null || input.pnlB === null) {
    return {
      state: "unavailable",
      usd: input.pnl === null ? null : formatPnlUsd(input.pnl),
      b: null,
      text: `Unavailable: no ${words.period.toLowerCase()} P&L in B yet`,
      min,
      max,
      minLabel,
      maxLabel,
      position: zero,
      zero,
      ariaLabel: `${words.period} P&L unavailable`,
    };
  }
  const value = input.pnlB;
  let state: MeterState;
  let text: string;
  if (value < 0) {
    const share = -value / input.limit;
    if (input.limitReached === true || share >= 1) {
      state = "limit";
      text = words.limitText;
    } else if (share >= WARN_AT) {
      state = "warn";
      text = `⚠ ${percentOf(share)} % of the ${words.limit}`;
    } else {
      state = "loss";
      text = `${percentOf(share)} % of the ${words.limit}`;
    }
  } else {
    const share = value / max;
    if (input.goal !== null && share >= 1) {
      state = "target";
      text = words.goalText;
    } else {
      state = "gain";
      text =
        input.goal === null
          ? `${percentOf(share)} % of ${formatLimit(max)}`
          : `${percentOf(share)} % of the ${words.goalName}`;
    }
  }
  const usd = formatPnlUsd(input.pnl);
  const b = formatB(value);
  return {
    state,
    usd,
    b,
    text,
    min,
    max,
    minLabel,
    maxLabel,
    position: Math.min(1, Math.max(0, (value - min) / (max - min))),
    zero,
    ariaLabel: `${words.period} P&L ${usd}, ${b}: ${text}. Meter from ${formatLimit(min)} to ${formatLimit(max)}.`,
  };
}

/** The day's meter, −1 B…+2 B (C3, C4). */
export function dayMeter(account: AccountData | null): MeterView {
  return meter(
    {
      pnl: account?.day_pnl ?? null,
      pnlB: account?.day_pnl_b ?? null,
      limit: account?.day_limit ?? 1,
      goal: account?.day_target ?? 2,
      limitReached: account?.day_limit_reached ?? null,
    },
    {
      period: "Day",
      limit: "daily loss limit",
      goal: "target",
      goalName: "daily target",
      limitText: `Daily loss limit reached: flat until ${BOOKS_RESET}`,
      goalText: "Daily target reached: no new trades today",
    },
  );
}

/** The week's meter, −3 B…+3 B (C5): the loss limit and the constitution's weekly goal. With no
 * goal sent, the meter's top end is the loss limit's mirror. */
export function weekMeter(account: AccountData | null): MeterView {
  return meter(
    {
      pnl: account?.week_pnl ?? null,
      pnlB: account?.week_pnl_b ?? null,
      limit: account?.week_limit ?? 3,
      goal: account?.week_goal ?? null,
      limitReached: null,
    },
    {
      period: "Week",
      limit: "weekly loss limit",
      goal: "goal",
      goalName: "weekly goal",
      limitText: `Weekly loss limit reached: no entries until ${WEEK_RESET}`,
      goalText: "Weekly goal reached",
    },
  );
}

// --- the day P&L split (#136) -----------------------------------------------------------------

export interface PnlSplitView {
  /** "Realized −12.40 USD · Open +33.10 USD", under the day's total. */
  text: string;
  /** Its two parts, "Realized −12.40 USD" and "Open +33.10 USD", so a phone can wrap between. */
  realized: string;
  open: string;
  /** The tooltip: the B shares, and why the realized part moves with the BTC price. */
  note: string;
}

/** The day P&L split into realized and open, as the server computed it (realized = day − open);
 * null when either part is unknown (no day P&L yet, or the position was not read). */
export function pnlSplit(account: AccountData | null): PnlSplitView | null {
  if (account === null || account.realized_pnl_usd === null || account.open_pnl_usd === null) return null;
  const realized = formatPnlUsd(account.realized_pnl_usd);
  const open = formatPnlUsd(account.open_pnl_usd);
  const share = (b: number | null) => (b === null ? "" : ` (${formatB(b)})`);
  return {
    text: `Realized ${realized} · Open ${open}`,
    realized: `Realized ${realized}`,
    open: `Open ${open}`,
    note:
      `Realized ${realized}${share(account.realized_pnl_b)} · Open ${open}${share(account.open_pnl_b)}. ` +
      "Open is the open position's floating P&L at the index; realized is the day P&L less open, " +
      "so it also carries the BTC price move on the balance (held in BTC, valued at the index).",
  };
}

// --- the balance -------------------------------------------------------------------------------

export interface BalanceView {
  connected: boolean;
  balance: string;
  coin: string | null;
  b: string;
  band: string;
  status: string | null;
  /** A late book (#123): "B · late, 11:39 BRT", with why in `note` (the tooltip). Null on time. */
  late: { text: string; note: string } | null;
}

/** A late book (#123): the books service missed 00:00 UTC and took the day's book later. */
export function lateBook(account: AccountData | null): { text: string; note: string } | null {
  if (account === null || !account.book_late || account.book_taken_at === null) return null;
  const at = `${hhmm(account.book_taken_at)} ${ZONE_LABEL}`;
  return {
    text: `B · late, ${at}`,
    note:
      `Book taken late: the books service missed ${BOOKS_RESET} (not running, or no account read). ` +
      `B and the day's P&L count from the balance at ${at}; ` +
      `what happened before ${at} is not in the day's P&L.`,
  };
}

export function balanceView(account: AccountData | null): BalanceView {
  if (account === null) {
    return {
      connected: false,
      balance: "–",
      coin: null,
      b: "B –",
      band: "",
      status: "Waiting for the account…",
      late: null,
    };
  }
  const balance =
    account.balance !== null
      ? formatUsd(account.balance)
      : account.balance_coin !== null
        ? `${account.balance_coin.toFixed(4)} ${account.currency}`
        : "–";
  return {
    connected: account.connected,
    balance: account.connected ? balance : "account not connected",
    coin:
      account.balance !== null && account.balance_coin !== null
        ? `${account.balance_coin.toFixed(4)} ${account.currency}`
        : null,
    b: account.b === null ? "B unavailable" : `B ${formatUsd(account.b)}`,
    band: account.band_pct === null ? "DVOL band unavailable" : `${Math.round(account.band_pct * 100)} % DVOL band`,
    status: account.status,
    late: lateBook(account),
  };
}

// --- the gamma regime --------------------------------------------------------------------------

export type RegimeTone = "positive" | "negative" | "neutral" | "unknown";

export interface RegimeView {
  tone: RegimeTone;
  label: string;
  flip: string | null;
  spot: string | null;
  meaning: string;
  /** "0DTE expiry 05:00 BRT (08:00 UTC)": the bot's rule in both zones (#114). */
  expiry: string | null;
  /** When the walls behind the regime were computed: "18/12 11:00 BRT", exact UTC in `title`. */
  computedAt: { text: string; utc: string } | null;
}

const MEANING: Record<Exclude<RegimeTone, "unknown">, string> = {
  positive: "Dealers damp the moves: the wall ranges tend to hold.",
  negative: "Dealers chase the moves: ranges break more easily.",
  neutral: "Little dealer gamma near the price: no pull either way.",
};
const LABEL: Record<Exclude<RegimeTone, "unknown">, string> = {
  positive: "▲ POSITIVE",
  negative: "▼ NEGATIVE",
  neutral: "◆ NEUTRAL",
};

export function regimeView(regime: RegimeData | null): RegimeView {
  if (regime === null || regime.regime === null) {
    return {
      tone: "unknown",
      label: "Unknown",
      flip: null,
      spot: null,
      meaning: regime?.reason ?? "No walls yet.",
      expiry: null,
      computedAt: null,
    };
  }
  let spot: string | null = null;
  if (regime.distance !== null && regime.distance_pct !== null) {
    const away = Math.round(Math.abs(regime.distance));
    spot =
      away === 0
        ? "spot at the flip"
        : `spot ${grouped(away, 0)} ${regime.distance < 0 ? "below" : "above"} the flip (${signed(regime.distance_pct)} %)`;
  }
  return {
    tone: regime.regime,
    label: LABEL[regime.regime],
    flip: regime.flip === null ? "no flip: the profile never crosses zero" : `flip ${formatPrice(regime.flip)}`,
    spot,
    meaning: MEANING[regime.regime],
    expiry: regime.expiry === null ? null : `0DTE expiry ${bothZones(regime.expiry)}`,
    computedAt:
      regime.computed_at === null
        ? null
        : { text: `${dayTime(regime.computed_at)} ${ZONE_LABEL}`, utc: utcExact(regime.computed_at) },
  };
}

// --- the store and the parser ------------------------------------------------------------------

type Listener = () => void;

export interface AccountLink {
  state: "connecting" | "open" | "lost";
}

/** One store for `WS /ws/account` (ADR 0008: one store per stream). */
export class AccountStore {
  account: AccountData | null = null;
  regime: RegimeData | null = null;
  link: AccountLink = { state: "connecting" };
  revision = 0;
  private listeners = new Set<Listener>();

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  apply(message: AccountStreamMessage): void {
    if (message.type === "account") this.account = message.data;
    else this.regime = message.data;
    this.changed();
  }

  setLink(link: AccountLink): void {
    this.link = link;
    this.changed();
  }

  private changed(): void {
    this.revision += 1;
    for (const listener of this.listeners) listener();
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
const num = (v: unknown): boolean => typeof v === "number" && Number.isFinite(v);
const numOrNull = (v: unknown): boolean => v === null || num(v);
const strOrNull = (v: unknown): boolean => v === null || typeof v === "string";

function isAccount(d: Record<string, unknown>): boolean {
  return (
    typeof d.connected === "boolean" &&
    typeof d.currency === "string" &&
    ["status", "environment", "as_of"].every((k) => strOrNull(d[k])) &&
    [
      "balance",
      "balance_coin",
      "b",
      "band_pct",
      "day_pnl",
      "week_pnl",
      "day_pnl_b",
      "week_pnl_b",
      "week_goal",
      "open_pnl_usd",
      "realized_pnl_usd",
      "open_pnl_b",
      "realized_pnl_b",
    ].every((k) => numOrNull(d[k])) &&
    ["day_limit", "day_target", "week_limit"].every((k) => num(d[k]) && (d[k] as number) > 0) &&
    (d.day_limit_reached === null || typeof d.day_limit_reached === "boolean") &&
    typeof d.book_late === "boolean" &&
    strOrNull(d.book_taken_at) &&
    Array.isArray(d.missing) &&
    Array.isArray(d.flags)
  );
}

function isRegime(d: Record<string, unknown>): boolean {
  return (
    [null, "positive", "negative", "neutral"].includes(d.regime as string | null) &&
    ["flip", "spot", "distance", "distance_pct"].every((k) => numOrNull(d[k])) &&
    ["computed_at", "expiry", "reason"].every((k) => strOrNull(d[k]))
  );
}

const CHECKS: Record<AccountStreamMessage["type"], (d: Record<string, unknown>) => boolean> = {
  account: isAccount,
  regime: isRegime,
};

export function parseAccountMessage(text: string): ParsedAs<AccountStreamMessage> {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { ok: false, reason: "malformed", detail: "not JSON" };
  }
  if (!isObject(raw)) return { ok: false, reason: "malformed", detail: "not an object" };
  if (raw.v !== SCHEMA_VERSION) return { ok: false, reason: "version", detail: `schema version ${String(raw.v)}` };
  if (typeof raw.asset !== "string" || typeof raw.ts !== "string" || !isObject(raw.data)) {
    return { ok: false, reason: "malformed", detail: "no asset, ts or data" };
  }
  const type = raw.type as AccountStreamMessage["type"];
  const check = CHECKS[type] as ((d: Record<string, unknown>) => boolean) | undefined;
  if (check === undefined) return { ok: false, reason: "unknown-type", detail: String(raw.type) };
  if (!check(raw.data)) return { ok: false, reason: "malformed", detail: `bad ${type} data` };
  return { ok: true, message: raw as unknown as AccountStreamMessage };
}
