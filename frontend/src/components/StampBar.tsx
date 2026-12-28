// The Cockpit's stamp bar (#371): docked under the panel grid, L arms it, 1–7 stamp the current
// second, U undoes, N adds a reason; the random "What is this?" ask shows here too, and the
// coverage per session (its header's "⚑ 30 days" button). The logic and the
// store are `lib/stampBar.ts`; nothing here sends, moves or cancels an order.
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { EntryGateData } from "../schema";
import type { FlowBand } from "../lib/cockpitTape";
import type { FlowStore } from "../lib/flow";
import { useNow } from "../lib/hooks";
import type { MarketStore } from "../lib/market";
import {
  attachedTrade,
  coverageChip,
  flowCondition,
  isCalm,
  noisePct,
  savedText,
  SESSION_TARGET,
  SESSIONS,
  sessionCount,
  sessionOf,
  snapshotOf,
  STAMP_KINDS,
  stampKey,
  UNDO_MS,
  type StampBar as StampBarStore,
  type StampContext,
} from "../lib/stampBar";
import { kindText, NOTE_MAX } from "../lib/flowLabels";
import { formatAge, type StreamView } from "../lib/status";
import { clock, ZONE_LABEL } from "../lib/time";

const PILL = "min-h-[32px] rounded-full border px-2.5 text-[12px] disabled:opacity-40";

export interface StampInputs {
  flow: FlowStore;
  market: MarketStore;
  view: StreamView;
  minBtc: number;
  halfLife: number;
  bigMin: number;
  /** The flow tape's band (the owner's choice), apart from the big players. */
  band: FlowBand;
  gate: EntryGateData | null;
}

/** The stamped second's context, read when the key is pressed. */
export function stampContext(s: StampInputs): StampContext {
  const ageS = s.view.chips.find((c) => c.feed === "flow")?.age ?? null;
  const streamLost = s.view.state === "lost" || s.view.state === "closed";
  const condition = flowCondition(ageS, streamLost);
  return {
    serverMs: s.flow.serverNow,
    condition,
    snapshot: snapshotOf({ ...s, flowAgeS: ageS }),
    trade: attachedTrade(s.market.trades.open),
  };
}

