// The top bar's stream, `WS /ws/account` (#30): the account and the gamma regime. (The day's range
// card reads #28's `sigma` message on `/ws/market`.)
// The server computes B, the P&L in % of B, the limits and the distances to them with the
// constitution and the day's book (#152; ADR 0008: the browser does no trading arithmetic); this
// file only turns its numbers into words, meters and colours. The books count in BTC (#168): the
// P&L, the meters and the distances are in BTC first, with USD at the index now as a reference.
import {
  SCHEMA_VERSION,
  type AccountData,
  type AccountStreamMessage,
  type RegimeData,
  type SizeReason,
} from "../schema";
import type { ParsedAs } from "./connection";
import { bothZones, BOOKS_RESET, dayTime, hhmm, utcExact, WEEK_RESET, ZONE_LABEL } from "./time";

const MINUS = "−";
/** From this share of a drawdown the meter turns amber (handoff "Bad day"). */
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

/** A P&L in BTC, to 5 decimals (about 0.5 USD): "−0.00610 BTC", "0.00000 BTC". */
export function formatPnlBtc(value: number, digits = 5): string {
  return `${signed(value, digits)} BTC`;
}

/** An amount of BTC, unsigned: "0.00203 BTC". */
export function formatBtc(value: number, digits = 5): string {
  return `${grouped(value, digits)} BTC`;
}

/** A USD reference beside a BTC figure: "≈ −278.88 USD". */
export function approxUsd(value: number): string {
  return `≈ ${formatPnlUsd(value)}`;
}

/** A P&L in % of B: "−0.38 % of B". */
export function formatPct(value: number): string {
  return `${signed(value)} % of B`;
}

/** A limit in % of B, as the constitution states it: "−0.5 %", "+1 %" (decimals when needed). */
export function formatLimit(value: number): string {
  return `${signed(value, Number.isInteger(value) ? 0 : 1)} %`;
}

/** B, short: "74.4K", "1.2M", "850". */
export function formatCompact(value: number): string {
  if (Math.abs(value) >= 1e6) return `${(value / 1e6).toFixed(1)}M`;
  if (Math.abs(value) >= 1e3) return `${(value / 1e3).toFixed(1)}K`;
  return grouped(value, 0);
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
  /** The P&L in BTC (#168), the figure: "−0.00610 BTC". */
  btc: string | null;
  /** Its USD reference at the index now: "≈ −278.88 USD". */
  usd: string | null;
  /** The P&L in % of B: "−0.38 % of B". */
  pct: string | null;
  /** The text state (handoff): "21 % of the daily target", "⚠ 75 % of the daily drawdown"… */
  text: string;
  /** #347: the whole percent of the target (a gain) or of the drawdown (a loss) the text states,
   * for the status strip's short form; null when unavailable. */
  share: number | null;
  /** How far the target and the drawdown are, in BTC (#168): "0.02237 BTC to the target ·
   * 0.00203 BTC to the drawdown"; null without the day's book. */
  distance: string | null;
  min: number;
  max: number;
  minLabel: string;
  maxLabel: string;
  /** Where the value and zero sit on the meter, 0…1 from the drawdown end. */
  position: number;
  zero: number;
  ariaLabel: string;
}

interface MeterInput {
  /** The P&L in BTC (#168), and its USD reference. */
  pnl: number | null;
  usd: number | null;
  pct: number | null;
  /** The drawdown and the target, in % of B (0.5 and 1 for the day). */
  limit: number;
  goal: number;
  /** The same in BTC as the day's book wrote them; the drawdown negative. */
  limitBtc: number | null;
  goalBtc: number | null;
  /** The distances in BTC. */
  toLimit: number | null;
  toGoal: number | null;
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
  const max = input.goal;
  const minLabel = `drawdown ${formatLimit(min)}`;
  const maxLabel = `${words.goal} ${formatLimit(max)}`;
  const zero = -min / (max - min);
  const distance =
    input.toGoal === null || input.toLimit === null
      ? null
      : `${formatBtc(input.toGoal)} to the ${words.goal} · ${formatBtc(input.toLimit)} to the drawdown`;
  const usd = input.usd === null ? null : approxUsd(input.usd);
  if (input.pnl === null || input.pct === null) {
    return {
      state: "unavailable",
      btc: input.pnl === null ? null : formatPnlBtc(input.pnl),
      usd,
      pct: null,
      text: `Unavailable: no ${words.period.toLowerCase()} P&L in % of B yet`,
      share: null,
      distance: null,
      min,
      max,
      minLabel,
      maxLabel,
      position: zero,
      zero,
      ariaLabel: `${words.period} P&L unavailable`,
    };
  }
  const value = input.pct;
  // The shares from the BTC figures when the book has them (to the satoshi), else from the %.
  const lossShare = input.limitBtc !== null && input.limitBtc < 0 ? input.pnl / input.limitBtc : -value / input.limit;
  const gainShare = input.goalBtc !== null && input.goalBtc > 0 ? input.pnl / input.goalBtc : value / max;
  let state: MeterState;
  let text: string;
  const share = percentOf(value < 0 ? lossShare : gainShare);
  if (value < 0) {
    if (input.limitReached === true || lossShare >= 1) {
      state = "limit";
      text = words.limitText;
    } else if (lossShare >= WARN_AT) {
      state = "warn";
      text = `⚠ ${percentOf(lossShare)} % of the ${words.limit}`;
    } else {
      state = "loss";
      text = `${percentOf(lossShare)} % of the ${words.limit}`;
    }
  } else if (gainShare >= 1) {
    state = "target";
    text = words.goalText;
  } else {
    state = "gain";
    text = `${percentOf(gainShare)} % of the ${words.goalName}`;
  }
  const btc = formatPnlBtc(input.pnl);
  const pct = formatPct(value);
  return {
    state,
    btc,
    usd,
    pct,
    text,
    share,
    distance,
    min,
    max,
    minLabel,
    maxLabel,
    position: Math.min(1, Math.max(0, (value - min) / (max - min))),
    zero,
    ariaLabel:
      `${words.period} P&L ${btc}${usd === null ? "" : ` (${usd})`}, ${pct}: ${text}.` +
      (distance === null ? "" : ` ${distance}.`) +
      ` Meter from ${formatLimit(min)} to ${formatLimit(max)} of B.`,
  };
}

