import type { ShadowDay } from "../schema";
import { levelBadge, levelTooltip, resultText } from "../lib/shadow";

/** How many of the day's levels the strip lists, newest first. */
export const STRIP_LEVELS = 6;

/** The day's latest defended levels (and sweep reclaims, #204: "⤴ sweep …") as chips under the
 * switches (#179): the same badge as on the charts, and the detector's reason on hover or
 * keyboard focus (the canvas cannot take focus). Shadow mode: nothing here is an order. */
export function ShadowLevels({ day }: { day: ShadowDay | null }) {
  if (!day || (day.signals.length === 0 && day.trades.length === 0)) return null;
  const latest = day.signals.slice(-STRIP_LEVELS).reverse();
  const open = day.trades.filter((t) => t.status === "open");
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[12px]" data-testid="shadow-levels" aria-label="Defended levels, shadow mode">
      <span className="mr-1 text-muted">Defended levels · shadow</span>
      <ul className="flex flex-wrap gap-1.5">
        {latest.map((s) => {
          const tip = `shadow-reason-${s.id}`;
          const ended = s.status === "expired" || s.status === "invalidated" || s.status === "skipped";
          return (
            <li key={s.id} className="group relative">
              <span
                tabIndex={0}
                aria-describedby={tip}
                className={`inline-block rounded-full border px-2 py-0.5 text-shadow ${
                  ended ? "border-dashed border-shadow/40 opacity-70" : "border-shadow/70"
                }`}
                data-testid={`shadow-level-${s.id}`}
              >
                {levelBadge(s)}
              </span>
              <span
                id={tip}
                role="tooltip"
                className="pointer-events-none absolute left-0 top-full z-20 mt-1 hidden w-[340px] whitespace-pre-line rounded-md border border-line bg-surface px-2 py-1 text-text shadow group-hover:block group-focus-within:block"
              >
                {levelTooltip(s)}
              </span>
            </li>
          );
        })}
      </ul>
      {open.map((t) => (
        <span key={t.id} className="text-shadow" data-testid="shadow-open">
          · Shadow {t.side === "buy" ? "▲ long" : "▼ short"} open at {t.entry.toLocaleString("en-US")} ({resultText(t)})
        </span>
      ))}
    </div>
  );
}
