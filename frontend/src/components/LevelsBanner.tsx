import { useSyncExternalStore } from "react";
import { noWallsYet } from "../chart/levels";
import type { MarketStore } from "../lib/market";

export const NO_WALLS =
  "No walls yet. The first walls are computed at the next full minute from today's 0DTE chain. " +
  "Until then the bot does not trade (no wall range).";

/** The "No walls yet" state (handoff "States"): the latest walls row has no walls. */
export function LevelsBanner({ store }: { store: MarketStore }) {
  const levels = useSyncExternalStore(store.subscribe, () => store.levels);
  if (!levels.wallsKnown || !noWallsYet(levels.walls.at(-1) ?? null)) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="no-walls-banner"
      className="rounded-[var(--radius-card)] border border-info/60 bg-info/10 px-3 py-2 text-info"
    >
      {NO_WALLS}
    </div>
  );
}
