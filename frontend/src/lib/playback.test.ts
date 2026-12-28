import { describe, expect, it } from "vitest";
import type { CandleData, FlowStateChange, CandleHistory, IndicatorData, TradeEventData, TradeReview, TradeTargetChange } from "../schema";
import {
  advance,
  countAtOrBefore,
  countBefore,
  cursorAt,
  eventTimes,
  flowBars,
  logLines,
  MAX_FRAME_MS,
  nextEvent,
  reviewIndex,
  stepTime,
} from "./playback";
import { ReviewPlayer, type Scheduler } from "./reviewPlayer";
import { closesAt, reviewAt, reviewWindow, type ReviewData } from "./tradeReview";

const s = (iso: string) => Date.parse(iso) / 1000;
const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

function event(kind: TradeEventData["kind"], time: string, label: string, over: Partial<TradeEventData> = {}): TradeEventData {
  return { kind, time, price: 87_000, side: "buy", label, trade_id: "5994544", amount: 200, stops: [], reason: null, mode: "counted", ...over };
}

function target(time: string, action: TradeTargetChange["action"], price: number, reason: string | null = null): TradeTargetChange {
  return { time, label: "x1", step: 1, action, price, amount: 200, levels: ["X1"], reason };
}

const REVIEW: TradeReview = {
  asset: "BTC",
  trade_id: "5994544",
  found: true,
  side: "buy",
  mode: "counted",
  rule: "close inside",
  reason: "close inside the put range",
  decided_at: "2026-12-27T07:05:00.000Z",
  first_fill: "2026-12-27T07:05:40.000Z",
  last_fill: "2026-12-27T07:12:00.000Z",
  closed_at: "2026-12-27T07:12:00.000Z",
  events: [
    event("signal", "2026-12-27T07:05:00.000Z", "Look to buy", { amount: null, reason: "close inside the put range" }),
    event("entry", "2026-12-27T07:05:40.000Z", "E1"),
    event("stop", "2026-12-27T07:05:41.000Z", "Stop", { stops: [{ price: 86_900, amount: 200 }] }),
    event("exit", "2026-12-27T07:12:00.000Z", "X1", { reason: "exit step 1" }),
  ],
  targets: [
    target("2026-12-27T07:06:00.000Z", "place", 87_100),
    target("2026-12-27T07:08:01.000Z", "move", 87_080, "the first level paying the fees"),
    target("2026-12-27T07:12:00.000Z", "fill", 87_080),
  ],
  days_read: ["2026-12-27"],
  as_of: "2026-12-27T12:00:00.000Z",
  flow_states: [],
  taken_over_at: null,
  taken_over_price: null,
  taken_over_reason: null,
};

function candle(tf: "5m" | "30s", start: number, close: number): CandleData {
  return {
    tf,
    start: iso(start),
    open: close - 1,
    high: close + 2,
    low: close - 3,
    close,
    volume: 10,
    buy_volume: 6,
    sell_volume: 4,
    volume_btc: 0.1,
    closed: true,
  };
}

function indicator(tf: "5m" | "30s", start: number, swing: IndicatorData["swing"] = null): IndicatorData {
  return { tf, start: iso(start), ema9: 1, sma20: 1, sma200: null, sma200_needs: 200, vwap: 1, vwap_p1: 1, vwap_m1: 1, vwap_p2: 1, vwap_m2: 1, rsi14: 50, delta: 0.01, swing };
}

const T0 = s("2026-12-27T06:00:00Z");
// 5 min candles 06:00–07:55 (07:30 missing); 30 s candles 06:00:00–07:59:30 (07:06:30 missing)
const FIVES = Array.from({ length: 24 }, (_, i) => T0 + i * 300).filter((t) => t !== s("2026-12-27T07:30:00Z"));
const THIRTIES = Array.from({ length: 240 }, (_, i) => T0 + i * 30).filter((t) => t !== s("2026-12-27T07:06:30Z"));

function history(tf: "5m" | "30s", starts: number[]): CandleHistory {
  return {
    asset: "BTC",
    tf,
    candles: starts.map((t, i) => candle(tf, t, 87_000 + i)),
    // a swing on every 7th candle, known SWING_LAG candles later
    indicators: starts.map((t, i) => indicator(tf, t, i % 7 === 3 ? "high" : null)),
  };
}

const DATA: ReviewData = {
  review: REVIEW,
  window: reviewWindow(REVIEW)!,
  candles: { "5m": history("5m", FIVES), "30s": history("30s", THIRTIES) },
  walls: { asset: "BTC", walls: [] },
  profile: null,
};

