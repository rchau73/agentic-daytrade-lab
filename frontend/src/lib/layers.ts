// The "Layers ▾" menu (#347): the Show switches (13 chips in a row before) behind one button,
// with three presets. A preset only sets the switches: every chart follows them as before, and
// they are remembered on this device the same way (lib/switches.ts).
import { SWITCHES, type SwitchId, type Switches } from "./switches";

export type PresetId = "trading" | "walls" | "review";

export interface Preset {
  id: PresetId;
  label: string;
  /** What it is for, in the menu's words. */
  note: string;
  /** The layers it turns on; every other layer goes off. */
  on: readonly SwitchId[];
}

export const PRESETS: readonly Preset[] = [
  {
    id: "trading",
    label: "Trading",
    note: "What the bot trades from: walls and ranges, the flip, σ, swings, signals, trades, the volume profile.",
    on: ["vwapBands", "daySigma", "walls", "wallRanges", "wallLabels", "flip", "swings", "signals", "trades", "vpvr"],
  },
  {
    id: "walls",
    label: "Walls only",
    note: "The call and put walls, their ranges and labels, and the gamma flip; nothing else.",
    on: ["walls", "wallRanges", "wallLabels", "flip"],
  },
  {
    id: "review",
    label: "Review",
    note: "Everything: the open % levels, the defended levels in shadow and your cases too.",
    on: SWITCHES.map((s) => s.id),
  },
];

/** The switches a preset gives. */
export function applyPreset(id: PresetId): Switches {
  const on = PRESETS.find((p) => p.id === id)?.on ?? [];
  return Object.fromEntries(SWITCHES.map((s) => [s.id, on.includes(s.id)])) as Switches;
}

/** The preset the switches are exactly, or null when the owner changed one by hand. */
export function presetOf(switches: Switches): PresetId | null {
  for (const preset of PRESETS) {
    const want = applyPreset(preset.id);
    if (SWITCHES.every((s) => want[s.id] === switches[s.id])) return preset.id;
  }
  return null;
}

/** "Layers · Trading", "Layers · 9 of 13" (a hand-made set). */
export function layersLabel(switches: Switches): string {
  const preset = PRESETS.find((p) => p.id === presetOf(switches));
  if (preset) return preset.label;
  const on = SWITCHES.filter((s) => switches[s.id]).length;
  return `${on} of ${SWITCHES.length}`;
}
