import { useEffect, useState } from "react";
import type { VolumeProfileData } from "../schema";
import { nextShadowRead } from "./shadow";
import { fetchVolumeProfile } from "./volumeProfile";

/** The anchored volume profile (#247): read now, then a few seconds after each 30 s close (its
 * bins grow with each closed 30 s candle), while `enabled` (the "Volume profile" switch). A failed
 * read keeps what was shown and tries again at the next close. #390: `read` picks the profile
 * (the anchored one by default, the day's for the DOM's left column). */
export function useVolumeProfile(
  enabled: boolean,
  read: (signal: AbortSignal) => Promise<VolumeProfileData> = fetchVolumeProfile,
): VolumeProfileData | null {
  const [profile, setProfile] = useState<VolumeProfileData | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    let timer: number | undefined;
    const go = () => {
      read(abort.signal)
        .then(setProfile)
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
  }, [enabled, read]);
  return enabled ? profile : null;
}