export function StampBar({ bar, inputs, active }: { bar: StampBarStore; inputs: StampInputs; active: boolean }) {
  const snap = useSyncExternalStore(bar.subscribe, () => bar.snap);
  const now = useNow(1000);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const latest = useRef(inputs);
  useEffect(() => {
    latest.current = inputs;
  });
  const ctx = stampContext(inputs);
  const lost = ctx.condition === "lost";
  const stale = ctx.condition === "stale";
  const ageS = inputs.view.chips.find((c) => c.feed === "flow")?.age ?? null;

  // the keys, on the live Cockpit only (a trade's review keeps L for its own label form)
  useEffect(() => {
    if (!active) return;
    const onKey = (event: KeyboardEvent) => {
      const key = stampKey(event);
      if (!key) return;
      const at = performance.now();
      const asking = bar.snap.ask !== null;
      if (key.action === "stamp") {
        if (asking) void bar.answer(key.kind, at);
        else if (bar.snap.armed) void bar.stamp(key.kind, stampContext(latest.current), at);
        else return;
      } else if (key.action === "arm") {
        if (event.shiftKey) return;
        bar.toggle();
      } else if (key.action === "undo") {
        if (!bar.canUndo(at)) return;
        void bar.undo(at);
      } else if (key.action === "reason") {
        if (!bar.snap.toast || !bar.snap.armed) return;
        bar.openReason();
      } else if (key.action === "dismiss") {
        if (asking) bar.dismissAsk();
        else return; // Escape stays the other controls' (popovers, the manual toolbar)
      }
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, bar]);

  // the random ask: about once a second, at most one every 15 min, at a calm second
  useEffect(() => {
    if (!active) return;
    const c = stampContext(latest.current);
    bar.maybeAsk({ now, calm: isCalm(c.condition, c.snapshot) }, c, Math.random());
  }, [active, bar, now]);

  const toast = snap.toast;
  const undoLeft = toast ? Math.max(0, Math.ceil((UNDO_MS - (now - toast.at)) / 1000)) : 0;
  const border = lost ? "border-stop" : stale ? "border-warn" : "border-info";
  const stampAt = ctx.serverMs > 0 ? `${clock(new Date(ctx.serverMs))} ${ZONE_LABEL}` : "—";
  const badge = lost ? "flow lost" : `flow ${formatAge(ageS)} · ${stale ? "stale" : "live"}`;
  const trade = ctx.trade;
  return (
    <section
      aria-label="Flow label bar"
      className={`sticky bottom-2 z-10 flex flex-col gap-2 rounded-[var(--radius-card)] border bg-surface px-3 py-2 text-[13px] shadow-[0_-6px_24px_rgba(0,0,0,.45)] ${border}`}
      data-testid="stamp-bar"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-baseline gap-2">
          <b className="text-[14px]">⚑ Label this second</b>
          <span className="text-[16px] font-bold tabular-nums" data-testid="stamp-time">
            {stampAt}
          </span>
          <span
            className={`rounded-full border px-2 text-[12px] ${lost ? "border-stop text-down-text" : stale ? "border-warn text-warn" : "border-line text-muted"}`}
            data-testid="stamp-flow"
          >
            {badge}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <CoverageButton bar={bar} open={coverageOpen} onToggle={() => setCoverageOpen((o) => !o)} />
          <span className="text-[12px] text-muted" data-testid="stamp-context">
            {trade ? `Attaches to bot trade #${trade.trade} (${trade.direction === "buy" ? "long" : "short"}) · never touches it` : "Flat · market labels"}
          </span>
          <button
            type="button"
            className={`${PILL} border-line`}
            onClick={() => bar.toggle()}
            aria-expanded={snap.armed}
            aria-keyshortcuts="L"
            data-testid="stamp-arm"
          >
            {snap.armed ? "Close (L)" : "⚑ Label (L)"}
          </button>
        </div>
      </div>

      {coverageOpen && <Coverage bar={bar} serverMs={ctx.serverMs} />}
      {snap.ask && <AskPrompt bar={bar} now={now} />}

      {snap.armed && (
        <div className="flex flex-col gap-2" data-testid="stamp-panel">
          {lost && (
            <p role="status" className="text-[12px] text-warn" data-testid="stamp-lost">
              The flow stream is lost (C10). A label needs the flow of its second, so labelling is off until the stream is
              back. Nothing is saved.
            </p>
          )}
          {stale && (
            <p role="status" className="text-[12px] text-warn" data-testid="stamp-stale">
              The flow is {formatAge(ageS)} old (C10 wants ≤ 1.5 s). You can still label: the label is saved marked stale,
              and the studies can leave it out.
            </p>
          )}
          <div role="group" aria-label="Label the stamped second" className="grid grid-cols-[repeat(auto-fit,minmax(118px,1fr))] gap-1.5">
            {STAMP_KINDS.map((k) => (
              <button
                key={k.kind}
                type="button"
                className={`flex min-h-[48px] items-center gap-1.5 rounded-lg border bg-surface px-2.5 text-left disabled:opacity-40 ${k.tone}`}
                onClick={() => void bar.stamp(k.kind, stampContext(latest.current), performance.now())}
                disabled={lost || snap.busy}
                aria-keyshortcuts={k.key}
                title={k.hint}
                data-testid={`stamp-${k.kind}`}
              >
                <span className="rounded border border-line px-1.5 text-[11px] text-muted">{k.key}</span>
                <span className="font-semibold">{k.text}</span>
              </button>
            ))}
          </div>

          {toast && (
            <div role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-chart px-2.5 py-1.5" data-testid="stamp-toast">
              <span className="text-up-text" aria-hidden>
                ✓
              </span>
              <span data-testid="stamp-toast-text">{savedText(toast.label)}</span>
              {undoLeft > 0 && (
                <button
                  type="button"
                  className={`${PILL} border-info`}
                  onClick={() => void bar.undo(performance.now())}
                  disabled={snap.busy}
                  aria-keyshortcuts="U"
                  data-testid="stamp-undo"
                >
                  Undo ({undoLeft} s)
                </button>
              )}
              {!snap.reasonOpen && !toast.label.note && (
                <button type="button" className={`${PILL} border-line`} onClick={() => bar.openReason()} aria-keyshortcuts="N" data-testid="stamp-reason-open">
                  Add a reason (N)
                </button>
              )}
              {snap.reasonOpen && <ReasonForm bar={bar} />}
            </div>
          )}
          {snap.status && (
            <p role="alert" className="text-[12px] text-warn" data-testid="stamp-status">
              {snap.status}
            </p>
          )}

          <details className="text-[12px]">
            <summary className="cursor-pointer text-muted">This page's labels ({snap.recent.length}) · what each one keeps</summary>
            <ol className="mt-1 flex flex-col gap-1 pl-4" data-testid="stamp-recent">
              {snap.recent.map((label) => (
                <li key={label.id} className="list-decimal">
                  <span>{savedText(label).replace(" saved", "")}</span>{" "}
                  <button
                    type="button"
                    className="rounded border border-line px-1.5 text-muted hover:text-text disabled:opacity-40"
                    onClick={() => void bar.remove(label.id)}
                    disabled={snap.busy}
                    aria-label={`Delete the label at ${clock(label.t)} ${ZONE_LABEL}`}
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ol>
            <label className="mt-1 flex items-center gap-1.5">
              <input type="checkbox" checked={snap.settings.ask} onChange={(event) => bar.setAsk(event.target.checked)} data-testid="stamp-ask-setting" />
              Ask me “What is this?” now and then (at a calm second, at most once every 15 min)
            </label>
          </details>
        </div>
      )}
      <p className="text-[11px] text-muted">
        Labels only: nothing here sends, moves or cancels an order. Keys: L arms or closes · 1–7 stamp · U undo · N reason ·
        Esc dismisses the ask or closes the reason.
      </p>
    </section>
  );
}

function ReasonForm({ bar }: { bar: StampBarStore }) {
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), []);
  return (
    <form
      className="flex min-w-[260px] flex-1 items-center gap-1.5"
      onSubmit={(event) => {
        event.preventDefault();
        void bar.saveReason(text);
      }}
      data-testid="stamp-reason"
    >
      <label className="flex min-w-0 flex-1 items-center gap-1.5">
        <span className="text-muted">Reason</span>
        <input
          ref={input}
          value={text}
          onChange={(event) => setText(event.target.value.slice(0, NOTE_MAX))}
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            event.preventDefault();
            event.stopPropagation();
            bar.closeReason();
          }}
          maxLength={NOTE_MAX}
          placeholder="optional, one line"
          className="min-w-0 flex-1 rounded border border-line bg-transparent px-1.5 py-0.5 text-text"
          data-testid="stamp-reason-input"
        />
      </label>
      <span className="text-[12px] tabular-nums text-muted">
        {text.length}/{NOTE_MAX}
      </span>
      <button type="submit" className={`${PILL} border-info`} data-testid="stamp-reason-save">
        Save
      </button>
    </form>
  );
}

