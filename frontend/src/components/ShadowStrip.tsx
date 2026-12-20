import { memo, useState } from "react";
import type { ShadowDay } from "../schema";
import { levelPrice } from "../lib/shadow";
import { announcement, STRIP_MAX, type StripEntry } from "../lib/shadowMarks";
import { clock, utcExact, ZONE_LABEL } from "../lib/time";

/** One detection: a button that selects it (the DOM row and the 30 s chart show where it is). */
const StripItem = memo(function StripItem({
  entry,
  selected,
  queued,
  flash,
  onSelect,
}: {
  entry: StripEntry;
  selected: boolean;
  queued: boolean;
  /** True when it came after the strip first filled: it flashes once (not under reduced motion). */
  flash: boolean;
  onSelect: (entry: StripEntry) => void;
}) {
  // Kept from the first render: an entry flashes once, when it arrives.
  const [arrived] = useState(flash ? "strip-flash" : "");
  return (
    <li>
      <button
        type="button"
        aria-pressed={selected}
        onClick={() => onSelect(entry)}
        data-testid={`strip-${entry.id}`}
        data-queued={queued || undefined}
        className={`w-full border-t border-line px-1.5 py-1 text-left ${arrived} ${
          selected ? "bg-shadow/15 outline outline-1 -outline-offset-1 outline-shadow" : ""
        } ${queued ? "border-l-[3px] border-l-warn" : ""}`}
      >
        <span className="block whitespace-nowrap">
          <span aria-hidden className="text-shadow">{entry.glyph} </span>
          <span title={utcExact(entry.time)}>{clock(entry.time)}</span> ·{" "}
          <span className="font-semibold" data-testid="strip-title">{entry.title}</span> · {levelPrice(entry.price)}
          {queued && <span className="ml-1 text-warn">new while paused</span>}
        </span>
        {entry.evidence && <span className="block text-muted">{entry.evidence}</span>}
      </button>
    </li>
  );
});

/** "Shadow saw · last 20" (#182): the detector's last detections, newest first, one per mark,
 * each a button that selects it; Escape clears the selection (the page listens). While the DOM
 * is paused new detections still come in, marked "new while paused". */
export function ShadowStrip({
  day,
  entries,
  selectedId,
  onSelect,
  queued,
  paused,
  failedAt,
  flowLost = false,
  detectorOff = false,
}: {
  day: ShadowDay | null;
  entries: StripEntry[];
  selectedId: string | null;
  onSelect: (entry: StripEntry) => void;
  /** The ids that came in while paused. */
  queued: ReadonlySet<string>;
  paused: boolean;
  /** When the last read failed (ms since the epoch), null when it worked. */
  failedAt: number | null;
  /** The flow stream is lost: the lane froze with the ladder, but the strip is read on its own. */
  flowLost?: boolean;
  /** The live marks' message says the detector (or its per-second marks) is off (#201). */
  detectorOff?: boolean;
}) {
  // The entries the strip had when it first filled do not flash; later ones do.
  const [first, setFirst] = useState<Set<string> | null>(null);
  if (first === null && day) setFirst(new Set(entries.map((e) => e.id)));
  // Only defended levels and shadow entries are announced, the newest one a read brings and
  // nothing while paused: at most one a read (one each 30 s), well under one per 5 s.
  const fresh = paused || first === null ? undefined : entries.find((e) => e.announce && !first.has(e.id));
  const [said, setSaid] = useState<{ id: string; text: string } | null>(null);
  if (fresh && fresh.id !== said?.id) setSaid({ id: fresh.id, text: announcement(fresh) });

  const read = day ? `read ${clock(day.as_of)} ${ZONE_LABEL}` : "reading…";
  return (
    <section className="mt-2 text-[12px]" aria-label={`Shadow saw · last ${STRIP_MAX}`} data-testid="shadow-strip">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold text-shadow">Shadow saw · last {STRIP_MAX}</h3>
        <span className={failedAt === null ? "text-muted" : "text-warn"} data-testid="strip-read">
          {read}
          {failedAt !== null && ` · could not refresh at ${clock(new Date(failedAt))}, retrying at the next close`}
        </span>
      </div>
      {flowLost && (
        <p className="mt-0.5 text-muted" data-testid="strip-flow-lost">
          The shadow's detections keep coming in the strip: they are read separately.
        </p>
      )}
      {detectorOff && entries.length > 0 && (
        <p className="mt-0.5 text-muted" data-testid="strip-off">
          The shadow detector is off: these are earlier detections.
        </p>
      )}
      <p className="sr-only" aria-live="polite" data-testid="strip-announce">
        {said?.text ?? ""}
      </p>
      <div className="mt-1 overflow-y-auto" style={{ height: 236 }} data-testid="strip-box">
        {day && !day.journal_found ? (
          <p className="py-1 text-muted" data-testid="strip-empty">
            No journal found: the monitor reads the bot's journal read only.
          </p>
        ) : entries.length === 0 && detectorOff ? (
          <p className="py-1 text-muted" data-testid="strip-empty">
            The shadow detector is off: nothing to show.
          </p>
        ) : entries.length === 0 ? (
          <p className="py-1 text-muted" data-testid="strip-empty">
            Nothing seen today. At each 30 s close the shadow looks for a level tested at least twice with a flow sign
            (absorption, a DOM refill or delta turning); every second it looks for icebergs, absorption near the price,
            levels being tested and the breakout area.
            {day && ` Last read ${clock(day.as_of)} ${ZONE_LABEL}: nothing new.`}
          </p>
        ) : (
          <ol data-testid="strip-list">
            {entries.map((e) => (
              <StripItem
                key={e.id}
                entry={e}
                selected={e.id === selectedId}
                queued={queued.has(e.id)}
                flash={first !== null && !first.has(e.id)}
                onSelect={onSelect}
              />
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