/** A scheduler run by hand: each `frame(now)` runs the callback requested last. */
function fakeFrames() {
  let pending: ((now: number) => void) | null = null;
  let next = 1;
  const cancelled: number[] = [];
  const scheduler: Scheduler = {
    request: (callback) => {
      pending = callback;
      return next++;
    },
    cancel: (id) => {
      cancelled.push(id);
      pending = null;
    },
  };
  return {
    scheduler,
    cancelled,
    pending: () => pending !== null,
    frame: (now: number) => {
      const run = pending;
      pending = null;
      run?.(now);
    },
  };
}

describe("the playback clock (#322)", () => {
  it("adds speed × the real time elapsed", () => {
    expect(advance(1000, 100, 10, 5000)).toBe(1001);
    expect(advance(1000, 200, 1.5, 5000)).toBeCloseTo(1000.3);
    expect(advance(1000, 100, 20, 5000)).toBe(1002);
  });

  it("never passes the window's end, never goes back, never jumps after a hidden tab", () => {
    expect(advance(4999, 200, 20, 5000)).toBe(5000);
    expect(advance(1000, -50, 10, 5000)).toBe(1000);
    expect(advance(1000, 60_000, 10, 5000)).toBe(1000 + (MAX_FRAME_MS / 1000) * 10);
  });

  it("plays 10 s of market time per second at 10×, on animation frames", () => {
    const frames = fakeFrames();
    const player = new ReviewPlayer(DATA, frames.scheduler, DATA.window.from);
    player.setSpeed(10);
    player.play();
    for (let now = 0; now <= 1000; now += 16) frames.frame(now); // ~60 frames a second
    expect(player.state.t - DATA.window.from).toBeCloseTo(9.92, 3); // the first frame only starts the clock
    expect(player.state.playing).toBe(true);
  });

  it("stops at the window's end, and plays again from the start", () => {
    const frames = fakeFrames();
    const player = new ReviewPlayer(DATA, frames.scheduler, DATA.window.to - 1);
    player.setSpeed(20);
    player.play();
    frames.frame(0);
    frames.frame(100);
    expect(player.state).toMatchObject({ t: DATA.window.to, playing: false });
    expect(frames.pending()).toBe(false);
    player.play();
    expect(player.state.t).toBe(DATA.window.from);
  });

  it("stops the clock when the review goes away", () => {
    const frames = fakeFrames();
    const player = new ReviewPlayer(DATA, frames.scheduler, DATA.window.from);
    player.play();
    expect(frames.pending()).toBe(true);
    player.stop();
    expect(frames.pending()).toBe(false);
    expect(frames.cancelled).toHaveLength(1);
    expect(player.state.playing).toBe(false);
  });
});

describe("the 30 s steps", () => {
  const window = { from: s("2026-12-27T06:00:10Z"), to: s("2026-12-27T08:00:00Z") };
  it("moves to the next or previous 30 s boundary, inside the window", () => {
    const t = s("2026-12-27T07:00:12Z");
    expect(stepTime(t, 1, window)).toBe(s("2026-12-27T07:00:30Z"));
    expect(stepTime(t, -1, window)).toBe(s("2026-12-27T07:00:00Z"));
    expect(stepTime(s("2026-12-27T07:00:30Z"), -1, window)).toBe(s("2026-12-27T07:00:00Z"));
    expect(stepTime(s("2026-12-27T06:00:20Z"), -1, window)).toBe(window.from);
    expect(stepTime(window.to, 1, window)).toBe(window.to);
  });
});

