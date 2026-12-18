import { shownSwitches, type SwitchId, type Switches } from "../lib/switches";

/** One row of Show switches; every chart follows them (handoff "Show switches"). */
export function IndicatorSwitches({
  switches,
  onToggle,
}: {
  switches: Switches;
  onToggle: (id: SwitchId) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Show on the charts">
      <span className="mr-1 text-muted">Show</span>
      {shownSwitches().map((s) => (
        <button
          key={s.id}
          type="button"
          aria-pressed={switches[s.id]}
          onClick={() => onToggle(s.id)}
          className={`rounded-full border px-2.5 py-1 text-[12px] ${
            switches[s.id] ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
          }`}
        >
          {s.label}
        </button>
      ))}
    </div>
  );
}
