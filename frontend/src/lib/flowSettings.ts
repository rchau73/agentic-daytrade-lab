// The flow column's other choices (#113), remembered on this device like the tapes' filters and
// never sent to the server: the meter's half-life, aggregated prints, and the ladder's
// auto-center; #399: how long a scrolled ladder waits before it comes back to the price.
import { DEFAULT_HALF_LIFE, HALF_LIVES, type HalfLife } from "./aggression";

export interface FlowSettings {
  halfLife: HalfLife;
  /** One row per aggressive order (fills of one millisecond and side), or one per fill. */
  aggregate: boolean;
  autoCenter: boolean;
  /** #399: seconds after the last scroll before the ladder comes back (1–10, the owner's). */
  returnS: number;
}

/** #399: the "Back after" choices (s). */
export const RETURN_SECONDS: readonly number[] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

export const DEFAULT_FLOW_SETTINGS: FlowSettings = { halfLife: DEFAULT_HALF_LIFE, aggregate: true, autoCenter: true, returnS: 3 };

export const FLOW_SETTINGS_KEY = "adl.monitor.flow.v1";

/** The saved choices over the defaults; anything unreadable keeps its default. */
export function loadFlowSettings(storage: Pick<Storage, "getItem"> | undefined): FlowSettings {
  const out = { ...DEFAULT_FLOW_SETTINGS };
  let saved: unknown;
  try {
    saved = JSON.parse(storage?.getItem(FLOW_SETTINGS_KEY) ?? "null");
  } catch {
    return out;
  }
  if (typeof saved !== "object" || saved === null) return out;
  const s = saved as Record<string, unknown>;
  if (HALF_LIVES.includes(s.halfLife as HalfLife)) out.halfLife = s.halfLife as HalfLife;
  if (typeof s.aggregate === "boolean") out.aggregate = s.aggregate;
  if (typeof s.autoCenter === "boolean") out.autoCenter = s.autoCenter;
  if (RETURN_SECONDS.includes(s.returnS as number)) out.returnS = s.returnS as number;
  return out;
}

export function saveFlowSettings(storage: Pick<Storage, "setItem"> | undefined, s: FlowSettings): void {
  try {
    storage?.setItem(FLOW_SETTINGS_KEY, JSON.stringify(s));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}
