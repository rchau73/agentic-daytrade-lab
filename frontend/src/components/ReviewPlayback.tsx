// The trade playback's controls, event log and 30 s flow (#322). Each reads the player
// (`lib/reviewPlayer.ts`) on its own, so only the controls re-render every animation frame: the
// log when an event shows, the flow when a 30 s candle closes, the Overview never.
import { useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";
import { nextEvent, SPEEDS, flowBars, hasFlow } from "../lib/playback";
import type { ReviewPlayer } from "../lib/reviewPlayer";
import { clock, ZONE_LABEL } from "../lib/time";

const BUTTON = "rounded-full border border-info/60 px-2 py-0.5 text-text disabled:opacity-40";

/** Play/pause, the speeds, the scrubber, the 30 s steps and the bot's events, in the banner. */
export function PlaybackControls({ player }: { player: ReviewPlayer }) {
  const state = useSyncExternalStore(player.subscribe, () => player.state);
  const { from, to } = player.data.window;
  const previous = nextEvent(player.times, state.t, -1);
  const next = nextEvent(player.times, state.t, 1);
  const time = `${clock(state.t)} ${ZONE_LABEL}`;
  return (
    <div className="flex w-full flex-wrap items-center gap-2" role="group" aria-label="Trade playback" data-testid="playback">
      <button
        type="button"
        className={BUTTON}
        onClick={() => player.toggle()}
        aria-label={state.playing ? "Pause the playback (Space)" : "Play the trade back (Space)"}
        data-testid="playback-play"
      >
        {state.playing ? "❚❚ Pause" : "▶ Play"}
      </button>
      <button
        type="button"
        className={BUTTON}
        onClick={() => player.jump(-1)}
        disabled={previous === null}
        aria-label="Previous bot event (Shift+Left)"
        title="Previous bot event (Shift+←)"
        data-testid="playback-prev-event"
      >
        ⏮ Event
      </button>
      <button
        type="button"
        className={BUTTON}
        onClick={() => player.step(-1)}
        disabled={state.t <= from}
        aria-label="One 30 s candle back (Left)"
        title="One 30 s candle back (←)"
        data-testid="playback-back"
      >
        ◀ 30 s
      </button>
      <button
        type="button"
        className={BUTTON}
        onClick={() => player.step(1)}
        disabled={state.t >= to}
        aria-label="One 30 s candle forward (Right)"
        title="One 30 s candle forward (→)"
        data-testid="playback-forward"
      >
        30 s ▶
      </button>
      <button
        type="button"
        className={BUTTON}
        onClick={() => player.jump(1)}
        disabled={next === null}
        aria-label="Next bot event (Shift+Right)"
        title="Next bot event (Shift+→)"
        data-testid="playback-next-event"
      >
        Event ⏭
      </button>
      <span className="flex items-center gap-1" role="group" aria-label="Playback speed">
        {SPEEDS.map((speed) => (
          <button
            key={speed}
            type="button"
            aria-pressed={state.speed === speed}
            aria-label={`${speed} times`}
            onClick={() => player.setSpeed(speed)}
            className={`rounded-full border px-1.5 py-0 ${
              state.speed === speed ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
            }`}
            data-testid={`playback-speed-${speed}`}
          >
            {speed}×
          </button>
        ))}
      </span>
      <input
        type="range"
        min={from}
        max={to}
        step={1}
        value={state.t}
        onChange={(event) => player.seek(Number(event.target.value))}
        aria-label="Playback time"
        aria-valuetext={time}
        className="min-w-[160px] flex-1 accent-[var(--color-info)]"
        data-testid="playback-scrubber"
      />
      <span className="tabular-nums text-text" data-testid="playback-time">
        {time}
      </span>
    </div>
  );
}

/** The trade's journal events up to the playback time, the latest highlighted. */
export function EventLog({ player, reducedMotion }: { player: ReviewPlayer; reducedMotion: boolean }) {
  const marks = useSyncExternalStore(player.subscribe, () => player.marks);
  const shown = player.log.slice(0, marks.lines);
  const latest = shown.at(-1) ?? null;
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const element = list.current;
    // the latest line in sight, inside the log only (never scrolls the page)
    element?.scrollTo?.({ top: element.scrollHeight, behavior: reducedMotion ? "auto" : "smooth" });
  }, [marks.lines, reducedMotion]);
  return (
    <div className="mt-1 text-[12px]" data-testid="event-log">
      <div className="flex items-center gap-1 text-muted">
        Bot events up to the playback time ({ZONE_LABEL})
        <HelpLink to={helpLink("reviewing#event-log")} name="Event log" />
      </div>
      {shown.length === 0 ? (
        <p className="text-muted" data-testid="event-log-empty">
          No bot event yet at this time.
        </p>
      ) : (
        <ol ref={list} className="max-h-24 overflow-y-auto" aria-label="The trade's bot events up to the playback time">
          {shown.map((line) => (
            <li
              key={line.key}
              aria-current={line === latest ? "true" : undefined}
              className={`rounded px-1 motion-safe:transition-colors ${line === latest ? "bg-info/15 text-text" : "text-muted"}`}
              data-testid={line === latest ? "event-log-latest" : undefined}
            >
              <time className="tabular-nums">{clock(line.time)}</time> {line.text}
              {line.reason ? `: ${line.reason}` : ""}
            </li>
          ))}
        </ol>
      )}
      <span className="sr-only" aria-live="polite">
        {latest ? `${clock(latest.time)} ${ZONE_LABEL}: ${latest.text}${latest.reason ? `: ${latest.reason}` : ""}` : ""}
      </span>
    </div>
  );
}

