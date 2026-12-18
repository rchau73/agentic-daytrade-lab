// The Show switches (handoff "Show switches"): one row, every chart at once, remembered on this
// device (localStorage), never sent to the server.

export type SwitchId =
  | "ema9"
  | "sma20"
  | "vwap"
  | "vwapBands"
  | "daySigma"
  | "walls"
  | "wallRanges"
  | "wallLabels"
  | "flip"
  | "swings"
  | "trades";

export interface SwitchDef {
  id: SwitchId;
  label: string;
  /** False until the story that draws it lands: its switch is not shown. */
  built: boolean;
}

// The handoff's order. Day σ, walls, ranges, labels and the flip are drawn since #28; trade
// markers and the stop come with the journal (#30 and later).
export const SWITCHES: readonly SwitchDef[] = [
  { id: "ema9", label: "EMA 9", built: true },
  { id: "sma20", label: "SMA 20", built: true },
  { id: "vwap", label: "VWAP", built: true },
  { id: "vwapBands", label: "VWAP σ bands", built: true },
  { id: "daySigma", label: "Day σ (implied)", built: true },
  { id: "walls", label: "Call/put walls", built: true },
  { id: "wallRanges", label: "Wall ranges", built: true },
  { id: "wallLabels", label: "Wall labels", built: true },
  { id: "flip", label: "Gamma flip", built: true },
  { id: "swings", label: "Swings", built: true },
  { id: "trades", label: "Signals & trades", built: false },
];

export type Switches = Record<SwitchId, boolean>;

export const STORAGE_KEY = "adl.monitor.switches.v1";

export function defaultSwitches(): Switches {
  return Object.fromEntries(SWITCHES.map((s) => [s.id, true])) as Switches;
}

/** The switches shown on the page: only those whose overlay is drawn. */
export function shownSwitches(): SwitchDef[] {
  return SWITCHES.filter((s) => s.built);
}

/** The saved choice, over the defaults; anything unreadable gives the defaults. */
export function loadSwitches(storage: Pick<Storage, "getItem"> | undefined): Switches {
  const out = defaultSwitches();
  let saved: unknown;
  try {
    saved = JSON.parse(storage?.getItem(STORAGE_KEY) ?? "null");
  } catch {
    return out;
  }
  if (typeof saved !== "object" || saved === null) return out;
  for (const def of SWITCHES) {
    const value = (saved as Record<string, unknown>)[def.id];
    if (typeof value === "boolean") out[def.id] = value;
  }
  return out;
}

export function saveSwitches(storage: Pick<Storage, "setItem"> | undefined, s: Switches): void {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(s));
  } catch {
    // Private mode or a full storage: the choice lasts until the page closes.
  }
}

export function toggle(s: Switches, id: SwitchId): Switches {
  return { ...s, [id]: !s[id] };
}
