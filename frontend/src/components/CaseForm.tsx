import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { CandleData, CaseData, CaseField, CaseSide, WallsData } from "../schema";
import {
  CaseSaveError,
  candleWords,
  draftProblems,
  NOTE_MAX,
  planWords,
  prefill,
  saveCase,
  SIDE_WORDS,
  toInput,
  type CaseDraft,
  type DraftProblem,
} from "../lib/cases";
import { formatPrice } from "../chart/chartData";

const PRICE_FIELDS = ["entry", "stop", "target"] as const;
type PriceField = (typeof PRICE_FIELDS)[number];
const LABELS: Record<PriceField, { label: string; hint: Record<CaseSide, string> }> = {
  entry: { label: "Entry", hint: { long: "the candle's close", short: "the candle's close" } },
  stop: { label: "Stop", hint: { long: "a tick under the candle's low", short: "a tick over the candle's high" } },
  target: { label: "Target", hint: { long: "the next wall above", short: "the next wall below" } },
};

export interface CaseFormProps {
  draft: CaseDraft;
  /** "I'd take this" for a new case, "Edit case" for a saved one. */
  title: string;
  /** The tagged candle's prices, "O 46,300.0 H … L … C …"; null when not on a chart. */
  ohlc: string | null;
  /** Step the candle: undefined when not on a chart (no buttons), null when no candle that way. */
  onEarlier?: (() => void) | null;
  onLater?: (() => void) | null;
  onChange: (field: "entry" | "stop" | "target" | "note", value: string) => void;
  onSide: (side: CaseSide) => void;
  onSave: () => void;
  onCancel: () => void;
  problems: readonly DraftProblem[];
  /** The server's refusal or a failed save, said in words. */
  error: string | null;
  saving: boolean;
  /** False when the cases folder is read only: the form shows the values and cannot save. */
  writable: boolean;
}

/** The "I'd take this" form (#203): the candle, the side, the prefilled plan and a note. A real
 * form: labelled inputs, the problems under their field (`aria-invalid`, `aria-describedby`),
 * Save and Cancel as buttons, Esc to cancel. */