describe("the bot's events to jump between", () => {
  const times = eventTimes(REVIEW);

  it("are the marks' and the target changes' times, sorted, once each", () => {
    expect(times.map(iso)).toEqual([
      "2026-12-27T07:05:00.000Z",
      "2026-12-27T07:05:40.000Z",
      "2026-12-27T07:05:41.000Z",
      "2026-12-27T07:06:00.000Z",
      "2026-12-27T07:08:01.000Z",
      "2026-12-27T07:12:00.000Z",
    ]);
  });

  it("finds the next after t and the previous before it", () => {
    expect(nextEvent(times, s("2026-12-27T07:06:00Z"), 1)).toBe(s("2026-12-27T07:08:01Z"));
    expect(nextEvent(times, s("2026-12-27T07:06:00Z"), -1)).toBe(s("2026-12-27T07:05:41Z"));
    expect(nextEvent(times, s("2026-12-27T07:12:00Z"), 1)).toBeNull();
    expect(nextEvent(times, s("2026-12-27T07:05:00Z"), -1)).toBeNull();
  });

  it("Scenario: jump to the next event (paused at 04:06:30 BRT, it shows the move and its reason)", () => {
    const frames = fakeFrames();
    const player = new ReviewPlayer(DATA, frames.scheduler, s("2026-12-27T07:06:30Z"));
    player.play();
    expect(player.jump(1)).toBe(true);
    expect(player.state).toMatchObject({ t: s("2026-12-27T07:08:01Z"), playing: false });
    const latest = player.log[player.marks.lines - 1];
    expect(latest).toMatchObject({ text: "X1 moved to 87,080.0", reason: "the first level paying the fees" });
    expect(player.marks.targets.map((c) => c.action)).toEqual(["place", "move"]);
    expect(player.jump(-1)).toBe(true);
    expect(player.state.t).toBe(s("2026-12-27T07:06:00Z"));
    expect(player.marks.targets.map((c) => c.action)).toEqual(["place"]);
    expect(player.store.trades.events.map((e) => e.label)).toEqual(["Look to buy", "E1", "Stop"]);
  });

  it("logs each event's line in time order, a target's fill left to its exit mark", () => {
    expect(logLines(REVIEW).map((l) => l.text)).toEqual([
      "Look to buy at 87,000.0",
      "E1 filled 200 USD at 87,000.0",
      "Stop at 86,900.0",
      "X1 placed at 87,100.0",
      "X1 moved to 87,080.0",
      "X1 filled at 87,000.0",
    ]);
  });

  it("logs the journaled flow state changes in time order, with their evidence (#325)", () => {
    const change = (time: string, state: FlowStateChange["state"], previous: FlowStateChange["previous"], rr: number | null) => ({
      time, at: time, direction: "buy" as const, state, previous, score: 0, evidence: [`evidence ${state}`],
      target: null, stop: null, reward_pts: null, risk_pts: null, rr,
    });
    const review = {
      ...REVIEW,
      flow_states: [change("2026-12-27T07:05:30.000Z", "neutral", null, null), change("2026-12-27T07:07:00.000Z", "against", "neutral", 0.62)],
    };
    const lines = logLines(review);
    expect(lines.map((l) => l.text)).toEqual([
      "Look to buy at 87,000.0",
      "Flow neutral",
      "E1 filled 200 USD at 87,000.0",
      "Stop at 86,900.0",
      "X1 placed at 87,100.0",
      "Flow against (was neutral) · rr 0.62",
      "X1 moved to 87,080.0",
      "X1 filled at 87,000.0",
    ]);
    expect(lines.find((l) => l.text.startsWith("Flow against"))?.reason).toBe("evidence against");
  });
});

