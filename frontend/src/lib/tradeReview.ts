// The Overview's trade review (#321): a trade clicked on the Performance page freezes the 5 min
// and 30 s charts on it. Pure, so it is unit-tested without a page: the URL, the window, the
// one load, and the frame "as of a time".
//
// The review is loaded ONCE into one structure (`ReviewData`): the trade's journal events and
// target changes (`GET /api/trade-review`), both charts' candles and indicators for the window
// (`GET /api/candles?from=&to=`), the walls of the window (`GET /api/walls?from=&to=`) and the
// volume profile as it stood at the first fill (`GET /api/volume-profile?at=`). Everything the
// charts draw comes from `reviewAt(data, t)`: the candles, indicators, walls, markers, stops and
// targets known at `t`. The review calls it with `t` = the window's end; a later playback (the
// story after #321) moves `t` without loading anything again.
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

/** The charts a review freezes (the ones that draw the bot's trade, #136). */
export const REVIEW_TIMEFRAMES = ["5m", "30s"] as const;
export type ReviewTimeframe = (typeof REVIEW_TIMEFRAMES)[number];

/** The window: an hour before the first fill (or the decision), 30 min after the close. */
export const BEFORE_S = 3600;
export const AFTER_S = 1800;
/** The 5 min chart loads a little more around it, to pan to (the frame still opens on the window). */
export const LOAD_MARGIN_S: Record<ReviewTimeframe, number> = { "5m": 2 * 3600, "30s": 0 };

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

/** The candles and indicators that started before `t`: nothing after it, no gap filled. */
function historyAt(history: CandleHistory, t: number): CandleHistory {
  const before = (x: CandleData | IndicatorData) => toTime(x.start) < t;
  return { ...history, candles: history.candles.filter(before), indicators: history.indicators.filter(before) };
}

/** The one "as of `t`" function: the candles, indicators, walls, marks and target changes known
 * at `t`. #321 calls it with the window's end. */
export function reviewAt(data: ReviewData, t: number): ReviewFrame {
  const closed = data.review.closed_at === null ? null : toTime(data.review.closed_at);
  return {
    t,
    candles: { "5m": historyAt(data.candles["5m"], t), "30s": historyAt(data.candles["30s"], t) },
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
    "the 5 min and 30 s charts are frozen on it; the rest of the page is live",
    missing.length ? `no ${missing.join(" or ")} candles kept for this window (the monitor keeps 7 days)` : null,
    "the day σ lines are not drawn (no history)",
    data.profile?.found ? "volume profile as of the first fill" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}
