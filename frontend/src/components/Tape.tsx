import { memo, useId, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { HALF_LIVES, meter, type HalfLife } from "../lib/aggression";
import type { FlowStore } from "../lib/flow";
import { useMediaQuery } from "../lib/hooks";
import { LARGE_BTC, type Print } from "../lib/prints";
import {
  DRAWN_ROWS,
  flashClass,
  formatBtc,
  formatRange,
  formatSigned,
  formatTime,
  formatUsdK,
  isFresh,
  summarize,
  summaryLine,
  tapeRows,
} from "../lib/tape";
import { sinceLabel, utcExact } from "../lib/time";
import { isAbsorbed, isIceberg, withTurns, type TapeShadow } from "../lib/shadowMarks";
import {
  formatThreshold,
  MAX_BTC,
  MIN_BTC,
  parseThreshold,
  PRESETS,
  rowBackground,
} from "../lib/tapeFilters";

const CUSTOM = "custom";
/** A tape row's height (px): the boxes are sized in rows (#113). */
export const ROW_PX = 20;

function useRevision(store: FlowStore): number {
  return useSyncExternalStore(store.subscribe, () => store.revision);
}

function Card({
  title,
  children,
  testId,
  control,
  grip,
  notice,
}: {
  title: string;
  children: ReactNode;
  testId: string;
  control?: ReactNode;
  /** The panel's move handle on the Overview's grid (#156). */
  grip?: ReactNode;
  /** #330: what time the panel shows while a trade is reviewed (live, or the replay's state). */
  notice?: ReactNode;
}) {
  return (
    <section
      className="flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-3"
      data-testid={testId}
      aria-label={title}
    >
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[13px] font-semibold" data-testid={`${testId}-title`}>
          {title}
        </h2>
        <div className="flex items-center gap-1">
          {control}
          {grip}
        </div>
      </div>
      {notice}
      {children}
    </section>
  );
}

function Toggle({
  pressed,
  onClick,
  children,
  label,
  testId,
}: {
  pressed: boolean;
  onClick: () => void;
  children: ReactNode;
  label?: string;
  testId?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      aria-label={label}
      data-testid={testId}
      onClick={onClick}
      className={`rounded-full border px-2 py-0.5 text-[12px] ${
        pressed ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
      }`}
    >
      {children}
    </button>
  );
}


/** The aggression meter (#113): buy against sell of the prints >= the lower tape filter,
 * decayed with a half-life of 5, 15 or 60 s; the net with its direction and speed; and the
 * cumulative net delta since 00:00 UTC. Also the tapes' "Aggregate prints" switch. */
export function AggressionMeter({
  store,
  minBtc,
  halfLife,
  onHalfLife,
  aggregate,
  onAggregate,
  grip,
  notice,
  idle,
}: {
  store: FlowStore;
  minBtc: number;
  halfLife: HalfLife;
  onHalfLife: (h: HalfLife) => void;
  aggregate: boolean;
  onAggregate: (on: boolean) => void;
  grip?: ReactNode;
  notice?: ReactNode;
  idle?: string;
}) {
  useRevision(store);
  const m = meter(store.prints, minBtc, halfLife, store.serverNow);
  const total = m.buy + m.sell;
  const buyPct = total > 0 ? (100 * m.buy) / total : 50;
  const day = store.day.cumulative(minBtc);
  const since = store.day.since;
  const sinceText = sinceLabel(since);
  const arrow = m.net > 0 ? "▲" : m.net < 0 ? "▼" : "";
  const tone = (v: number) => (v > 0 ? "text-up-text" : v < 0 ? "text-down-text" : "text-muted");
  const label =
    `Aggression, half-life ${halfLife} s: buy ${formatBtc(m.buy)} BTC, sell ${formatBtc(m.sell)} BTC, ` +
    `net ${formatSigned(m.net)} BTC, ${formatSigned(m.speed)} BTC per second`;
  return (
    <Card
      title={`Aggression ≥ ${formatThreshold(minBtc)} BTC`}
      testId="aggression"
      grip={grip}
      notice={notice}
      control={
        <div className="flex items-center gap-1" role="group" aria-label="Half-life">
          <span className="mr-0.5 text-[12px] text-muted">Half-life</span>
          {HALF_LIVES.map((h) => (
            <Toggle key={h} pressed={halfLife === h} onClick={() => onHalfLife(h)} label={`Half-life ${h} s`}>
              {h} s
            </Toggle>
          ))}
        </div>
      }
    >
      <div className="flex h-2.5 overflow-hidden rounded-full bg-line" role="img" aria-label={label} data-testid="aggression-meter">
        {total > 0 && (
          <>
            <div className="bg-up" style={{ width: `${buyPct}%` }} />
            <div className="bg-down" style={{ width: `${100 - buyPct}%` }} />
          </>
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap justify-between gap-x-3 text-[12px]">
        <span className="text-up-text" data-testid="aggression-buy">▲ Buy {formatBtc(m.buy)} BTC</span>
        <span className="text-down-text" data-testid="aggression-sell">▼ Sell {formatBtc(m.sell)} BTC</span>
        <span className={tone(m.net)} data-testid="aggression-net">
          Net {formatSigned(m.net)} BTC {arrow && `${arrow} ${formatBtc(Math.abs(m.speed))} BTC/s`}
        </span>
      </div>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[12px]">
        <span data-testid="aggression-day">
          <span className="text-muted" title={since === null ? undefined : utcExact(since)}>Since {sinceText}: </span>
          {day === null ? (
            <span className="text-muted">waiting for the server</span>
          ) : (
            <span className={tone(day)}>net {formatSigned(day)} BTC</span>
          )}
        </span>
        <Toggle pressed={aggregate} onClick={() => onAggregate(!aggregate)} testId="aggregate-switch">
          Aggregate prints
        </Toggle>
      </div>
      {!store.connected && <p className="mt-1 text-muted">{idle ?? "Waiting for the flow stream…"}</p>}
    </Card>
  );
}

/** The tape's size filter: the presets, or a custom value from 0.01 to 1000 BTC (#102). */
function ThresholdPicker({
  name,
  value,
  onChange,
  testId,
}: {
  name: string;
  value: number;
  onChange: (btc: number) => void;
  testId: string;
}) {
  const id = useId();
  const preset = PRESETS.includes(value);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(String(value));
  const parsed = parseThreshold(text);
  const apply = () => {
    if (parsed === null) return;
    onChange(parsed);
    setEditing(false);
  };
  return (
    <div className="flex items-center gap-1.5 text-[12px]">
      <label htmlFor={id} className="text-muted">
        Filter
      </label>
      <select
        id={id}
        aria-label={`${name} size filter, BTC`}
        data-testid={`${testId}-filter`}
        className="rounded-md border border-line bg-bg px-1.5 py-0.5 text-text focus-visible:outline-2 focus-visible:outline-info"
        value={editing ? CUSTOM : preset ? String(value) : CUSTOM}
        onChange={(e) => {
          if (e.target.value === CUSTOM) {
            setText(String(value));
            setEditing(true);
          } else {
            setEditing(false);
            onChange(Number(e.target.value));
          }
        }}
      >
        {PRESETS.map((p) => (
          <option key={p} value={String(p)}>
            ≥ {formatThreshold(p)} BTC
          </option>
        ))}
        <option value={CUSTOM}>{preset ? "Custom…" : `Custom: ≥ ${formatThreshold(value)} BTC`}</option>
      </select>
      {editing && (
        <form
          className="flex items-center gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            apply();
          }}
        >
          <input
            type="text"
            inputMode="decimal"
            aria-label={`${name} custom size filter, ${MIN_BTC} to ${MAX_BTC} BTC`}
            aria-invalid={parsed === null}
            data-testid={`${testId}-custom`}
            className="w-16 rounded-md border border-line bg-bg px-1.5 py-0.5 text-right text-text focus-visible:outline-2 focus-visible:outline-info"
            value={text}
            onChange={(e) => setText(e.target.value)}
            autoFocus
          />
          <button
            type="submit"
            disabled={parsed === null}
            className="rounded-md border border-line px-1.5 py-0.5 text-text disabled:text-muted"
          >
            Set
          </button>
          {parsed === null && <span className="text-warn">0.01–1000</span>}
        </form>
      )}
    </div>
  );
}

/** One row: memoised on its print, so a frame redraws only the rows that are new or grew. */
const TapeRow = memo(function TapeRow({
  print,
  minBtc,
  flash,
  lane,
  absorbed,
  iceberg = false,
}: {
  print: Print;
  minBtc: number;
  /** The flash class when the row is new (#113), "" otherwise or under reduced motion. */
  flash: string;
  /** The S column (#182: the "Shadow" switch on). */
  lane: boolean;
  /** ▣: the print is part of an absorption the shadow saw (at a defended level, or live: #201). */
  absorbed: boolean;
  /** ◇: the print hit an iceberg the shadow saw (#201). */
  iceberg?: boolean;
}) {
  // Kept from the row's first render: a row flashes once, when it arrives.
  const [arrived] = useState(flash);
  const fills = print.fills.length;
  return (
    // On the tint every cell is in `text`, >= 4.5:1 up to the 40 % tint; the side keeps its
    // ▲ Buy / ▼ Sell, so colour is never the only signal.
    <tr
      data-side={print.side}
      data-fills={fills}
      className={`border-t border-line whitespace-nowrap text-text ${print.btc >= LARGE_BTC ? "font-bold" : ""} ${arrived}`}
      style={{ backgroundColor: rowBackground(print.side, print.btc, minBtc), height: ROW_PX }}
    >
      {lane && (
        <td
          className="text-center text-shadow"
          data-testid="tape-s"
          data-absorbed={absorbed || undefined}
          data-iceberg={iceberg || undefined}
        >
          {absorbed ? (
            <span role="img" aria-label="Absorbed (shadow)" title="Absorbed: the shadow saw this print absorbed">
              ▣
            </span>
          ) : (
            iceberg && (
              <span role="img" aria-label="Iceberg (shadow)" title="Iceberg?: this print hit a size that came back">
                ◇
              </span>
            )
          )}
        </td>
      )}
      <td className="pl-1" title={utcExact(print.time)}>{formatTime(print.time)}</td>
      <td className="text-right">{formatRange(print.first, print.last)}</td>
      <td className="text-right">{formatBtc(print.btc)}</td>
      <td className="text-right">{formatUsdK(print.usd)}</td>
      <td className="pl-2 font-semibold">
        {print.side === "buy" ? "▲ Buy" : "▼ Sell"}
        {fills > 1 && <span className="ml-1 font-normal" data-testid="fills">×{fills}</span>}
        {print.block && <span className="ml-1 font-normal">· block</span>}
      </td>
    </tr>
  );
});

/** One Times & Trades tape: the prints of `minBtc` or more, newest on top, buys tinted green and
 * sells red, stronger with size (#102), in a box `rows` tall whatever the number of prints
 * (#113: 15 for the big players, 30 for the other). */
export function TapeTable({
  store,
  minBtc,
  name,
  testId,
  rows,
  aggregate,
  onChange,
  grip,
  shadow = null,
  paused = false,
  notice,
  idle,
}: {
  store: FlowStore;
  minBtc: number;
  /** "Big players" or "Times & Trades": the title adds "≥ N BTC". */
  name: string;
  testId: string;
  rows: number;
  aggregate: boolean;
  onChange: (btc: number) => void;
  grip?: ReactNode;
  /** What the shadow saw on the tape (#182): null with the "Shadow" switch off (no S column). */
  shadow?: TapeShadow | null;
  /** The DOM's pause (#182): the tape stays as it was until Resume. */
  paused?: boolean;
  notice?: ReactNode;
  /** What an empty tape says instead of "Waiting for the flow stream…" (#330: the replay). */
  idle?: string;
}) {
  const revision = useRevision(store);
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  // Once per frame at most (the store's schedule), and only when something came.
  const live = useMemo(
    () => ({
      rows: tapeRows(store.prints, minBtc, aggregate, DRAWN_ROWS),
      summary: summarize(store.prints, minBtc, store.serverNow, aggregate),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `revision` is the store's change
    [store, revision, minBtc, aggregate],
  );
  // The pause keeps the rows as they were when it was pressed.
  const [frozen, setFrozen] = useState<typeof live | null>(null);
  const [wasPaused, setWasPaused] = useState(paused);
  if (paused !== wasPaused) {
    setWasPaused(paused);
    setFrozen(paused ? live : null);
  }
  const shown = paused && frozen ? frozen : live;
  // The shadow's marks freeze with the rows (#201: they come every second now).
  const [frozenShadow, setFrozenShadow] = useState<TapeShadow | null>(null);
  if (paused && frozenShadow === null && shadow) setFrozenShadow(shadow);
  if (!paused && frozenShadow !== null) setFrozenShadow(null);
  const marks = paused && frozenShadow && shadow ? frozenShadow : shadow;
  const items = useMemo(() => (marks ? withTurns(shown.rows, marks) : null), [shown, marks]);
  const title = `${name} ≥ ${formatThreshold(minBtc)} BTC`;
  return (
    <Card
      title={title}
      testId={testId}
      grip={grip}
      notice={notice}
      control={<ThresholdPicker name={name} value={minBtc} onChange={onChange} testId={testId} />}
    >
      <p className="mb-1 text-[12px] text-muted" data-testid={`${testId}-summary`}>
        {summaryLine(shown.summary, minBtc)}
      </p>
      <div
        className="overflow-y-auto"
        style={{ height: (rows + 1) * ROW_PX + 2 }}
        data-testid={`${testId}-box`}
        data-rows={rows}
      >
        <table className="w-full text-[12px]">
          <caption className="sr-only">{title}, newest first</caption>
          <thead className="sticky top-0 bg-surface text-muted">
            <tr style={{ height: ROW_PX }}>
              {shadow && (
                <th scope="col" className="w-6 text-center font-normal text-shadow" title="Shadow marks">
                  S
                </th>
              )}
              <th scope="col" className="text-left font-normal">Time BRT</th>
              <th scope="col" className="text-right font-normal">Price</th>
              <th scope="col" className="text-right font-normal">BTC</th>
              <th scope="col" className="text-right font-normal">USD</th>
              <th scope="col" className="pl-2 text-left font-normal">Side</th>
            </tr>
          </thead>
          <tbody>
            {items
              ? items.map((item) =>
                  item.kind === "turn" ? (
                    <tr key={item.id} className="border-t border-shadow/60" data-testid="tape-turn">
                      <td colSpan={6} className="truncate py-0.5 pl-1 text-shadow" title={item.text}>
                        {item.text}
                      </td>
                    </tr>
                  ) : (
                    <TapeRow
                      key={item.print.id}
                      print={item.print}
                      minBtc={minBtc}
                      flash={paused ? "" : flashClass(reduced, isFresh(item.print.at, store.serverNow))}
                      lane
                      absorbed={marks !== null && isAbsorbed(item.print, marks)}
                      iceberg={marks !== null && isIceberg(item.print, marks)}
                    />
                  ),
                )
              : shown.rows.map((p) => (
                  <TapeRow
                    key={p.id}
                    print={p}
                    minBtc={minBtc}
                    flash={paused ? "" : flashClass(reduced, isFresh(p.at, store.serverNow))}
                    lane={false}
                    absorbed={false}
                  />
                ))}
          </tbody>
        </table>
        {shown.rows.length === 0 && (
          <p className="py-2 text-muted">
            {store.connected
              ? `No prints of ${formatThreshold(minBtc)} BTC or more yet.`
              : (idle ?? "Waiting for the flow stream…")}
          </p>
        )}
      </div>
    </Card>
  );
}
