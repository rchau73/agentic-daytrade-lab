// #410: the candle countdown badge, at the bottom-right of a price chart's plot: the time left
// until the forming candle closes ("⏱ 5m 02:41"), white, amber in the last 5 s, one flash as the
// new candle starts. It sits in the room the chart keeps right of the last bar (the controller's
// `setEdgeRoom`, from the badge's own width), left of the price scale and above the time axis.
//
// It updates on requestAnimationFrame and re-renders itself only when its text, colour, place or
// label change; the chart is never redrawn for it. The clock is the server's (live) or the
// playback's (a review), never this device's: `CountdownClock`.
import { useEffect, useRef, useState, type RefObject } from "react";
import type { Timeframe } from "../schema";
import type { ChartController } from "../chart/controller";
import { STEP } from "../chart/setup";
import { countdown, countdownWords, periodWords, type Countdown } from "../lib/countdown";
import { useMediaQuery } from "../lib/hooks";

/** Where a chart's countdown reads its time. */
export interface CountdownClock {
  /** The time now in ms since the epoch (the server's, or the playback's); null: unknown. */
  now: () => number | null;
  /** Why there is no countdown now (the stream is stale, the review is loading); null: it counts. */
  stale: string | null;
  /** Whose clock it is, for the tooltip. */
  kind: "server" | "playback";
}

/** The badge's margin from the price scale and the time axis, px. */
const GAP_PX = 6;
/** The hidden label changes at most this often (no screen-reader spam), ms. */
const LABEL_EVERY_MS = 10_000;
const FLASH_MS = 200;

interface Place {
  right: number;
  bottom: number;
}

export function CandleCountdown({
  tf,
  clock,
  controller,
}: {
  tf: Timeframe;
  clock: CountdownClock;
  controller: RefObject<ChartController | null>;
}) {
  const periodS = STEP[tf];
  const [view, setView] = useState<Countdown>(() => countdown(clock.stale === null ? clock.now() : null, periodS));
  const [label, setLabel] = useState<string | null>(null);
  const [place, setPlace] = useState<Place>({ right: 60, bottom: 28 });
  const [flash, setFlash] = useState(false);
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const badge = useRef<HTMLDivElement>(null);
  // the loop reads the latest props without starting again
  const latest = useRef({ clock, reducedMotion });
  useEffect(() => {
    latest.current = { clock, reducedMotion };
  });

  useEffect(() => {
    const periodMs = periodS * 1000;
    let frame = 0;
    let lastPeriod: number | null = null;
    let lastStale: string | null | undefined;
    let labelAt = Number.NEGATIVE_INFINITY;
    let roomFor: ChartController | null = null;
    let roomPx = 0;
    let flashTimer: number | undefined;
    const tick = (perfNow: number) => {
      const { clock: source, reducedMotion: still } = latest.current;
      const nowMs = source.stale === null ? source.now() : null;
      const next = countdown(nowMs, periodS);
      setView((current) => (current.text === next.text && current.warn === next.warn ? current : next));
      // one flash as the next candle starts: the period moved on by one (not a seek or a jump)
      const period = nowMs === null ? null : Math.floor(nowMs / periodMs);
      if (period !== null && lastPeriod !== null && period === lastPeriod + 1 && !still) {
        setFlash(true);
        window.clearTimeout(flashTimer);
        flashTimer = window.setTimeout(() => setFlash(false), FLASH_MS);
      }
      // the hidden label: at most every 10 s, and at once when the clock jumps to another candle
      // (a new candle, a seek in a review) or the stream goes stale or comes back
      const moved = period !== lastPeriod;
      lastPeriod = period;
      if (moved || source.stale !== lastStale || perfNow - labelAt >= LABEL_EVERY_MS) {
        lastStale = source.stale;
        labelAt = perfNow;
        setLabel(countdownWords(nowMs, periodS));
      }
      const chart = controller.current;
      if (chart) {
        const insets = chart.badgeInsets();
        const right = insets.right + GAP_PX;
        const bottom = insets.bottom + GAP_PX;
        setPlace((current) => (current.right === right && current.bottom === bottom ? current : { right, bottom }));
        const width = badge.current?.offsetWidth ?? 0;
        const room = width > 0 ? Math.ceil(width) + 2 * GAP_PX + 4 : 0;
        if (room > 0 && (chart !== roomFor || room !== roomPx)) {
          roomFor = chart;
          roomPx = room;
          chart.setEdgeRoom(room);
        }
      }
      frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(frame);
      window.clearTimeout(flashTimer);
    };
  }, [periodS, controller]);

  const stale = clock.stale !== null;
  const name = periodWords(periodS);
  const title = stale
    ? `No countdown: ${clock.stale}.`
    : `Time left in this ${name} candle, by the ${clock.kind === "server" ? "server's clock" : "playback time"}; amber in its last 5 s.`;
  return (
    <div
      ref={badge}
      data-testid={`countdown-${tf}`}
      data-warn={view.warn ? "true" : "false"}
      data-stale={stale ? "true" : "false"}
      data-flash={flash ? "true" : "false"}
      title={title}
      className={`absolute z-10 flex items-center gap-1.5 rounded-md border border-line bg-countdown-bg px-1.5 py-px text-[15px] leading-5 tabular-nums select-none ${
        stale ? "font-semibold text-muted" : view.warn ? "font-bold text-warn" : "font-semibold text-text"
      } ${flash ? "countdown-flash" : ""}`}
      style={{ right: place.right, bottom: place.bottom }}
    >
      <span aria-hidden="true">
        {"\u23F1\uFE0E"} {tf}
      </span>
      <span aria-hidden="true" data-testid={`countdown-${tf}-time`} className={periodS >= 3600 ? "min-w-[7ch] text-right" : "min-w-[5ch] text-right"}>
        {view.text}
      </span>
      <span className="sr-only">{stale ? `${name} candle countdown unavailable: ${clock.stale}` : label}</span>
    </div>
  );
}
