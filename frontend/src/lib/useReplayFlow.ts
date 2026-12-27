import { useEffect, useMemo } from "react";
import type { BookTapeReplay } from "../schema";
import type { ReviewPlayer } from "./reviewPlayer";
import { ReplayFlow } from "./replayFlow";

const iso = (t: number) => new Date(t * 1000).toISOString();

/** One chunk of the recorded book and trades (#330), [from, to) in UTC seconds. */
async function fetchBookTape(from: number, to: number, signal: AbortSignal): Promise<BookTapeReplay> {
  const url = `/api/replay/book-tape?from=${encodeURIComponent(iso(from))}&to=${encodeURIComponent(iso(to))}`;
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`GET /api/replay/book-tape: ${response.status}`);
  return (await response.json()) as BookTapeReplay;
}

/** #330: the reviewed trade's DOM and tapes, replayed at the player's time; null without a player.
 * It follows the player's emits (each animation frame while playing, none while paused). */
export function useReplayFlow(player: ReviewPlayer | null): ReplayFlow | null {
  const replay = useMemo(
    () =>
      player
        ? new ReplayFlow(fetchBookTape, player.data.window, player.data.review.asset, (run) => window.requestAnimationFrame(run))
        : null,
    [player],
  );
  useEffect(() => {
    if (!player || !replay) return;
    replay.show(player.state.t);
    const off = player.subscribe(() => replay.show(player.state.t));
    return () => {
      off();
      replay.stop();
    };
  }, [player, replay]);
  return replay;
}