function AskPrompt({ bar, now }: { bar: StampBarStore; now: number }) {
  const ask = bar.snap.ask;
  if (!ask) return null;
  const at = `${clock(new Date(ask.ctx.serverMs))} ${ZONE_LABEL}`;
  return (
    <div role="group" aria-labelledby="stamp-ask-title" className="flex flex-col gap-1.5 rounded-lg border border-sigma/70 bg-chart px-2.5 py-2" data-testid="stamp-ask">
      <p id="stamp-ask-title" role="status" className="text-[13px]">
        <b>What is this?</b> The flow at {at}, a random calm second: your answer is saved as an ask, judged live. Keys 1–7, or
        Esc to dismiss.
      </p>
      <div className="flex flex-wrap gap-1.5">
        {STAMP_KINDS.map((k) => (
          <button
            key={k.kind}
            type="button"
            className={`${PILL} min-h-[44px] ${k.tone}`}
            onClick={() => void bar.answer(k.kind, now)}
            title={k.hint}
            data-testid={`stamp-ask-${k.kind}`}
          >
            {k.key} · {k.text}
          </button>
        ))}
        <button type="button" className={`${PILL} min-h-[44px] border-line`} onClick={() => bar.dismissAsk()} data-testid="stamp-ask-dismiss">
          Dismiss
        </button>
      </div>
    </div>
  );
}