describe("as of t: nothing from the future", () => {
  const ts = Array.from({ length: 400 }, (_, i) => DATA.window.from + i * 17.3).filter((t) => t <= DATA.window.to);

  it("shows only candles closed at t, and the forming 5 min candle built from closed 30 s candles", () => {
    for (const t of ts) {
      const frame = reviewAt(DATA, t);
      for (const c of frame.candles["30s"].candles) expect(closesAt(c.start, "30s")).toBeLessThanOrEqual(t);
      for (const i of [...frame.candles["30s"].indicators, ...frame.candles["5m"].indicators]) {
        expect(closesAt(i.start, i.tf as "5m" | "30s")).toBeLessThanOrEqual(t);
        if (i.swing !== null) expect(s(i.start) + (i.tf === "5m" ? 6 * 300 : 3 * 30)).toBeLessThanOrEqual(t);
      }
      const fives = frame.candles["5m"].candles;
      for (const c of fives.slice(0, -1)) expect(closesAt(c.start, "5m")).toBeLessThanOrEqual(t);
      const last = fives.at(-1);
      if (last && closesAt(last.start, "5m") > t) {
        expect(last.closed).toBe(false);
        const inside = frame.candles["30s"].candles.filter((c) => s(c.start) >= s(last.start));
        expect(inside.length).toBeGreaterThan(0);
        expect(last.close).toBe(inside.at(-1)?.close);
        expect(last.high).toBe(Math.max(...inside.map((c) => c.high)));
        expect(last.volume).toBe(inside.length * 10);
      }
      expect(frame.events.every((e) => s(e.time) <= t)).toBe(true);
      expect(frame.targets.every((c) => s(c.time) <= t)).toBe(true);
    }
  });

  it("builds the forming candle from the 30 s candles kept, the missing one left out", () => {
    const frame = reviewAt(DATA, s("2026-12-27T07:07:10Z"));
    const forming = frame.candles["5m"].candles.at(-1)!;
    expect(forming.start).toBe(iso(s("2026-12-27T07:05:00Z")));
    // closed by 07:07:10: 07:05:00, 07:05:30 and 07:06:00 (07:06:30 is missing; 07:07:00 closes at 07:07:30)
    expect(forming.volume).toBe(30);
    expect(frame.candles["5m"].indicators.at(-1)?.start).toBe(iso(s("2026-12-27T07:00:00Z")));
  });

  it("keeps the missing 5 min candle missing, even while its 30 s candles close", () => {
    const frame = reviewAt(DATA, s("2026-12-27T07:32:00Z"));
    expect(frame.candles["5m"].candles.at(-1)?.start).toBe(iso(s("2026-12-27T07:25:00Z")));
  });

  it("the store the player fills matches the frame at t, after any mix of plays and seeks", () => {
    const frames = fakeFrames();
    const player = new ReviewPlayer(DATA, frames.scheduler, DATA.window.from);
    const bars = (tf: "5m" | "30s") =>
      player.store
        .get(tf)
        .bars.map((b) => [b.time, b.candle?.close ?? null, b.candle?.volume ?? null, b.indicator?.swing ?? null]);
    const expected = (tf: "5m" | "30s") => {
      const frame = reviewAt(player.data, player.state.t);
      const byTime = new Map<number, [number, number | null, number | null, string | null]>();
      for (const c of frame.candles[tf].candles) byTime.set(s(c.start), [s(c.start), c.close, c.volume, null]);
      for (const i of frame.candles[tf].indicators) {
        const row = byTime.get(s(i.start)) ?? [s(i.start), null, null, null];
        byTime.set(s(i.start), [row[0], row[1], row[2], i.swing]);
      }
      return [...byTime.values()].sort((a, b) => a[0] - b[0]);
    };
    const check = () => {
      for (const tf of ["5m", "30s"] as const) expect(bars(tf)).toEqual(expected(tf));
      expect(player.store.trades.events.length).toBe(reviewAt(player.data, player.state.t).events.length);
    };
    check();
    player.setSpeed(20);
    player.play();
    for (let now = 0; now < 20_000; now += 16) frames.frame(now); // ~6.7 min of market time, frame by frame
    check();
    player.seek(DATA.window.from + 600);
    check();
    player.step(1);
    check();
    player.seek(DATA.window.to - 100);
    check();
    player.jump(-1);
    check();
    player.seek(DATA.window.from);
    check();
  });

  it("plays forward bar by bar, with no full redraw of the series", () => {
    const frames = fakeFrames();
    const player = new ReviewPlayer(DATA, frames.scheduler, DATA.window.from);
    let replaced = 0;
    const replace = player.store.replaceHistory.bind(player.store);
    player.store.replaceHistory = (history) => {
      replaced += 1;
      replace(history);
    };
    player.setSpeed(20);
    player.play();
    for (let now = 0; now < 30_000; now += 16) frames.frame(now);
    expect(player.store.get("30s").bars.length).toBeGreaterThan(30);
    expect(replaced).toBe(0);
    player.seek(DATA.window.from); // a seek back replaces the frame
    expect(replaced).toBe(2);
  });

  it("touches the charts only when the cursor changes, not every frame", () => {
    const ix = reviewIndex(DATA);
    const a = cursorAt(ix, s("2026-12-27T07:00:31Z"));
    const b = cursorAt(ix, s("2026-12-27T07:00:59Z"));
    expect(b.charts).toEqual(a.charts);
    expect(b.forming).toEqual(a.forming);
    expect(cursorAt(ix, s("2026-12-27T07:01:00Z")).charts["30s"].candles).toBe(a.charts["30s"].candles + 1);
  });

  it("counts with a binary search", () => {
    expect(countBefore([1, 2, 2, 5], 2)).toBe(1);
    expect(countBefore([1798351500], 1798351500)).toBe(0); // no epsilon: large times lose it
    expect(countAtOrBefore([1, 2, 2, 5], 2)).toBe(3);
    expect(countAtOrBefore([1, 2, 2, 5], 0)).toBe(0);
    expect(countAtOrBefore([1, 2, 2, 5], 9)).toBe(4);
  });
});

describe("the 30 s flow", () => {
  it("is buy − sell per closed 30 s candle, a missing candle an empty slot", () => {
    const candles = DATA.candles["30s"].candles;
    const closed = candles.findIndex((c) => c.start === iso(s("2026-12-27T07:07:00Z"))) + 1; // 07:06:30 is missing
    const bars = flowBars(candles, closed, 4);
    expect(bars.map((b) => [iso(b.start).slice(11, 19), b.delta])).toEqual([
      ["07:05:30", 2],
      ["07:06:00", 2],
      ["07:06:30", null],
      ["07:07:00", 2],
    ]);
    expect(flowBars(candles, 0, 4)).toEqual([]);
  });
});
