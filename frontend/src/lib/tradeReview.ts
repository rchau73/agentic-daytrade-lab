// The Overview's trade review (#321): a trade clicked on the Performance page freezes the 5 min
// and 30 s charts on it. Pure, so it is unit-tested without a page: the URL, the window, the
// one load, and the frame "as of a time".
//
// The review is loaded ONCE into one structure (`ReviewData`): the trade's journal events and
// target changes (`GET /api/trade-review`), both charts' candles and indicators for the window
// (`GET /api/candles?from=&to=`), the walls of the window (`GET /api/walls?from=&to=`) and the
// volume profile as it stood at the first fill (`GET /api/volume-profile?at=`). Everything the
// charts draw comes from `reviewAt(data, t)`: the candles, indicators, walls, markers, stops and
// targets known at `t`. The review opens with `t` = the window's end; the playback (#322,
// `lib/reviewPlayer.ts`) only moves `t`, without loading anything again.
//
// "Known at `t`" (#322): a candle shows once it closed (start + its step ≤ `t`), with its stored
// indicators; the 5 min candle still forming at `t` is built from the 30 s candles already closed
// inside it (no 1 s bars are served), with no indicator; a swing shows only once the candles that
// confirm it closed. Nothing from after `t` leaks into the frame.
//
// Missing candles stay missing: the frame only cuts what the server sent, never fills a gap.
import type {
  CandleData,
  CandleHistory,
  IndicatorData,
  TradeEventData,
  TradeReview,
  TradeTargetChange,
  VolumeProfileData,
  WallsData,
  WallsHistory,
} from "../schema";
import { MarketStore } from "./market";
import { toTime } from "./messages";
import { dayTime, ZONE_LABEL } from "./time";
import { takenOverAt } from "./takeover";

/** The charts a review freezes (the ones that draw the bot's trade, #136). */
export const REVIEW_TIMEFRAMES = ["5m", "30s"] as const;
export type ReviewTimeframe = (typeof REVIEW_TIMEFRAMES)[number];

/** The window: an hour before the first fill (or the decision), 30 min after the close. */
export const BEFORE_S = 3600;
export const AFTER_S = 1800;
/** The 5 min chart loads a little more around it, to pan to (the frame still opens on the window);
 * the 30 s chart one 5 min candle more, so the 5 min candle forming at the window's start is
 * built whole (#322). */
export const LOAD_MARGIN_S: Record<ReviewTimeframe, number> = { "5m": 2 * 3600, "30s": 300 };
/** Each review chart's candle, in seconds. */
export const STEP_S: Record<ReviewTimeframe, number> = { "5m": 300, "30s": 30 };
/** The candles after a swing that confirm it (`IndicatorData.swing`: 5 on 5 min, 2 on 30 s). */
export const SWING_LAG: Record<ReviewTimeframe, number> = { "5m": 5, "30s": 2 };

const TRADE_ID = /^\d{1,20}$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** The trade a URL asks to review: `/?trade=5994410&date=2026-12-27` (the day it closed, UTC). */
export interface ReviewRef {
  trade: string;
  day: string;
}

/** The review a URL's query asks for; null for none, or for one that is not well formed. */
export function reviewOf(search: string): ReviewRef | null {
  const params = new URLSearchParams(search);
  const trade = params.get("trade");
  const day = params.get("date");
  if (!trade || !day || !TRADE_ID.test(trade) || !DAY.test(day)) return null;
  return { trade, day };
}

/** The Overview's URL reviewing a trade: shareable, and Back returns where it came from. */
export function reviewUrl(ref: ReviewRef): string {
  return `/?${new URLSearchParams({ trade: ref.trade, date: ref.day }).toString()}`;
}

/** The window in UTC seconds: [first fill or decision − 1 h, close or last fill + 30 min). */
export function reviewWindow(r: TradeReview): { from: number; to: number } | null {
  const start = r.first_fill ?? r.decided_at ?? r.events[0]?.time ?? null;
  const end = r.closed_at ?? r.last_fill ?? r.events.at(-1)?.time ?? start;
  if (start === null || end === null) return null;
  return { from: toTime(start) - BEFORE_S, to: Math.max(toTime(end), toTime(start)) + AFTER_S };
}