/** "⚑ 30 days: Asia 12 · Europe 5 · US 3 · Late US 0 · of ~30": the flow labels' coverage
 * (#371), in the bar's header; it opens the coverage panel inside the bar. Not in the status
 * strip, which stays one row. */
function CoverageButton({ bar, open, onToggle }: { bar: StampBarStore; open: boolean; onToggle: () => void }) {
  const snap = useSyncExternalStore(bar.subscribe, () => bar.snap);
  return (
    <button
      type="button"
      className={`${PILL} border-info/70`}
      onClick={onToggle}
      aria-expanded={open}
      aria-controls="stamp-coverage"
      title="Your flow labels per session, last 30 days"
      data-testid="stamp-coverage-open"
    >
      ⚑ 30 days: <span data-testid="stamp-coverage-text">{coverageChip(snap.coverage)}</span>
    </button>
  );
}

function Coverage({ bar, serverMs }: { bar: StampBarStore; serverMs: number }) {
  const snap = useSyncExternalStore(bar.subscribe, () => bar.snap);
  const c = snap.coverage;
  const noise = c ? noisePct(c) : null;
  const nowSession = serverMs > 0 ? SESSIONS.find((s) => s.session === sessionOf(serverMs))?.name : undefined;
  return (
    <section
      id="stamp-coverage"
      aria-label="Your flow labels per session, last 30 days"
      className="flex flex-col gap-2 rounded-lg border border-line bg-chart px-2.5 py-2 text-[12px]"
      data-testid="coverage"
    >
      {c ? (
        <>
          <div className="flex flex-wrap justify-between gap-1.5">
            <b>Coverage, last 30 days (target ~{SESSION_TARGET} per session)</b>
            <span className="text-muted">
              Sessions in {ZONE_LABEL}
              {nowSession ? ` · now: ${nowSession}` : ""}
            </span>
          </div>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-2">
            {SESSIONS.map((s) => {
              const count = sessionCount(c, s.session);
              const pct = Math.min(100, Math.round((count / SESSION_TARGET) * 100));
              return (
                <div key={s.session} className="flex flex-col gap-1">
                  <div className="flex justify-between gap-1.5">
                    <span>
                      {s.name} <span className="text-muted">{s.hours}</span>
                    </span>
                    <b data-testid={`coverage-${s.session}`}>
                      {count} / {SESSION_TARGET}
                    </b>
                  </div>
                  <div aria-hidden className="h-1.5 overflow-hidden rounded bg-line">
                    <div className={`h-1.5 ${pct >= 100 ? "bg-up" : "bg-info"}`} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
          <p className="text-muted">
            {c.total} labels in all ({c.live} stamped live or asked) ·{" "}
            {c.kinds.map((k) => `${kindText(k.label)} ${k.count}`).join(" · ") || "none yet"}
          </p>
          {noise !== null && noise < 25 && (
            <p className="text-warn" data-testid="coverage-noise">
              ▲ Noise is {noise} % of your labels. The model needs plain moments too: label a calm second as Noise now and then.
            </p>
          )}
        </>
      ) : (
        <p className="text-muted">Reading your flow labels…</p>
      )}
    </section>
  );
}
