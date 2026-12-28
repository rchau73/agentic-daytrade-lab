// #410: the candle countdown badge on every price chart: the time left until the forming candle
// closes and the next one starts, at the candle's UTC boundary. Pure, so the formats and the
// boundaries are unit-tested without a page; `components/CandleCountdown.tsx` draws it.
//
// The clock is never this device's: live, it is the server's (its last `freshness` time plus the
// page's monotonic time since it arrived, `serverNowMs`); in a trade's review, the playback time.

/** The badge's text when there is nothing to count (the stream is stale, no clock yet). */
export const NO_COUNTDOWN = "— —";

/** The last seconds shown in amber (the `warn` token). */
export const WARN_S = 5;

export interface Countdown {
  /** "02:41" (minutes), "0:27" (under a minute), "0:59:59" (an hour or more), or "— —". */
  text: string;
  /** In the last `WARN_S` seconds: amber. */
  warn: boolean;
}

/** The seconds left in the candle of `periodS` seconds forming at `nowMs` (ms since the epoch),
 * rounded up: it reads the full period right at the boundary ("05:00") and 1 s in its last
 * second ("00:01"), never 0. Candles start at multiples of their period in UTC. */
export function secondsLeft(nowMs: number, periodS: number): number {
  const periodMs = periodS * 1000;
  const into = ((nowMs % periodMs) + periodMs) % periodMs;
  return Math.ceil((periodMs - into) / 1000);
}

const two = (n: number) => String(n).padStart(2, "0");

/** The badge's text and colour at `nowMs`; null (no clock, or stale): "— —", not amber. */
export function countdown(nowMs: number | null, periodS: number): Countdown {
  if (nowMs === null || !Number.isFinite(nowMs) || periodS <= 0) return { text: NO_COUNTDOWN, warn: false };
  const left = secondsLeft(nowMs, periodS);
  const h = Math.floor(left / 3600);
  const m = Math.floor((left % 3600) / 60);
  const s = left % 60;
  let text: string;
  if (periodS >= 3600) text = `${h}:${two(m)}:${two(s)}`;
  else if (periodS >= 60) text = `${two(Math.floor(left / 60))}:${two(s)}`;
  else text = `${Math.floor(left / 60)}:${two(s)}`;
  return { text, warn: left <= WARN_S };
}

/** The candle's name for a screen reader: "5-minute", "30-second", "1-hour". */
export function periodWords(periodS: number): string {
  if (periodS % 3600 === 0) return `${periodS / 3600}-hour`;
  if (periodS % 60 === 0) return `${periodS / 60}-minute`;
  return `${periodS}-second`;
}

const plural = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;

/** The hidden label: "next 5-minute candle in 2 minutes 41 seconds"; null: no clock. */
export function countdownWords(nowMs: number | null, periodS: number): string | null {
  if (nowMs === null || !Number.isFinite(nowMs) || periodS <= 0) return null;
  const left = secondsLeft(nowMs, periodS);
  const parts = [
    [Math.floor(left / 3600), "hour"],
    [Math.floor((left % 3600) / 60), "minute"],
    [left % 60, "second"],
  ] as const;
  const said = parts.filter(([n]) => n > 0).map(([n, unit]) => plural(n, unit));
  return `next ${periodWords(periodS)} candle in ${said.join(" ")}`;
}

/** The server's clock now (ms since the epoch): its last `freshness` time `ts`, plus the time
 * since it arrived on this page's monotonic clock (`receivedAt`, `perfNow`: performance.now()).
 * Null before the first one. Never `Date.now()`: a phone's clock can be minutes off (ADR 0008). */
export function serverNowMs(fresh: { ts: string; receivedAt: number } | null, perfNow: number): number | null {
  if (!fresh) return null;
  const at = Date.parse(fresh.ts);
  return Number.isFinite(at) ? at + Math.max(0, perfNow - fresh.receivedAt) : null;
}

/** The logical range that shows `range`'s bars and leaves `roomPx` free right of the last one for
 * the badge, on a time scale `widthPx` wide: `k` more empty bars such that `k` bars at the new
 * spacing (`widthPx / (bars + k)`) are at least `roomPx` wide. Unchanged when the scale is not
 * wider than the room (nothing sensible fits). */
export function withRoom(range: { from: number; to: number }, widthPx: number, roomPx: number): { from: number; to: number } {
  const bars = range.to - range.from + 1;
  if (roomPx <= 0 || widthPx <= roomPx || bars <= 0) return range;
  return { from: range.from, to: range.to + (roomPx * bars) / (widthPx - roomPx) };
}