/** Everything a review draws, loaded once. */
export interface ReviewData {
  review: TradeReview;
  window: { from: number; to: number };
  candles: Record<ReviewTimeframe, CandleHistory>;
  walls: WallsHistory;
  /** The anchored volume profile at the first fill; null when it could not be read. */
  profile: VolumeProfileData | null;
}

/** What the charts draw at `t` (UTC seconds). */
export interface ReviewFrame {
  t: number;
  candles: Record<ReviewTimeframe, CandleHistory>;
  walls: WallsData[];
  events: TradeEventData[];
  targets: TradeTargetChange[];
  /** The trade's close, once `t` reached it; else null. */
  closedAt: number | null;
}

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

/** When a candle (or its indicator) is known: at its close. */
export function closesAt(start: string, tf: ReviewTimeframe): number {
  return toTime(start) + STEP_S[tf];
}

/** When an indicator's swing is known: once the candles confirming it closed. */
export function swingKnownAt(start: string, tf: ReviewTimeframe): number {
  return toTime(start) + (SWING_LAG[tf] + 1) * STEP_S[tf];
}

/** An indicator as known at `t`: its swing hidden until confirmed. */
export function indicatorAt(indicator: IndicatorData, tf: ReviewTimeframe, t: number): IndicatorData {
  return indicator.swing !== null && swingKnownAt(indicator.start, tf) > t ? { ...indicator, swing: null } : indicator;
}

/** The 5 min candle forming at `t`, built from the 30 s candles closed inside it: open of the
 * first, high and low of all, close of the last, volumes summed; null when none closed yet, or
 * when the server has no 5 min candle there (a gap stays a gap). */
export function formingCandle(fives: readonly CandleData[], thirties: readonly CandleData[], t: number): CandleData | null {
  const five = fives.find((c) => toTime(c.start) < t && t < closesAt(c.start, "5m"));
  if (!five) return null;
  const from = toTime(five.start);
  const inside = thirties.filter((c) => toTime(c.start) >= from && closesAt(c.start, "30s") <= t && toTime(c.start) < from + STEP_S["5m"]);
  return buildForming(five, inside);
}

/** The forming candle from its closed 30 s candles, oldest first (null for none). */
export function buildForming(five: CandleData, inside: readonly CandleData[]): CandleData | null {
  const first = inside[0];
  const last = inside.at(-1);
  if (!first || !last) return null;
  let high = -Infinity;
  let low = Infinity;
  let volume = 0;
  let buy = 0;
  let sell = 0;
  let btc = 0;
  for (const c of inside) {
    high = Math.max(high, c.high);
    low = Math.min(low, c.low);
    volume += c.volume;
    buy += c.buy_volume;
    sell += c.sell_volume;
    btc += c.volume_btc;
  }
  return {
    tf: five.tf,
    start: five.start,
    open: first.open,
    high,
    low,
    close: last.close,
    volume,
    buy_volume: buy,
    sell_volume: sell,
    volume_btc: btc,
    closed: false,
  };
}

/** The closed candles and their indicators at `t` (swings as known then): nothing after it, no
 * gap filled. */
function historyAt(history: CandleHistory, tf: ReviewTimeframe, t: number): CandleHistory {
  return {
    ...history,
    candles: history.candles.filter((c) => closesAt(c.start, tf) <= t),
    indicators: history.indicators.filter((i) => closesAt(i.start, tf) <= t).map((i) => indicatorAt(i, tf, t)),
  };
}

/** The one "as of `t`" function: the candles, indicators, walls, marks and target changes known
 * at `t`. The review opens at the window's end; the playback (#322) moves `t`. */
export function reviewAt(data: ReviewData, t: number): ReviewFrame {
  const closed = data.review.closed_at === null ? null : toTime(data.review.closed_at);
  const five = historyAt(data.candles["5m"], "5m", t);
  const forming = formingCandle(data.candles["5m"].candles, data.candles["30s"].candles, t);
  return {
    t,
    candles: {
      "5m": forming ? { ...five, candles: [...five.candles, forming] } : five,
      "30s": historyAt(data.candles["30s"], "30s", t),
    },
    walls: data.walls.walls.filter((w) => toTime(w.computed_at) <= t),
    events: data.review.events.filter((e) => toTime(e.time) <= t),
    targets: data.review.targets.filter((c) => toTime(c.time) <= t),
    closedAt: closed !== null && closed <= t ? closed : null,
  };
}

