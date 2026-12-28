// The flow labels of a trade's playback (#326): the "Label this moment" control in the banner
// (key L) and the labels' list under the event log, with edit and delete. The flags on the charts
// are drawn by the charts (`chart/flowLabelsPrimitive.ts`).
import { useEffect, useRef, useSyncExternalStore } from "react";
import { cannotLabel, FLOW_LABEL_KINDS, kindText, LOG_TITLE, NOTE_MAX, type FlowLabels } from "../lib/flowLabels";
import type { ReviewPlayer } from "../lib/reviewPlayer";
import { clock, ZONE_LABEL } from "../lib/time";

const BUTTON = "rounded-full border border-info/60 px-2 py-0.5 text-text disabled:opacity-40";
const SMALL = "rounded border border-line px-1 text-muted hover:text-text disabled:opacity-40";

/** Pauses the playback and opens the form at the playback time (the button and key L). */
export function openLabel(labels: FlowLabels, player: ReviewPlayer): void {
  if (cannotLabel(labels.review) !== null || !labels.snap.writable) return;
  player.pause();
  labels.open(player.state.t);
}

/** The banner's control: the button, then the form while it is open. */
export function FlowLabelControl({ labels, player }: { labels: FlowLabels; player: ReviewPlayer }) {
  const snap = useSyncExternalStore(labels.subscribe, () => labels.snap);
  const why = cannotLabel(labels.review) ?? (snap.writable ? null : "the labels' folder is read only here");
  return (
    <div className="flex w-full flex-wrap items-center gap-2">
      <button
        type="button"
        className={BUTTON}
        onClick={() => openLabel(labels, player)}
        disabled={why !== null || snap.form !== null}
        aria-label="Label this moment's flow (L)"
        aria-keyshortcuts="L"
        title={why ?? "Label this moment's flow (L)"}
        data-testid="flow-label-open"
      >
        ⚑ Label this moment
      </button>
      {snap.form && <LabelFormView labels={labels} />}
      <span className="text-muted" role="status" data-testid="flow-label-status">
        {snap.status}
      </span>
    </div>
  );
}

function LabelFormView({ labels }: { labels: FlowLabels }) {
  const snap = useSyncExternalStore(labels.subscribe, () => labels.snap);
  const first = useRef<HTMLInputElement>(null);
  const form = snap.form;
  const editing = form?.id ?? null;
  useEffect(() => first.current?.focus(), [editing]);
  if (!form) return null;
  const at = `${clock(form.t)} ${ZONE_LABEL}`;
  return (
    <form
      className="flex w-full flex-wrap items-center gap-2 rounded border border-info/40 px-2 py-1"
      aria-label={`${form.id ? "Edit the flow label" : "Label the flow"} at ${at}`}
      data-testid="flow-label-form"
      onSubmit={(event) => {
        event.preventDefault();
        void labels.save();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          labels.close();
        }
      }}
    >
      <fieldset className="flex flex-wrap items-center gap-2">
        <legend className="sr-only">The flow at {at}</legend>
        <span className="tabular-nums text-text">{at}</span>
        {FLOW_LABEL_KINDS.map(({ kind, text }) => (
          <label key={kind} className="flex items-center gap-1">
            <input
              ref={kind === form.kind ? first : undefined}
              type="radio"
              name="flow-label"
              value={kind}
              checked={form.kind === kind}
              onChange={() => labels.change({ kind })}
              data-testid={`flow-label-kind-${kind}`}
            />
            {text}
          </label>
        ))}
      </fieldset>
      <label className="flex min-w-[200px] flex-1 items-center gap-1">
        <span className="text-muted">Note</span>
        <input
          type="text"
          className="min-w-0 flex-1 rounded border border-line bg-transparent px-1 text-text"
          maxLength={NOTE_MAX}
          value={form.note}
          onChange={(event) => labels.change({ note: event.target.value })}
          placeholder="optional"
          aria-describedby="flow-label-note-count"
          data-testid="flow-label-note"
        />
        <span id="flow-label-note-count" className="tabular-nums text-muted">
          {form.note.length}/{NOTE_MAX}
        </span>
      </label>
      <button type="submit" className={BUTTON} disabled={snap.busy} data-testid="flow-label-save">
        Save
      </button>
      <button type="button" className={BUTTON} onClick={() => labels.close()} data-testid="flow-label-cancel">
        Cancel
      </button>
    </form>
  );
}

/** The labels under the event log: each one's time (click: the playback goes there), edit, delete. */
export function FlowLabelLog({ labels, player }: { labels: FlowLabels; player: ReviewPlayer }) {
  const snap = useSyncExternalStore(labels.subscribe, () => labels.snap);
  return (
    <div className="mt-1 text-[12px]" data-testid="flow-label-log">
      <div className="text-muted">{LOG_TITLE}</div>
      {snap.labels.length === 0 ? (
        <p className="text-muted" data-testid="flow-label-log-empty">
          {snap.loaded ? "No flow label yet: press L to label the moment." : "Reading your flow labels…"}
        </p>
      ) : (
        <ol className="max-h-24 overflow-y-auto" aria-label="Your flow labels of this trade">
          {snap.labels.map((label) => (
            <li key={label.id} className="flex items-center gap-1 text-text" data-testid="flow-label-item">
              <button
                type="button"
                className="tabular-nums underline decoration-dotted"
                onClick={() => {
                  player.pause();
                  player.seek(Date.parse(label.t) / 1000);
                }}
                aria-label={`Play back from ${clock(label.t)} ${ZONE_LABEL}`}
              >
                {clock(label.t)}
              </button>
              <span>
                ⚑ {kindText(label.label)}
                {label.note ? `: ${label.note}` : ""}
              </span>
              <button
                type="button"
                className={SMALL}
                disabled={snap.busy || !snap.writable || label.source !== "review"}
                onClick={() => labels.edit(label.id)}
                aria-label={`Edit the label at ${clock(label.t)}`}
                title={label.source !== "review" ? "Stamped live on the Cockpit (#371): delete it, or keep it" : undefined}
                data-testid="flow-label-edit"
              >
                Edit
              </button>
              <button
                type="button"
                className={SMALL}
                disabled={snap.busy || !snap.writable}
                onClick={() => void labels.remove(label.id)}
                aria-label={`Delete the label at ${clock(label.t)}`}
                data-testid="flow-label-delete"
              >
                Delete
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