/** The day's meter, −0.5 %…+1 % of B (C3, C4), in BTC (#168). */
export function dayMeter(account: AccountData | null): MeterView {
  return meter(
    {
      pnl: account?.day_pnl_btc ?? null,
      usd: account?.day_pnl ?? null,
      pct: account?.day_pnl_pct ?? null,
      limit: account?.day_limit ?? 0.5,
      goal: account?.day_target ?? 1,
      limitBtc: account?.day_limit_btc ?? null,
      goalBtc: account?.day_target_btc ?? null,
      toLimit: account?.to_day_limit_btc ?? null,
      toGoal: account?.to_day_target_btc ?? null,
      limitReached: account?.day_limit_reached ?? null,
    },
    {
      period: "Day",
      limit: "daily drawdown",
      goal: "target",
      goalName: "daily target",
      limitText: `Daily drawdown reached: flat until ${BOOKS_RESET}`,
      goalText: "Daily target reached: no new trades today",
    },
  );
}

/** The week's meter, −1.5 %…+3 % of B (C5): the drawdown and the weekly goal (reported only), in
 * BTC (#168). */
export function weekMeter(account: AccountData | null): MeterView {
  return meter(
    {
      pnl: account?.week_pnl_btc ?? null,
      usd: account?.week_pnl ?? null,
      pct: account?.week_pnl_pct ?? null,
      limit: account?.week_limit ?? 1.5,
      goal: account?.week_goal ?? 3,
      limitBtc: account?.week_limit_btc ?? null,
      goalBtc: account?.week_goal_btc ?? null,
      toLimit: account?.to_week_limit_btc ?? null,
      toGoal: account?.to_week_goal_btc ?? null,
      limitReached: null,
    },
    {
      period: "Week",
      limit: "weekly drawdown",
      goal: "goal",
      goalName: "weekly goal",
      limitText: `Weekly drawdown reached: no entries until ${WEEK_RESET}`,
      goalText: "Weekly goal reached",
    },
  );
}

// --- the day P&L split (#136) -----------------------------------------------------------------

export interface PnlSplitView {
  /** "Realized −0.00027 BTC · Open +0.00072 BTC", under the day's total. */
  text: string;
  /** Its two parts, "Realized −0.00027 BTC" and "Open +0.00072 BTC", so a phone can wrap between. */
  realized: string;
  open: string;
  /** The tooltip: the USD references, the shares of B, and how the parts are counted. */
  note: string;
}

/** The day P&L split into realized and open in BTC (#168), as the server computed it (realized =
 * day − open); null when either part is unknown (no day P&L yet, or the position was not read). */
export function pnlSplit(account: AccountData | null): PnlSplitView | null {
  if (account === null || account.realized_pnl_btc === null || account.open_pnl_btc === null) return null;
  const realized = formatPnlBtc(account.realized_pnl_btc);
  const open = formatPnlBtc(account.open_pnl_btc);
  const extra = (usd: number | null, pct: number | null) => {
    const parts = [usd === null ? null : approxUsd(usd), pct === null ? null : formatPct(pct)].filter((p) => p !== null);
    return parts.length === 0 ? "" : ` (${parts.join(", ")})`;
  };
  return {
    text: `Realized ${realized} · Open ${open}`,
    realized: `Realized ${realized}`,
    open: `Open ${open}`,
    note:
      `Realized ${realized}${extra(account.realized_pnl_usd, account.realized_pnl_pct)} · ` +
      `Open ${open}${extra(account.open_pnl_usd, account.open_pnl_pct)}. ` +
      "Open is the open position's floating P&L in BTC; realized is the day P&L less open. Both are counted " +
      "in BTC, so a move of the BTC price on the balance is in neither; USD is at the index now.",
  };
}