/** A store for the charts holding one frame: the charts read it as they read the live one, but
 * nothing streams into it. */
export function frameStore(frame: ReviewFrame, asset: string): MarketStore {
  const store = new MarketStore();
  store.asset = asset;
  for (const tf of REVIEW_TIMEFRAMES) store.loadHistory(frame.candles[tf]);
  store.loadWalls({ asset, walls: frame.walls });
  const ts = iso(frame.t);
  for (const data of frame.events) store.apply({ v: 1, type: "trade_event", asset, ts, data }, 0);
  store.apply({ v: 1, type: "open_trade", asset, ts, data: null }, 0);
  return store;
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`GET ${url}: ${response.status}`);
  return (await response.json()) as T;
}

/** The one load of a review: the trade, then its window's candles, walls and volume profile. */
export async function loadReview(ref: ReviewRef, signal?: AbortSignal): Promise<ReviewData> {
  const query = new URLSearchParams({ trade: ref.trade, date: ref.day }).toString();
  const review = await getJson<TradeReview>(`/api/trade-review?${query}`, signal);
  if (!review.found) throw new Error(`no line of trade ${ref.trade} in the journal around ${ref.day}`);
  const window = reviewWindow(review);
  if (!window) throw new Error(`trade ${ref.trade} has no time to show`);
  const candles = (tf: ReviewTimeframe) => {
    const q = new URLSearchParams({
      tf,
      from: iso(window.from - LOAD_MARGIN_S[tf]),
      to: iso(window.to + LOAD_MARGIN_S[tf]),
    });
    return getJson<CandleHistory>(`/api/candles?${q.toString()}`, signal);
  };
  const wallsQuery = new URLSearchParams({ from: iso(window.from), to: iso(window.to) }).toString();
  const at = review.first_fill ?? review.decided_at;
  const profile = at
    ? getJson<VolumeProfileData>(`/api/volume-profile?${new URLSearchParams({ at }).toString()}`, signal).catch(
        (error: unknown) => {
          console.warn(error); // drawn only: the review goes on without it
          return null;
        },
      )
    : Promise.resolve(null);
  const [c5, c30, walls, vp] = await Promise.all([
    candles("5m"),
    candles("30s"),
    getJson<WallsHistory>(`/api/walls?${wallsQuery}`, signal),
    profile,
  ]);
  return { review, window, candles: { "5m": c5, "30s": c30 }, walls, profile: vp };
}

/** The banner's title: "Reviewing trade 5994517 · 27/12 04:05 BRT". */
export function reviewTitle(r: TradeReview): string {
  const at = r.first_fill ?? r.decided_at;
  return `Reviewing trade ${r.trade_id}${at ? ` · ${dayTime(at)} ${ZONE_LABEL}` : ""}`;
}

/** The banner's detail: the side, the span in BRT, and what is not shown. */
export function reviewDetail(data: ReviewData): string {
  const r = data.review;
  const side = r.side === "buy" ? "Long" : r.side === "sell" ? "Short" : "Side unknown";
  const from = r.first_fill ?? r.decided_at;
  const to = r.closed_at ?? r.last_fill;
  const span = from ? `${dayTime(from, true)}${to ? ` – ${dayTime(to, true)}` : " – not closed"} ${ZONE_LABEL}` : "";
  const missing = REVIEW_TIMEFRAMES.filter((tf) => data.candles[tf].candles.length === 0).map((tf) =>
    tf === "5m" ? "5 min" : "30 s",
  );
  return [
    r.mode === "test" ? "Test trade" : null,
    side,
    span,
    // PRD E9: the owner took it over; it stays in the bot's book
    r.taken_over_at ? `${takenOverAt(r.taken_over_at)}${r.taken_over_reason ? ` (${r.taken_over_reason})` : ""}` : null,
    "the 5 min and 30 s charts, the DOM and the tapes replay it; the rest of the page is live",
    missing.length ? `no ${missing.join(" or ")} candles kept for this window (the monitor keeps 7 days)` : null,
    "the day σ lines are not drawn (no history)",
    data.profile?.found ? "volume profile as of the first fill" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}
