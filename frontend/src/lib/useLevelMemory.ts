import { useEffect, useState } from "react";
import type { LevelMemoryData } from "../schema";
import { fetchLevelMemory } from "./levelMemory";
import { nextShadowRead } from "./shadow";

/** The DOM's level memory (#348): read now, then a few seconds after each 30 s close (the
 * revisits are read from the closed candles), while `enabled` (the live DOM, not a playback). A
 * failed read keeps what was shown and tries again at the next close. */
export function useLevelMemory(enabled: boolean): LevelMemoryData | null {
  const [data, setData] = useState<LevelMemoryData | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    let timer: number | undefined;
    const go = () => {
      fetchLevelMemory(abort.signal)
        .then(setData)
        .catch((error: unknown) => {
          if (!abort.signal.aborted) console.warn(error);
        })
        .finally(() => {
          if (!abort.signal.aborted) timer = window.setTimeout(go, nextShadowRead(Date.now()));
        });
    };
    go();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [enabled]);
  return enabled ? data : null;
}