export function CaseForm(props: CaseFormProps) {
  const { draft, title, ohlc, onEarlier, onLater, onChange, onSide, onSave, onCancel, problems, error, saving, writable } =
    props;
  const id = useId();
  const of = (field: CaseField) => problems.filter((p) => p.field === field);
  const plan = planWords(draft);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSave();
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onCancel();
    }
  };
  return (
    <form
      onSubmit={submit}
      onKeyDown={onKey}
      className="flex flex-col gap-3 text-[13px]"
      aria-labelledby={`${id}-title`}
      data-testid="case-form"
      noValidate
    >
      <h2 id={`${id}-title`} className="text-[15px] font-semibold">
        <span className="text-case" aria-hidden="true">
          ★{" "}
        </span>
        {title}
      </h2>
      <div className="flex flex-wrap items-center gap-2" data-testid="case-candle">
        {onEarlier !== undefined && (
          <button
            type="button"
            onClick={onEarlier ?? undefined}
            disabled={onEarlier === null}
            className="min-h-[32px] rounded-full border border-line px-2 disabled:opacity-40"
            aria-label="The candle before"
          >
            ◀
          </button>
        )}
        <span>
          <span className="text-muted">Candle: </span>
          <span className="tabular-nums">{candleWords(draft.tf, draft.candle)}</span>
          {ohlc && <span className="block text-[12px] text-muted tabular-nums">{ohlc}</span>}
        </span>
        {onLater !== undefined && (
          <button
            type="button"
            onClick={onLater ?? undefined}
            disabled={onLater === null}
            className="min-h-[32px] rounded-full border border-line px-2 disabled:opacity-40"
            aria-label="The candle after"
          >
            ▶
          </button>
        )}
      </div>
      <fieldset className="flex items-center gap-2">
        <legend className="mb-1 text-muted">Side</legend>
        {(["long", "short"] as const).map((side) => (
          <button
            key={side}
            type="button"
            aria-pressed={draft.side === side}
            onClick={() => onSide(side)}
            data-testid={`case-side-${side}`}
            className={`min-h-[36px] rounded-full border px-3 ${
              draft.side === side
                ? side === "long"
                  ? "border-up/70 bg-up/15 text-up-text"
                  : "border-down/70 bg-down/15 text-down-text"
                : "border-line text-muted"
            }`}
          >
            {SIDE_WORDS[side]}
          </button>
        ))}
      </fieldset>
      <div className="grid grid-cols-3 gap-2">
        {PRICE_FIELDS.map((field) => {
          const bad = of(field);
          const hintId = `${id}-${field}-hint`;
          return (
            <label key={field} className="flex flex-col gap-0.5">
              <span>
                {LABELS[field].label} <span className="text-muted">(optional)</span>
              </span>
              <input
                type="text"
                inputMode="decimal"
                value={draft[field]}
                onChange={(event) => onChange(field, event.target.value)}
                aria-invalid={bad.length > 0}
                aria-describedby={hintId}
                data-testid={`case-${field}`}
                className={`min-h-[32px] rounded-md border bg-chart px-2 tabular-nums ${
                  bad.length ? "border-down" : "border-line"
                }`}
              />
              <span id={hintId} className={`text-[11px] ${bad.length ? "text-down-text" : "text-muted"}`}>
                {bad.length ? `× ${bad.map((p) => p.message).join(" ")}` : `Prefilled: ${LABELS[field].hint[draft.side]}.`}
              </span>
            </label>
          );
        })}
      </div>
      {plan && (
        <p className="text-[12px] text-muted" data-testid="case-plan">
          {plan}
        </p>
      )}
      <label className="flex flex-col gap-0.5">
        <span>
          Note <span className="text-muted">(why you would take it)</span>
        </span>
        <textarea
          value={draft.note}
          maxLength={NOTE_MAX}
          rows={3}
          onChange={(event) => onChange("note", event.target.value)}
          aria-invalid={of("note").length > 0}
          aria-describedby={`${id}-note-count`}
          data-testid="case-note"
          className="rounded-md border border-line bg-chart px-2 py-1"
        />
        <span id={`${id}-note-count`} className="text-right text-[11px] text-muted">
          {draft.note.length} / {NOTE_MAX}
        </span>
      </label>
      <p className="text-[12px] text-muted">
        Saved on this machine only, in the cases journal: never sent anywhere else, and the bot never reads it. The
        analyst studies it tonight (Research page).
      </p>
      {!writable && (
        <p role="alert" className="text-[12px] text-warn">
          The cases folder is read only here: this case cannot be saved.
        </p>
      )}
      {error && (
        <p role="alert" className="text-[12px] text-down-text" data-testid="case-error">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className="min-h-[36px] rounded-full border border-line px-3">
          Cancel
        </button>
        <button
          type="submit"
          disabled={saving || !writable}
          className="min-h-[36px] rounded-full border border-case/70 bg-case/15 px-3 font-semibold text-text disabled:opacity-40"
          data-testid="case-save"
        >
          {saving ? "Saving…" : "Save case"}
        </button>
      </div>
    </form>
  );
}

export function ohlcText(c: Pick<CandleData, "open" | "high" | "low" | "close">): string {
  return `O ${formatPrice(c.open)} H ${formatPrice(c.high)} L ${formatPrice(c.low)} C ${formatPrice(c.close)}`;
}

/** The form in a modal dialog, with its state: the draft, the fields the owner typed (those are
 * never re-prefilled when the side or the candle changes), the save. `candles` (the chart's,
 * oldest first) lets ◀ ▶ step the candle; none when editing from the Research page. */
export function CaseDialog({
  initial,
  caseId,
  candles = null,
  walls = [],
  writable,
  onSaved,
  onClose,
}: {
  initial: CaseDraft;
  caseId: string | null;
  candles?: readonly CandleData[] | null;
  walls?: readonly WallsData[];
  writable: boolean;
  onSaved: (saved: CaseData) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(initial);
  const [typed, setTyped] = useState<ReadonlySet<string>>(() => new Set(caseId === null ? [] : ["entry", "stop", "target"]));
  const [problems, setProblems] = useState<readonly DraftProblem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    opener.current = document.activeElement;
    panel.current?.querySelector<HTMLElement>("[aria-pressed='true']")?.focus();
    return () => {
      if (opener.current instanceof HTMLElement) opener.current.focus();
    };
  }, []);

  const index = candles ? candles.findIndex((c) => c.start === draft.candle) : -1;
  const candle = (index >= 0 && candles ? candles[index] : null) ?? null;
  const refill = (next: CaseDraft, bar: CandleData | null): CaseDraft => {
    if (!bar) return next;
    const prices = prefill(next.side, bar, walls);
    const out = { ...next };
    for (const field of ["entry", "stop", "target"] as const) if (!typed.has(field)) out[field] = prices[field];
    return out;
  };
  const step = (by: number) => {
    if (!candles) return null;
    const bar = candles[index + by];
    if (!bar || !bar.closed) return null;
    return () => setDraft((d) => refill({ ...d, candle: bar.start }, bar));
  };
  const onChange = (field: "entry" | "stop" | "target" | "note", value: string) => {
    setTyped((t) => new Set([...t, field]));
    setDraft((d) => ({ ...d, [field]: value }));
    setProblems([]);
  };
  const onSide = (side: CaseSide) => setDraft((d) => refill({ ...d, side }, candle));
  const onSave = () => {
    const found = draftProblems(draft);
    setProblems(found);
    if (found.length) return;
    setSaving(true);
    setError(null);
    saveCase(caseId, toInput(draft))
      .then((saved) => onSaved(saved))
      .catch((e: unknown) => {
        setSaving(false);
        if (e instanceof CaseSaveError) {
          setProblems(e.problems);
          setError(e.message);
        } else {
          setError(`Not saved: ${e instanceof Error ? e.message : String(e)}. Nothing was written.`);
        }
      });
  };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-2" data-testid="case-dialog">
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={caseId === null ? "I'd take this" : "Edit case"}
        className="w-[min(480px,96vw)] rounded-[var(--radius-card)] border border-line bg-surface p-4 shadow-xl"
      >
        <CaseForm
          draft={draft}
          title={caseId === null ? "I'd take this" : "Edit case"}
          ohlc={candle ? ohlcText(candle) : null}
          onEarlier={candles ? step(-1) : undefined}
          onLater={candles ? step(1) : undefined}
          onChange={onChange}
          onSide={onSide}
          onSave={onSave}
          onCancel={onClose}
          problems={problems}
          error={error}
          saving={saving}
          writable={writable}
        />
      </div>
    </div>
  );
}
