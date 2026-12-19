import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  changeText,
  changeTime,
  DAY_HINT,
  DAY_LABEL,
  DAY_TYPES,
  fetchPreview,
  fetchSettings,
  notNumbers,
  parseAll,
  previewTitle,
  previewWalls,
  problemFor,
  rangeText,
  Refused,
  refusalText,
  resetConsequence,
  resetWidths,
  sameWidths,
  SAVE_CONSEQUENCE,
  saveWidths,
  SIDE_LABEL,
  SIDES,
  sourceText,
  toText,
  type WidthsText,
} from "../lib/rangeSettings";
import { clock, ZONE_LABEL } from "../lib/time";
import type { DayType, RangeProblem, RangeSettingsView, RangeSide, RangesPreview } from "../schema";

/** A failed read is tried again this often; typing waits this long before asking for a preview. */
export const RETRY_MS = 30_000;
export const PREVIEW_WAIT_MS = 250;
const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";
const BUTTON = "min-h-[36px] rounded-md border px-3 text-[13px] disabled:cursor-not-allowed disabled:opacity-40";

type Load = { state: "loading" } | { state: "ready"; view: RangeSettingsView } | { state: "error"; failed: string };
type Outcome = { text: string } | null;
/** The server's preview, and the widths it was computed for (JSON), so a stale one is not shown. */
type Preview = { key: string; data: RangesPreview } | { key: string; failed: string };

