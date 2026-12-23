// The Show switches (handoff "Show switches"): one row, every chart at once, remembered on this
// device (localStorage), never sent to the server.

export type SwitchId =
  | "vwapBands"
  | "daySigma"
  | "openPct"
  | "walls"
  | "wallRanges"
  | "wallLabels"
  | "flip"
  | "swings"
  | "signals"
  | "trades"
  | "shadow"
  | "cases"
  | "vpvr";

export interface SwitchDef {
  id: SwitchId;
  label: string;
  /** False until the story that draws it lands: its switch is not shown. */
  built: boolean;
  /** Off until the owner turns it on (#157); the others start on. */
  off?: boolean;
}

// The handoff's order. Day σ, walls, ranges, labels and the flip are drawn since #28; trade
// markers and the stop since the bot's journal (#109).
// EMA 9, SMA 20 and VWAP have no switch: they are always on, every timeframe (owner, 2026-12-18).
// A choice saved for them before is ignored.
export const SWITCHES: readonly SwitchDef[] = [
  { id: "vwapBands", label: "VWAP σ bands", built: true },
  { id: "daySigma", label: "Day σ (implied)", built: true },
  // #157: the open ±0.5…2 %, to observe while the event study runs; off by default.
  { id: "openPct", label: "Open % levels", built: true, off: true },
  { id: "walls", label: "Call/put walls", built: true },
  { id: "wallRanges", label: "Wall ranges", built: true },
  { id: "wallLabels", label: "Wall labels", built: true },
  { id: "flip", label: "Gamma flip", built: true },
  { id: "swings", label: "Swings", built: true },
  // The owner, 2026-12-18: the "Look to buy/sell" squares crowd the chart; they get their own switch.
  { id: "signals", label: "Look-to signals", built: true },
  { id: "trades", label: "Trades", built: true },
  // #179: the defended levels (every chart) and the shadow trades (5 min and 30 s), on by default.
  { id: "shadow", label: "Shadow", built: true },
  // #203: the owner's own cases ("I'd take this"), a ★ at the candle on every chart, on by default.
  { id: "cases", label: "My cases", built: true },
  // #247: the anchored volume profile on the 5 min chart (histogram, POC, node), on by default.
  { id: "vpvr", label: "Volume profile", built: true },
];

export type Switches = Record<SwitchId, boolean>;

export const STORAGE_KEY = "adl.monitor.switches.v1";

/** Everything on but the switches marked `off`. A choice saved before a switch existed keeps the
 * others and gives the new one its default. */
export function defaultSwitches(): Switches {
  return Object.fromEntries(SWITCHES.map((s) => [s.id, !s.off])) as Switches;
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
