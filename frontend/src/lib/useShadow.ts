import { useEffect, useState } from "react";
import type { ShadowDay } from "../schema";
import { todayUtc } from "./journal";
import { fetchShadow, nextShadowRead } from "./shadow";

/** Today's defended levels and shadow trades (#179): read now, then a few seconds after each 30 s
 * close (the detector's beat), while `enabled` (the "Shadow" switch). The stream does not carry
 * them. A failed read keeps what was shown and tries again at the next close. */
export function useShadow(enabled: boolean): ShadowDay | null {
  const [day, setDay] = useState<ShadowDay | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    let timer: number | undefined;
    const read = () => {
      fetchShadow(todayUtc(), abort.signal)
        .then(setDay)
        .catch((error: unknown) => {
          if (!abort.signal.aborted) console.warn(error);
        })
        .finally(() => {
          if (!abort.signal.aborted) timer = window.setTimeout(read, nextShadowRead(Date.now()));
        });
    };
    read();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [enabled]);
  return enabled ? day : null;
}
