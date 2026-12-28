// "Layers ▾" (#347): the Show switches behind one button, with presets. Each layer is still a
// toggle button (aria-pressed) that every chart follows; the defended levels are a layer, and
// the day's latest ones are listed under it with their reasons (#179), as the row of chips did.
import type { ShadowDay } from "../schema";
import { layersLabel, presetOf, PRESETS, type PresetId } from "../lib/layers";
import { shownSwitches, type SwitchId, type Switches } from "../lib/switches";
import { Popover } from "./Popover";
import { ShadowLevels } from "./ShadowLevels";

export function LayersMenu({
  switches,
  onToggle,
  onPreset,
  shadow,
  open,
  onOpen,
  onClose,
}: {
  switches: Switches;
  onToggle: (id: SwitchId) => void;
  onPreset: (id: PresetId) => void;
  shadow: ShadowDay | null;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
}) {
  const preset = presetOf(switches);
  return (
    <Popover
      open={open}
      onOpen={onOpen}
      onClose={onClose}
      testId="layers"
      panelLabel="Layers on the charts"
      align="right"
      width="w-[380px]"
      buttonClass="flex min-h-[44px] items-center gap-1 rounded-[var(--radius-card)] border border-line bg-surface px-3 text-[13px] hover:bg-line/60"
      button={
        <>
          <span className="font-semibold">Layers</span>
          <span className="text-muted" data-testid="layers-label">
            · {layersLabel(switches)}
          </span>
          <span aria-hidden>▾</span>
        </>
      }
    >
      <div className="flex flex-col gap-2">
        <div role="group" aria-label="Presets" className="flex flex-wrap gap-1.5">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={preset === p.id}
              title={p.note}
              onClick={() => onPreset(p.id)}
              className={`min-h-[32px] rounded-full border px-3 text-[12px] ${
                preset === p.id ? "border-info bg-info/15 font-semibold text-text" : "border-line text-muted hover:text-text"
              }`}
              data-testid={`preset-${p.id}`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <div role="group" aria-label="Show on the charts" className="flex flex-wrap gap-1.5">
          {shownSwitches().map((s) => (
            <button
              key={s.id}
              type="button"
              aria-pressed={switches[s.id]}
              onClick={() => onToggle(s.id)}
              className={`min-h-[32px] rounded-full border px-2.5 text-[12px] ${
                switches[s.id] ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
              }`}
              data-testid={`layer-${s.id}`}
            >
              {s.label}
            </button>
          ))}
        </div>
        {switches.shadow && <ShadowLevels day={shadow} />}
        <p className="text-[11px] text-muted">EMA 9, SMA 20 and VWAP are always drawn. Saved on this device.</p>
      </div>
    </Popover>
  );
}
