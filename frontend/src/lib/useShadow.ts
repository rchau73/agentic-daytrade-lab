import { useEffect, useState } from "react";
import type { ShadowDay } from "../schema";
import { todayUtc } from "./journal";
import { fetchShadow, nextShadowRead } from "./shadow";
import { NO_SEEN, track, type Seen } from "./shadowMarks";

export interface ShadowRead {
  day: ShadowDay | null;
  /** When the last read failed (ms since the epoch); null once a read works (#182: the strip
   * says it could not refresh). */
  failedAt: number | null;
}

/** Today's defended levels and shadow trades (#179): read now, then a few seconds after each 30 s
 * close (the detector's beat), while `enabled` (the "Shadow" switch). The stream does not carry
 * them. A failed read keeps what was shown and tries again at the next close. */
export function useShadow(enabled: boolean): ShadowRead {
  const [read, setRead] = useState<ShadowRead>({ day: null, failedAt: null });
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    let timer: number | undefined;
    const go = () => {
      fetchShadow(todayUtc(), abort.signal)
        .then((day) => setRead({ day, failedAt: null }))
        .catch((error: unknown) => {
          if (abort.signal.aborted) return;
          console.warn(error);
          setRead((current) => ({ ...current, failedAt: Date.now() }));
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
  return enabled ? read : { day: null, failedAt: null };
}

/** When the page first saw each detection and each level's end (#182: the Shadow lane's marks
 * linger from these moments), updated as each read comes. */
export function useSeen(day: ShadowDay | null): Seen {
  const [state, setState] = useState<{ day: ShadowDay | null; seen: Seen }>({ day: null, seen: NO_SEEN });
  if (day !== state.day) {
    const next = { day, seen: track(state.seen, day) };
    setState(next);
    return next.seen;
  }
  return state.seen;
}
