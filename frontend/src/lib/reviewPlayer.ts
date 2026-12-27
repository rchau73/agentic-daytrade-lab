// The trade playback's clock (#322): plays a reviewed trade back at 1.5× to 20× on the review's
// 5 min and 30 s charts. It only moves `t`; what the charts show at `t` is `reviewAt`.
//
// - The data was loaded once (`loadReview`); nothing here calls the API.
// - The clock runs on requestAnimationFrame (a `Scheduler`, faked in the tests): each frame adds
//   speed × the real time elapsed, at most `MAX_FRAME_MS` of it.
// - Each frame costs a few binary searches (`cursorAt`). The review's store changes only when the
//   cursor does: a candle closes, the forming 5 min candle grows, an event, a walls row. Going
//   forward a few bars, the new bars are applied one by one (the charts update their last bars,
//   no full `setData`); a seek back or a long jump replaces the frame.
// - `stop()` cancels the frame: the review's hook calls it when the review goes away.
import type { CandleData, IndicatorData, TradeTargetChange } from "../schema";
import { MarketStore } from "./market";
import {
  advance,
  countAtOrBefore,
  cursorAt,
  DEFAULT_SPEED,
  eventTimes,
  logLines,
  nextEvent,
  reviewIndex,
  sameBars,
  sameMarks,
  sortedReview,
  stepTime,
  clampTime,
  type Cursor,
  type LogLine,
  type ReviewIndex,
  type Speed,
} from "./playback";
import { buildForming, frameStore, indicatorAt, REVIEW_TIMEFRAMES, reviewAt, type ReviewData, type ReviewFrame, type ReviewTimeframe } from "./tradeReview";

/** requestAnimationFrame, or a fake in the tests. */
export interface Scheduler {
  request(callback: (now: number) => void): number;
  cancel(id: number): void;
}

/** The browser's. */
export const animationFrames: Scheduler = {
  request: (callback) => window.requestAnimationFrame(callback),
  cancel: (id) => window.cancelAnimationFrame(id),
};

export interface PlayerState {
  t: number;
  playing: boolean;
  speed: Speed;
}

/** What changes only at the trade's events: the target changes and the close known at `t`, and
 * how many log lines show. */
export interface ReviewMarks {
  targets: readonly TradeTargetChange[];
  closedAt: number | null;
  lines: number;
}

/** Bars applied one by one at most; more (a long jump) replace the frame. */
export const MAX_INCREMENTAL_BARS = 8;

export class ReviewPlayer {
  readonly data: ReviewData;
  readonly store: MarketStore;
  readonly index: ReviewIndex;
  /** The trade's journal events' times, for "previous / next event". */
  readonly times: number[];
  readonly log: LogLine[];
  state: PlayerState;
  marks: ReviewMarks;
  private readonly logTimes: number[];
  private cursor: Cursor;
  private frame: number | null = null;
  private lastNow: number | null = null;
  private readonly listeners = new Set<() => void>();

