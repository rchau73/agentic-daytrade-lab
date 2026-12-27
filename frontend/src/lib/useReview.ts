import { useEffect, useMemo, useState } from "react";
import { MarketStore } from "./market";
import { animationFrames, ReviewPlayer } from "./reviewPlayer";
import { loadReview, reviewOf, type ReviewData, type ReviewRef } from "./tradeReview";

/** The Overview's trade review (#321), by the URL: none, loading, ready (the data loaded once,
 * its player, #322, opening at the window's end, and the store it fills) or failed. */
export type ReviewState =
  | { state: "none" }
  | { state: "loading"; ref: ReviewRef; store: MarketStore }
  | { state: "ready"; ref: ReviewRef; data: ReviewData; player: ReviewPlayer; store: MarketStore }
  | { state: "error"; ref: ReviewRef; failed: string };

type Loaded = { key: string; data: ReviewData } | { key: string; failed: string };

export function useReview(search: string): ReviewState {
  const parsed = reviewOf(search);
  const key = parsed ? `${parsed.trade}|${parsed.day}` : null;
  // the ref, stable while the key is: the effect and the memos below follow the key only
  const ref = useMemo(() => {
    if (key === null) return null;
    const [trade = "", day = ""] = key.split("|");
    return { trade, day };
  }, [key]);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  useEffect(() => {
    if (ref === null) return;
    const abort = new AbortController();
    const at = `${ref.trade}|${ref.day}`;
    loadReview(ref, abort.signal)
      .then((data) => setLoaded({ key: at, data }))
      .catch((error: unknown) => {
        if (abort.signal.aborted) return;
        console.warn(error);
        setLoaded({ key: at, failed: error instanceof Error ? error.message : String(error) });
      });
    return () => abort.abort();
  }, [ref]);
  const current = loaded !== null && loaded.key === key ? loaded : null;
  const data = current && "data" in current ? current.data : null;
  // #322: one player per loaded trade, opening paused at the window's end (#321's frame); its
  // clock stops when the review goes away
  const player = useMemo(() => (data ? new ReviewPlayer(data, animationFrames) : null), [data]);
  useEffect(() => (player ? () => player.stop() : undefined), [player]);
  // a fresh empty store per trade while it loads ("Loading the 5 min history…"), then the player's
  const store = useMemo(() => (ref !== null && player ? player.store : new MarketStore()), [player, ref]);
  if (ref === null) return { state: "none" };
  if (current && "failed" in current) return { state: "error", ref, failed: current.failed };
  if (data && player) return { state: "ready", ref, data, player, store };
  return { state: "loading", ref, store };
}