function useSettings() {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  useEffect(() => {
    const abort = new AbortController();
    let timer: number | undefined;
    fetchSettings(abort.signal)
      .then((view) => setLoad({ state: "ready", view }))
      .catch((error: unknown) => {
        if (abort.signal.aborted) return;
        setLoad((current) =>
          current.state === "ready" ? current : { state: "error", failed: error instanceof Error ? error.message : String(error) },
        );
        timer = window.setTimeout(() => setAttempt((n) => n + 1), RETRY_MS);
      });
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [attempt]);
  return { load, setLoad, retry };
}

/** The Settings page (#166): the wall ranges' half-widths per side and day type, a preview of the
 * ranges they give today (computed by the server), Save and Reset with their consequences, and
 * the recent changes. It writes only these widths; the constitution's limits are never here. */
export function SettingsPage() {
  const { load, setLoad, retry } = useSettings();
  const [version, setVersion] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const onSaved = (view: RangeSettingsView, what: "save" | "reset") => {
    setLoad({ state: "ready", view });
    setVersion((n) => n + 1); // the form starts again from the saved values
    setNotice(
      what === "save"
        ? `✓ Saved at ${clock(new Date())} ${ZONE_LABEL}. The walls recorder uses these widths from its next minute; ranges already recorded and open trades keep theirs.`
        : `✓ Back to the env widths at ${clock(new Date())} ${ZONE_LABEL}. The walls recorder uses them from its next minute.`,
    );
  };
  return (
    <main className="flex min-w-0 flex-col gap-2" aria-labelledby="settings-title">
      <header className={`${CARD} px-3 py-2`}>
        <h1 id="settings-title" className="text-[15px] font-semibold">
          Settings · wall ranges
        </h1>
        <p className="text-[12px] text-muted">
          The half-width of each wall range, in % of the wall, for the call and the put ranges and each type of day (UTC). The walls
          recorder applies a change from its next minute: no deploy, no restart.
        </p>
        <p className="text-[12px] text-muted">
          No login yet: this page works on this machine only (127.0.0.1). The constitution&apos;s limits are not settings and are never
          editable here.
        </p>
      </header>

      {load.state === "loading" && (
        <p className={`${CARD} px-3 py-6 text-center text-muted`} role="status" data-testid="settings-loading">
          Reading the wall-range settings…
        </p>
      )}
      {load.state === "error" && (
        <div className={`${CARD} px-3 py-6 text-center`} role="alert" data-testid="settings-error">
          <p className="text-down-text">Could not read the settings: {load.failed}.</p>
          <p className="text-muted">
            Retrying in {RETRY_MS / 1000} s.{" "}
            <button type="button" className="underline" onClick={retry}>
              Retry now
            </button>
          </p>
        </div>
      )}
      {load.state === "ready" && (
        <WidthsForm key={version} view={load.view} notice={notice} onSaved={onSaved} />
      )}
    </main>
  );
}

function WidthsForm({
  view,
  notice,
  onSaved,
}: {
  view: RangeSettingsView;
  notice: string | null;
  onSaved: (view: RangeSettingsView, what: "save" | "reset") => void;
}) {
  const [text, setText] = useState<WidthsText>(() => toText(view.active));
  const [preview, setPreview] = useState<Preview>({ key: JSON.stringify(view.active), data: view.preview });
  const [busy, setBusy] = useState<"save" | "reset" | null>(null);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [refused, setRefused] = useState<{ key: string; problems: RangeProblem[] } | null>(null);

  const parsed = useMemo(() => parseAll(text), [text]);
  const key = parsed === null ? null : JSON.stringify(parsed);
  const typos = useMemo(() => new Set(notNumbers(text)), [text]);
  const dirty = parsed !== null && !sameWidths(parsed, view.active);

  // the server's preview of what is typed, a moment after the last key
  useEffect(() => {
    if (parsed === null || key === null || key === preview.key) return;
    const abort = new AbortController();
    const timer = window.setTimeout(() => {
      fetchPreview(parsed, abort.signal)
        .then((data) => setPreview({ key, data }))
        .catch((error: unknown) => {
          if (!abort.signal.aborted) setPreview({ key, failed: error instanceof Error ? error.message : String(error) });
        });
    }, PREVIEW_WAIT_MS);
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [parsed, key, preview.key]);

  const current = preview.key === key ? preview : null;
  const problems: RangeProblem[] = [
    ...(current && "data" in current ? current.data.problems : []),
    ...(refused && refused.key === key ? refused.problems : []),
  ];
  const canSave = view.writable && dirty && problems.length === 0 && busy === null;

  const edit = (side: RangeSide, day: DayType, value: string) => {
    setText((t) => ({ ...t, [side]: { ...t[side], [day]: value } }));
    setOutcome(null);
  };

  const run = (what: "save" | "reset", action: () => Promise<RangeSettingsView>, sentKey: string | null) => {
    setBusy(what);
    setOutcome(null);
    action()
      .then((saved) => onSaved(saved, what))
      .catch((error: unknown) => {
        setBusy(null);
        if (error instanceof Refused) {
          if (sentKey !== null && error.problems.length > 0) setRefused({ key: sentKey, problems: error.problems });
          setOutcome({ text: `Refused, nothing was written: ${error.message}.` });
          return;
        }
        const failed = error instanceof Error ? error.message : String(error);
        setOutcome({ text: `Could not ${what === "save" ? "save" : "reset"}: ${failed}. Reload the page to see the active widths.` });
      });
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!canSave || parsed === null) return;
    run("save", () => saveWidths(parsed), key);
  };

  const today = current && "data" in current ? current.data.day_type : view.preview.day_type;

  return (
    <>
      <section className={`${CARD} px-3 py-2`} aria-labelledby="active-title">
        <h2 id="active-title" className="text-[13px] font-semibold">
          Active now
        </h2>
        <p className="text-[12px] text-muted" data-testid="settings-source">
          From {sourceText(view)}.
        </p>
        {view.problem && (
          <p role="status" className="mt-1 rounded-md border border-warn/60 bg-warn/10 px-2 py-1 text-[12px] text-warn" data-testid="settings-file-ignored">
            The settings file was ignored ({view.problem}). The env widths apply until it is fixed or saved again from here.
          </p>
        )}
        {!view.writable && (
          <p role="status" className="mt-1 rounded-md border border-warn/60 bg-warn/10 px-2 py-1 text-[12px] text-warn" data-testid="settings-read-only">
            The monitor cannot write its settings folder here (the settings volume is not mounted writable): the widths are shown,
            saving is off. scripts/deploy.sh ranges set still works.
          </p>
        )}
      </section>

      <form className={`${CARD} flex flex-col gap-2 px-3 py-2`} onSubmit={onSubmit} aria-labelledby="widths-title" noValidate>
        <h2 id="widths-title" className="text-[13px] font-semibold">
          Half-widths, % of the wall
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] border-collapse text-left" data-testid="widths-table">
            <caption className="sr-only">The wall ranges&apos; half-widths in percent, by side and type of day</caption>
            <thead>
              <tr className="border-b border-line text-[11px] text-muted">
                <th scope="col" className="px-2 py-1 font-normal">
                  Side
                </th>
                {DAY_TYPES.map((day) => (
                  <th key={day} scope="col" className="px-2 py-1 font-normal" title={DAY_HINT[day]}>
                    <span className={day === today ? "font-semibold text-text" : undefined}>{DAY_LABEL[day]}</span>
                    {day === today && <span className="ml-1 rounded-sm border border-info px-1 text-info">today</span>}
                    <span className="block text-[10px]">{DAY_HINT[day]}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {SIDES.map((side) => (
                <tr key={side} className="border-b border-line align-top">
                  <th scope="row" className="px-2 py-2 text-[13px] font-semibold">
                    {SIDE_LABEL[side]}
                  </th>
                  {DAY_TYPES.map((day) => {
                    const id = `width-${side}-${day}`;
                    const typo = typos.has(`${side}-${day}`);
                    const problem = problemFor(problems, side, day);
                    const changed = parsed !== null && parsed[side][day] !== view.active[side][day];
                    const error = typo ? "Enter a number, like 0.15." : problem ? refusalText(problem) : null;
                    return (
                      <td key={day} className="px-2 py-2">
                        <label htmlFor={id} className="sr-only">
                          {SIDE_LABEL[side]}, {DAY_LABEL[day]} day, half-width in %
                        </label>
                        <div className="flex items-center gap-1">
                          <input
                            id={id}
                            data-testid={id}
                            type="text"
                            inputMode="decimal"
                            autoComplete="off"
                            value={text[side][day]}
                            onChange={(e) => edit(side, day, e.target.value)}
                            aria-invalid={error !== null}
                            aria-describedby={error ? `${id}-error` : undefined}
                            disabled={!view.writable}
                            className={`min-h-[36px] w-24 rounded-md border bg-bg px-2 text-right text-[13px] tabular-nums text-text ${
                              error ? "border-down-text" : changed ? "border-info" : "border-line"
                            }`}
                          />
                          <span className="text-muted">%</span>
                          {changed && !error && <span className="text-[11px] text-info">changed</span>}
                        </div>
                        {error && (
                          <p id={`${id}-error`} className="mt-1 text-[12px] text-down-text" data-testid={`${id}-error`} title={problem?.message}>
                            × {error}
                          </p>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div aria-live="polite" data-testid="order-errors">
          {SIDES.map((side) => {
            const order = problemFor(problems, side, "order");
            return order ? (
              <p key={side} className="text-[12px] text-down-text" title={order.message}>
                × {refusalText(order)}
              </p>
            ) : null;
          })}
        </div>

        <div className="flex flex-wrap items-start gap-x-4 gap-y-2 border-t border-line pt-2">
          <div className="flex max-w-[460px] flex-col gap-1">
            <button
              type="submit"
              className={`${BUTTON} self-start border-info bg-info/15 font-semibold text-text`}
              disabled={!canSave}
              aria-describedby="save-consequence"
              data-testid="settings-save"
            >
              {busy === "save" ? "Saving…" : "Save widths"}
            </button>
            <p id="save-consequence" className="text-[12px] text-muted">
              {SAVE_CONSEQUENCE}
            </p>
          </div>
          <div className="flex max-w-[460px] flex-col gap-1">
            <button
              type="button"
              className={`${BUTTON} self-start border-line text-text`}
              disabled={!view.writable || view.source === "env" || busy !== null}
              aria-describedby="reset-consequence"
              onClick={() => run("reset", resetWidths, null)}
              data-testid="settings-reset"
            >
              {busy === "reset" ? "Resetting…" : "Reset to defaults"}
            </button>
            <p id="reset-consequence" className="text-[12px] text-muted">
              {view.source === "env" ? "The env widths already apply: there is no settings file to remove." : resetConsequence(view.defaults)}
            </p>
          </div>
        </div>
        <div aria-live="polite">
          {outcome && (
            <p className="text-[12px] text-down-text" data-testid="settings-outcome" role="alert">
              {outcome.text}
            </p>
          )}
          {!outcome && notice && !dirty && (
            <p className="text-[12px] text-up-text" data-testid="settings-saved" role="status">
              {notice}
            </p>
          )}
        </div>
      </form>

      <PreviewCard preview={current} fallback={view.preview} typing={parsed !== null && current === null} typos={typos.size > 0} />

      <section className={`${CARD} px-3 py-2`} aria-labelledby="history-title">
        <h2 id="history-title" className="text-[13px] font-semibold">
          Recent changes
        </h2>
        {view.history.length === 0 ? (
          <p className="text-[12px] text-muted" data-testid="settings-history-empty">
            No change yet from this page or adl-walls ranges.
          </p>
        ) : (
          <ol className="text-[12px]" data-testid="settings-history">
            {view.history.map((change, i) => (
              <li key={i} className="border-b border-line py-1 last:border-b-0">
                <span className="tabular-nums text-muted">{changeTime(change)}</span> · <span className="text-muted">{change.by}</span> ·{" "}
                {changeText(change)}
              </li>
            ))}
          </ol>
        )}
      </section>
    </>
  );
}

function PreviewCard({
  preview,
  fallback,
  typing,
  typos,
}: {
  preview: Preview | null;
  fallback: RangesPreview;
  typing: boolean;
  typos: boolean;
}) {
  const data = preview && "data" in preview ? preview.data : null;
  const shown = data ?? fallback;
  const stale = data === null;
  return (
    <section className={`${CARD} px-3 py-2`} aria-labelledby="preview-title" data-testid="settings-preview">
      <h2 id="preview-title" className="text-[13px] font-semibold">
        Preview · the ranges these widths give today
      </h2>
      <p className="text-[12px]" data-testid="preview-title">
        {previewTitle(shown)}
      </p>
      <p className="text-[12px] text-muted">{previewWalls(shown)}</p>
      <p aria-live="polite" className="text-[12px] text-muted" data-testid="preview-state">
        {typos
          ? "The preview waits for numbers in every box."
          : preview && "failed" in preview
            ? `Could not compute the preview: ${preview.failed}. Saving still checks the widths.`
            : typing
              ? "Computing the preview…"
              : null}
      </p>
      {shown.ranges.length > 0 && (
        <div className={`overflow-x-auto ${stale ? "opacity-45" : ""}`}>
          <table className="w-full min-w-[520px] border-collapse text-left text-[13px] tabular-nums" data-testid="preview-table">
            <caption className="sr-only">Each ranked wall&apos;s range as recorded now and with the widths typed</caption>
            <thead>
              <tr className="border-b border-line text-[11px] text-muted">
                <th scope="col" className="px-2 py-1 font-normal">
                  Wall
                </th>
                <th scope="col" className="px-2 py-1 text-right font-normal">
                  Strike
                </th>
                <th scope="col" className="px-2 py-1 text-right font-normal">
                  Range recorded now
                </th>
                <th scope="col" className="px-2 py-1 text-right font-normal">
                  With these widths
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.ranges.map((r) => {
                const differs = r.changed;
                return (
                  <tr key={`${r.side}-${r.rank}`} className="border-b border-line last:border-b-0" data-testid={`preview-${r.side}-${r.rank}`}>
                    <th scope="row" className="px-2 py-1 font-normal">
                      {r.side === "call" ? "▲ Call" : "▼ Put"} {r.rank}
                    </th>
                    <td className="px-2 py-1 text-right">{r.wall.toLocaleString("en-US")}</td>
                    <td className="px-2 py-1 text-right text-muted">{rangeText(r.recorded_low, r.recorded_high)}</td>
                    <td className={`px-2 py-1 text-right ${differs ? "font-semibold text-info" : ""}`}>
                      {rangeText(r.low, r.high)}
                      {differs && <span className="ml-1 text-[11px] font-normal">changed</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