  constructor(
    data: ReviewData,
    private readonly scheduler: Scheduler,
    t: number = data.window.to,
  ) {
    this.data = sortedReview(data);
    this.index = reviewIndex(this.data);
    this.times = eventTimes(this.data.review);
    this.log = logLines(this.data.review);
    this.logTimes = this.log.map((l) => l.time);
    const start = clampTime(t, data.window);
    const frame = reviewAt(this.data, start);
    this.store = frameStore(frame, data.review.asset);
    this.cursor = cursorAt(this.index, start);
    this.state = { t: start, playing: false, speed: DEFAULT_SPEED };
    this.marks = this.marksOf(frame);
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** The 30 s candles closed at `t` (the flow strip's). */
  get closed30(): number {
    return this.cursor.charts["30s"].candles;
  }

  play(): void {
    if (this.state.playing) return;
    if (this.state.t >= this.data.window.to) this.moveTo(this.data.window.from); // from the start again
    this.state = { ...this.state, playing: true };
    this.lastNow = null;
    this.frame = this.scheduler.request(this.tick);
    this.emit();
  }

  pause(): void {
    this.cancel();
    if (!this.state.playing) return;
    this.state = { ...this.state, playing: false };
    this.emit();
  }

  toggle(): void {
    if (this.state.playing) this.pause();
    else this.play();
  }

  setSpeed(speed: Speed): void {
    this.state = { ...this.state, speed };
    this.emit();
  }

  /** The scrubber: to `t`, playing on if it was. */
  seek(t: number): void {
    this.lastNow = null;
    this.moveTo(clampTime(t, this.data.window));
    this.emit();
  }

  /** One 30 s candle back or forward (pauses). */
  step(direction: 1 | -1): void {
    this.pause();
    this.seek(stepTime(this.state.t, direction, this.data.window));
  }

  /** The previous or next journal event (pauses); false when there is none. */
  jump(direction: 1 | -1): boolean {
    const at = nextEvent(this.times, this.state.t, direction);
    if (at === null) return false;
    this.pause();
    this.seek(at);
    return true;
  }

  /** Leaving the review: the clock stops. */
  stop(): void {
    this.pause();
  }

  private cancel(): void {
    if (this.frame !== null) this.scheduler.cancel(this.frame);
    this.frame = null;
  }

  private readonly tick = (now: number): void => {
    this.frame = null;
    if (!this.state.playing) return;
    const elapsed = this.lastNow === null ? 0 : now - this.lastNow;
    this.lastNow = now;
    const end = this.data.window.to;
    this.moveTo(advance(this.state.t, elapsed, this.state.speed, end));
    if (this.state.t >= end) this.state = { ...this.state, playing: false };
    else this.frame = this.scheduler.request(this.tick);
    this.emit();
  };

  private moveTo(t: number): void {
    const next = cursorAt(this.index, t);
    this.apply(this.cursor, next);
    this.cursor = next;
    this.state = { ...this.state, t };
  }

  /** The store from one cursor to the next: only what changed. */
  private apply(prev: Cursor, next: Cursor): void {
    const forward = next.t >= prev.t;
    let frame: ReviewFrame | null = null;
    const full = (): ReviewFrame => (frame ??= reviewAt(this.data, next.t));
    for (const tf of REVIEW_TIMEFRAMES) {
      if (sameBars(prev, next, tf)) continue;
      if (!forward || !this.applyBars(prev, next, tf)) this.store.replaceHistory(full().candles[tf]);
    }
    if (next.walls !== prev.walls) this.store.replaceWalls(this.data.walls.walls.slice(0, next.walls));
    if (next.events !== prev.events) this.store.replaceTradeEvents(this.data.review.events.slice(0, next.events));
    if (!sameMarks(prev, next)) this.marks = this.marksOf(full());
  }

  /** Forward by a few bars: each new bar applied as the live stream would (the charts update
   * their last bars). False when there are too many: the caller replaces the frame. */
  private applyBars(prev: Cursor, next: Cursor, tf: ReviewTimeframe): boolean {
    const p = prev.charts[tf];
    const n = next.charts[tf];
    if (
      n.candles - p.candles > MAX_INCREMENTAL_BARS ||
      n.indicators - p.indicators > MAX_INCREMENTAL_BARS ||
      n.swings - p.swings > MAX_INCREMENTAL_BARS
    ) {
      return false;
    }
    const history = this.data.candles[tf];
    for (let i = p.candles; i < n.candles; i++) this.candle(history.candles[i]);
    for (let i = p.indicators; i < n.indicators; i++) this.indicator(history.indicators[i], tf, next.t);
    const swings = this.index.charts[tf].swings;
    for (let k = p.swings; k < n.swings; k++) {
      const at = swings[k]?.index;
      if (at !== undefined && at < n.indicators) this.indicator(history.indicators[at], tf, next.t);
    }
    const forming = next.forming;
    if (tf === "5m" && forming) {
      const five = history.candles[forming.index];
      const built = five ? buildForming(five, this.data.candles["30s"].candles.slice(forming.from, forming.to)) : null;
      if (built) this.candle(built);
    }
    return true;
  }

  private candle(data: CandleData | undefined): void {
    if (!data) return;
    const asset = this.data.review.asset;
    this.store.apply({ v: 1, type: "candle", asset, ts: data.start, data }, 0);
  }

  private indicator(data: IndicatorData | undefined, tf: ReviewTimeframe, t: number): void {
    if (!data) return;
    const asset = this.data.review.asset;
    this.store.apply({ v: 1, type: "indicator", asset, ts: data.start, data: indicatorAt(data, tf, t) }, 0);
  }

  private marksOf(frame: ReviewFrame): ReviewMarks {
    return { targets: frame.targets, closedAt: frame.closedAt, lines: countAtOrBefore(this.logTimes, frame.t) };
  }

  private emit(): void {
    for (const listener of this.listeners) listener();
  }
}
