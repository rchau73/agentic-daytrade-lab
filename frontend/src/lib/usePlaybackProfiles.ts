// #396: both volume profiles as of the trade playback's time (#322): the anchored one
// (`GET /api/volume-profile?at=`) and the day's (`GET /api/volume-profile/day?at=`), for the
// review's 5 min and 30 s charts and the replayed DOM.
//
// The profiles change only when a 30 s candle closes, so the time is taken to its 30 s step
// (`profileStep`): one read of each a step, however fast the playback runs. One read at a time:
// while it runs, newer steps wait and only the newest is read next, so a 20× playback never
// queues reads. The last steps read are kept (`KEEP`), so stepping back reads nothing.
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { VolumeProfileData } from "../schema";
import { fetchDayProfile } from "./domProfile";
import type { ReviewPlayer } from "./reviewPlayer";
import { fetchVolumeProfile } from "./volumeProfile";

export interface PlaybackProfiles {
  /** The step the profiles are as of (UTC seconds). */
  step: number;
  swing: VolumeProfileData | null;
  day: VolumeProfileData | null;
}

/** The steps kept, newest last. */
export const KEEP = 32;
const STEP_S = 30;

/** The playback time (UTC seconds) down to its 30 s step: the last 30 s close by then. */
export function profileStep(t: number): number {
  return Math.floor(t / STEP_S) * STEP_S;
}

/** A failed read is drawn as nothing (drawn only: the playback goes on without it). */
function orNull(read: Promise<VolumeProfileData>): Promise<VolumeProfileData | null> {
  return read.catch((error: unknown) => {
    console.warn(error);
    return null;
  });
}

export function readProfilesAt(step: number, signal?: AbortSignal): Promise<PlaybackProfiles> {
  const at = new Date(step * 1000).toISOString();
  return Promise.all([orNull(fetchVolumeProfile(signal, at)), orNull(fetchDayProfile(signal, at))]).then(([swing, day]) => ({
    step,
    swing,
    day,
  }));
}

const noSubscribe = () => () => {};

/** The profiles at the playback's step; null before the first read (or with no playback). */
export function usePlaybackProfiles(
  player: ReviewPlayer | null,
  read: (step: number, signal?: AbortSignal) => Promise<PlaybackProfiles> = readProfilesAt,
): PlaybackProfiles | null {
  const t = useSyncExternalStore(player?.subscribe ?? noSubscribe, () => player?.state.t ?? null);
  const step = t === null ? null : profileStep(t);
  const [shown, setShown] = useState<PlaybackProfiles | null>(null);
  const kept = useRef(new Map<number, PlaybackProfiles>());
  const busy = useRef(false);
  const wanted = useRef<number | null>(null);
  const abort = useRef<AbortController | null>(null);

  // a new playback: nothing kept from the last one
  useEffect(() => {
    kept.current = new Map();
    const controller = new AbortController();
    abort.current = controller;
    return () => {
      controller.abort();
      busy.current = false;
      wanted.current = null;
      setShown(null);
    };
  }, [player]);

  useEffect(() => {
    wanted.current = step;
    if (step === null) return;
    const controller = abort.current;
    const next = () => {
      const want = wanted.current;
      if (want === null || busy.current || !controller || controller.signal.aborted) return;
      const have = kept.current.get(want);
      if (have) {
        setShown(have);
        return;
      }
      busy.current = true;
      read(want, controller.signal)
        .then((found) => {
          if (controller.signal.aborted) return;
          kept.current.set(want, found);
          if (kept.current.size > KEEP) kept.current.delete(kept.current.keys().next().value as number);
          if (wanted.current === want) setShown(found);
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) console.warn(error);
        })
        .finally(() => {
          busy.current = false;
          if (!controller.signal.aborted && wanted.current !== want) next();
        });
    };
    next();
  }, [player, step, read]);

  return player ? shown : null;
}
