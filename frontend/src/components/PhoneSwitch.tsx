import { useState, type ReactNode } from "react";

export type PhoneTab = "big" | "one" | "book" | "higher";

const TABS: { id: PhoneTab; label: string }[] = [
  { id: "big", label: "≥ 1 BTC" },
  { id: "one", label: "≥ 0.1 BTC" },
  { id: "book", label: "Book" },
  { id: "higher", label: "15 m and 1 h" },
];

/** On a phone, the two tapes, the DOM and the 15 m and 1 h charts share one switch. */
export function PhoneSwitch({
  panels,
  labels = {},
}: {
  panels: Record<PhoneTab, ReactNode>;
  /** The tapes' tabs follow their thresholds (#102). */
  labels?: Partial<Record<PhoneTab, string>>;
}) {
  const [tab, setTab] = useState<PhoneTab>("big");
  return (
    <div>
      <div role="tablist" aria-label="More" className="grid grid-cols-4 gap-1">
        {TABS.map((t) => (
          <button
            key={t.id}
            id={`tab-${t.id}`}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            onClick={() => setTab(t.id)}
            className={`h-[44px] rounded-[var(--radius-card)] border text-[12px] ${
              tab === t.id ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
            }`}
          >
            {labels[t.id] ?? t.label}
          </button>
        ))}
      </div>
      <div id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`} className="mt-2 grid gap-2">
        {panels[tab]}
      </div>
    </div>
  );
}
