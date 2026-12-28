// Taking over a bot trade (PRD E9, decision 2026-12-28): the Take over button on the open bot
// trade with its confirmation (the consequence, a reason from the pick list and an optional
// note), the "taken over" badge, and the optional one-line reason after each later change.
import { useState, useSyncExternalStore } from "react";
import type { ManualDesk } from "../lib/manualDesk";
import type { MarketStore } from "../lib/market";
import { noteOf, TAKEOVER_NOTE_MAX, TAKEOVER_REASONS, takenOverBadge, takeOverView } from "../lib/takeover";
import type { TakeoverReason } from "../schema";

const BUTTON = "min-h-[28px] rounded-full border px-3 text-[12px] disabled:cursor-not-allowed disabled:opacity-40";
const FIELD = "rounded border border-line bg-bg px-1.5 py-0.5 text-[12px] text-text";

/** On the open bot trade: Take over (Auto off only), or the badge once it is taken over. */
export function TakeOver({ desk, store }: { desk: ManualDesk; store: MarketStore }) {
  const state = useSyncExternalStore(store.subscribe, () => store.manual);
  const trade = useSyncExternalStore(store.subscribe, () => store.trades.open);
  const snap = useSyncExternalStore(desk.subscribe, desk.snapshot);
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState<TakeoverReason | "">("");
  const [note, setNote] = useState("");
  const badge = takenOverBadge(state, trade?.trade_id);
  if (badge) {
    return (
      <p className="mt-1 text-[12px] font-semibold text-warn" data-testid="taken-over-badge">
        {badge}
      </p>
    );
  }
  const view = takeOverView(state, trade);
  if (!view) return null;
  const busy = snap.busy.has("takeover");
  if (!asking) {
    return (
      <div className="mt-2 flex items-center gap-2">
        <button
          type="button"
          disabled={view.disabled !== null || busy}
          onClick={() => setAsking(true)}
          title={view.disabled ?? "Take the bot's trade over: you manage its stop and targets."}
          className={`${BUTTON} border-warn/70 text-text`}
          data-testid="take-over"
        >
          {busy ? "Sending…" : "Take over…"}
        </button>
        {view.disabled && (
          <span className="text-[11px] text-muted" data-testid="take-over-disabled">
            {view.disabled}
          </span>
        )}
      </div>
    );
  }
  const close = () => {
    setAsking(false);
    setReason("");
    setNote("");
  };
  return (
    <div
      role="alertdialog"
      aria-labelledby="take-over-title"
      aria-describedby="take-over-text"
      className="mt-2 flex flex-col gap-1.5 rounded border border-warn/60 p-2"
      data-testid="take-over-confirm"
    >
      <p id="take-over-title" className="text-[12px] font-semibold">
        Take over trade #{view.tradeId}?
      </p>
      <p id="take-over-text" className="text-[12px]" data-testid="take-over-consequence">
        {view.consequence}
      </p>
      <label className="flex items-center gap-2 text-[12px]">
        <span className="text-muted">Why</span>
        <select
          className={FIELD}
          value={reason}
          onChange={(e) => setReason(e.target.value as TakeoverReason | "")}
          data-testid="take-over-reason"
        >
          <option value="">Pick a reason…</option>
          {TAKEOVER_REASONS.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
      </label>
      <input
        className={FIELD}
        maxLength={TAKEOVER_NOTE_MAX}
        placeholder="Note (optional)"
        aria-label="Note (optional)"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        data-testid="take-over-note"
      />
      <div className="flex gap-2">
        <button
          type="button"
          disabled={reason === "" || busy}
          title={reason === "" ? "Pick a reason first" : undefined}
          className={`${BUTTON} border-warn bg-warn/15 font-semibold text-text`}
          onClick={() => {
            if (reason === "") return;
            void desk.takeOver(reason, noteOf(note));
            close();
          }}
          data-testid="take-over-yes"
        >
          Take over
        </button>
        <button type="button" className={`${BUTTON} border-line text-muted hover:text-text`} onClick={close} data-testid="take-over-no">
          Cancel
        </button>
      </div>
    </div>
  );
}

/** After a change to a taken-over trade: "Why? (optional)", one line, Skip closes it. */
export function ChangeReason({ desk }: { desk: ManualDesk }) {
  const snap = useSyncExternalStore(desk.subscribe, desk.snapshot);
  const [reason, setReason] = useState<TakeoverReason | "">("");
  const [note, setNote] = useState("");
  const ask = snap.ask;
  if (!ask) return null;
  const done = () => {
    setReason("");
    setNote("");
  };
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[12px]" role="group" aria-label="Why this change (optional)" data-testid="change-reason">
      <span className="text-muted">{ask.what} · why? (optional)</span>
      <select
        className={FIELD}
        value={reason}
        onChange={(e) => setReason(e.target.value as TakeoverReason | "")}
        aria-label="Reason"
        data-testid="change-reason-pick"
      >
        <option value="">Pick…</option>
        {TAKEOVER_REASONS.map((r) => (
          <option key={r} value={r}>
            {r}
          </option>
        ))}
      </select>
      <input
        className={`${FIELD} w-[140px]`}
        maxLength={TAKEOVER_NOTE_MAX}
        placeholder="Note"
        aria-label="Note"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        data-testid="change-reason-note"
      />
      <button
        type="button"
        disabled={reason === ""}
        className={`${BUTTON} border-line text-text`}
        onClick={() => {
          if (reason === "") return;
          void desk.giveReason(reason, noteOf(note));
          done();
        }}
        data-testid="change-reason-send"
      >
        Send
      </button>
      <button
        type="button"
        className={`${BUTTON} border-line text-muted hover:text-text`}
        onClick={() => {
          desk.skipReason();
          done();
        }}
        data-testid="change-reason-skip"
      >
        Skip
      </button>
    </div>
  );
}