// --- the balance -------------------------------------------------------------------------------

export interface BalanceView {
  connected: boolean;
  balance: string;
  coin: string | null;
  /** "B 74.4K" (#152): the full trade's notional. */
  b: string;
  /** "10 % band": the DVOL margin band B is sized from. */
  band: string;
  /** The tooltip: B exact, and how it was sized. */
  bNote: string | null;
  status: string | null;
  /** A late book (#123): "B · late, 11:39 BRT", with why in `note` (the tooltip). Null on time. */
  late: { text: string; note: string } | null;
  /** Half size on a quiet day (#214): "½ size · weekend", why in `note`. Null at full size. */
  size: { text: string; note: string } | null;
}

const SIZE_REASONS: Record<SizeReason, string> = {
  weekend: "a weekend",
  holiday: "an NYSE holiday",
  "year-end": "the year-end window (24 Dec – 1 Jan)",
};

/** The day's slice size (#214, PRD v3.25 C2): shown next to B on a quiet day, null at full size. */
export function sizeView(account: AccountData | null): { text: string; note: string } | null {
  if (account === null || account.size_factor === null || account.size_factor >= 1) return null;
  const share = account.size_factor === 0.5 ? "½" : `×${account.size_factor}`;
  const divisor = Math.round(5 / account.size_factor);
  const why = account.size_reason === null ? "a quiet day" : SIZE_REASONS[account.size_reason];
  return {
    text: account.size_reason === null ? `${share} size` : `${share} size · ${account.size_reason}`,
    note:
      `Today is ${why} (UTC): each slice is B ÷ ${divisor} instead of B ÷ 5. ` +
      "The daily and weekly limits stay on the full B.",
  };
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
      bNote: null,
      status: "Waiting for the account…",
      late: null,
      size: null,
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
    b: account.b === null ? "B unavailable" : `B ${formatCompact(account.b)}`,
    band: account.margin_band_pct === null ? "band unavailable" : `${Math.round(account.margin_band_pct * 100)} % band`,
    bNote:
      account.b === null
        ? null
        : `B ${formatUsd(account.b)}: the full trade's notional, sized so its initial margin is ` +
          (account.margin_band_pct === null ? "the DVOL band's share" : `${Math.round(account.margin_band_pct * 100)} %`) +
          " of the collateral" +
          (account.im_rate === null ? "" : ` at the exchange's ${(account.im_rate * 100).toFixed(2)} % rate`) +
          (account.size_factor !== null && account.size_factor < 1
            ? `; a slice is B ÷ ${Math.round(5 / account.size_factor)} today (half size on a quiet day).`
            : "; a slice is B ÷ 5.") +
          (account.b_btc === null
            ? ""
            : ` Fixed at ${account.b_btc.toFixed(8)} BTC at the 00:00 book: the targets and drawdowns are in % of it, in BTC.`),
    status: account.status,
    late: lateBook(account),
    size: sizeView(account),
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

/** #347: no `regime` message has come yet (the account stream is connecting or lost). This is
 * not "no walls": the walls may be on the charts already, from the market stream. */
export const REGIME_WAITING = "Waiting for the account stream's gamma regime.";

export function regimeView(regime: RegimeData | null): RegimeView {
  if (regime === null || regime.regime === null) {
    return {
      tone: "unknown",
      label: "Unknown",
      flip: null,
      spot: null,
      meaning: regime?.reason ?? REGIME_WAITING,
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
      "margin_band_pct",
      "im_rate",
      "day_pnl",
      "week_pnl",
      "day_pnl_pct",
      "week_pnl_pct",
      "open_pnl_usd",
      "realized_pnl_usd",
      "open_pnl_pct",
      "realized_pnl_pct",
      "day_limit_usd",
      "day_target_usd",
      "week_limit_usd",
      "week_goal_usd",
      "to_day_target",
      "to_day_limit",
      "to_week_goal",
      "to_week_limit",
      "b_btc",
      "index_usd",
      "day_pnl_btc",
      "week_pnl_btc",
      "open_pnl_btc",
      "realized_pnl_btc",
      "day_limit_btc",
      "day_target_btc",
      "week_limit_btc",
      "week_goal_btc",
      "to_day_target_btc",
      "to_day_limit_btc",
      "to_week_goal_btc",
      "to_week_limit_btc",
      "size_factor",
    ].every((k) => numOrNull(d[k])) &&
    [null, "weekend", "holiday", "year-end"].includes(d.size_reason as string | null) &&
    ["day_limit", "day_target", "week_limit", "week_goal"].every((k) => num(d[k]) && (d[k] as number) > 0) &&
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