/** How many 30 s slots the flow strip shows (20 minutes). */
export const FLOW_SLOTS = 40;

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1, signDisplay: "exceptZero" });

/** The 30 s buy − sell volume (USD) of the candles closed at the playback time; a slot with no
 * candle stays empty. Nothing when the candles carry no aggressor side. */
export function FlowStrip({ player }: { player: ReviewPlayer }) {
  const closed = useSyncExternalStore(player.subscribe, () => player.closed30);
  const candles = player.data.candles["30s"].candles;
  const available = useMemo(() => hasFlow(candles), [candles]);
  if (!available) return null;
  const bars = flowBars(candles, closed, FLOW_SLOTS);
  const max = Math.max(1, ...bars.map((b) => Math.abs(b.delta ?? 0)));
  const last = bars.at(-1);
  const text = last?.delta != null ? `${compact.format(last.delta)} USD at ${clock(last.start + 30)} ${ZONE_LABEL}` : "no 30 s candle closed yet";
  return (
    <div className="mt-1 flex items-center gap-2 text-[12px]" data-testid="flow-strip">
      <span className="shrink-0 text-muted">30 s flow (buy − sell)</span>
      <svg
        className="h-7 min-w-0 flex-1"
        viewBox={`0 0 ${FLOW_SLOTS} 28`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`30 s buy minus sell volume, the last ${FLOW_SLOTS} candles to the playback time; the last: ${text}`}
      >
        <line x1={0} x2={FLOW_SLOTS} y1={14} y2={14} stroke="var(--color-line)" strokeWidth={0.5} />
        {bars.map((b, i) =>
          b.delta === null ? null : (
            <rect
              key={b.start}
              x={i + 0.1}
              width={0.8}
              y={b.delta >= 0 ? 14 - (13 * b.delta) / max : 14}
              height={(13 * Math.abs(b.delta)) / max}
              fill={b.delta >= 0 ? "var(--color-up)" : "var(--color-down)"}
            />
          ),
        )}
      </svg>
      <span className="shrink-0 tabular-nums text-text" data-testid="flow-last">
        {text}
      </span>
    </div>
  );
}
