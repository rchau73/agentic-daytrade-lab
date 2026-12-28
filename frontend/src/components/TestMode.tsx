import { useState } from "react";
import { BANNER, BANNER_TITLE, consequence, switchView } from "../lib/tradingMode";
import type { TradingModeState } from "../lib/useTradingMode";
import type { TradingMode } from "../schema";

/** The "TEST · NOT COUNTED" banner (#227; #372 its words): on every page while the switch says
 * test. Text and colour, and a striped border, so it never rests on colour alone. */
export function TestModeBanner({ mode }: { mode: TradingModeState }) {
  if (mode.view?.mode !== "test") return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center gap-x-2 rounded-[var(--radius-card)] border-2 border-dashed border-test bg-test/15 px-3 py-1.5 text-[13px]"
      data-testid="test-mode-banner"
    >
      <strong className="rounded-sm bg-test px-1.5 text-[12px] tracking-wide text-bg">{BANNER_TITLE}</strong>
      <span>— {BANNER}</span>
    </div>
  );
}

/** The top bar's switch (#227): the mode, and a toggle that asks first, saying what changes. */
export function TradingModeSwitch({ mode }: { mode: TradingModeState }) {
  const [asking, setAsking] = useState<TradingMode | null>(null);
  const view = switchView(mode.view);
  const test = mode.view?.mode === "test";
  const ask = asking === null ? null : consequence(asking);
  const writable = mode.view?.writable ?? false;
  return (
    <section
      className={`min-w-0 rounded-[var(--radius-card)] border bg-surface px-3 py-2 ${test ? "border-2 border-dashed border-test" : "border-line"}`}
      aria-label="Trading mode"
      data-testid="trading-mode"
      data-mode={mode.view?.mode ?? "unknown"}
    >
      <div className="text-[11px] text-muted">Trading mode</div>
      <div className={`text-[16px] font-semibold ${test ? "text-test" : "text-text"}`} data-testid="trading-mode-label">
        {view.label}
      </div>
      <div className="text-[11px] text-muted">{view.detail}</div>
      {ask === null ? (
        <button
          type="button"
          disabled={mode.view === null || !writable || mode.saving}
          onClick={() => setAsking(view.next)}
          title={writable ? undefined : "The settings folder is read only here: the mode cannot be changed."}
          className="mt-1 min-h-[28px] rounded-full border border-line px-3 text-[12px] text-muted hover:text-text disabled:opacity-40"
          data-testid="trading-mode-toggle"
        >
          {view.next === "test" ? "Switch to test (not counted)…" : "Switch to counted…"}
        </button>
      ) : (
        <div role="alertdialog" aria-labelledby="mode-ask-title" aria-describedby="mode-ask-text" className="mt-1 flex flex-col gap-1" data-testid="trading-mode-confirm">
          <p id="mode-ask-title" className="text-[12px] font-semibold">
            {ask.title}
          </p>
          <p id="mode-ask-text" className="text-[12px]" data-testid="trading-mode-consequence">
            {ask.text}
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              className="min-h-[28px] rounded-full border border-test bg-test/15 px-3 text-[12px] font-semibold"
              onClick={() => {
                const to = asking;
                setAsking(null);
                if (to !== null) void mode.set(to);
              }}
              data-testid="trading-mode-yes"
            >
              {ask.confirm}
            </button>
            <button
              type="button"
              className="min-h-[28px] rounded-full border border-line px-3 text-[12px] text-muted hover:text-text"
              onClick={() => setAsking(null)}
              data-testid="trading-mode-no"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
      {mode.failed && (
        <div className="text-[11px] text-warn" role="alert">
          {mode.failed}
        </div>
      )}
    </section>
  );
}
