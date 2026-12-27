import { useEffect, useMemo, useState } from "react";
import { MarketStore } from "./market";
import { frameStore, loadReview, reviewAt, reviewOf, type ReviewData, type ReviewFrame, type ReviewRef } from "./tradeReview";

/** The Overview's trade review (#321), by the URL: none, loading, ready (the data loaded once,
 * its frame at the window's end and a store holding it) or failed. */
export type ReviewState =
  | { state: "none" }
  | { state: "loading"; ref: ReviewRef; store: MarketStore }
  | { state: "ready"; ref: ReviewRef; data: ReviewData; frame: ReviewFrame; store: MarketStore }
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
  // #321 draws the frame at the window's end; a playback would move this time
  const frame = useMemo(() => (data ? reviewAt(data, data.window.to) : null), [data]);
  // a fresh empty store per trade while it loads ("Loading the 5 min history…"), then the frame's
  const store = useMemo(
    () => (ref !== null && frame && data ? frameStore(frame, data.review.asset) : new MarketStore()),
    [frame, data, ref],
  );
  if (ref === null) return { state: "none" };
  if (current && "failed" in current) return { state: "error", ref, failed: current.failed };
  if (data && frame) return { state: "ready", ref, data, frame, store };
  return { state: "loading", ref, store };
}
