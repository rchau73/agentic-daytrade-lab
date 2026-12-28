import { memo, useId, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { HALF_LIVES, meter, type HalfLife } from "../lib/aggression";
import {
  bandLabel,
  bandWords,
  BIG_CHOICES,
  FLOW_MAX_CHOICES,
  FLOW_MIN_CHOICES,
  flowRows,
  loadFlowBand,
  pulse,
  pulseColor,
  pulseLabel,
  pulseLevel,
  rowLabel,
  shortTime,
  SIZE_TIERS,
  sizeTier,
  TAPE_BG,
  TAPE_TEXT,
  saveFlowBand,
  withBound,
  type FlowBand,
  type Pulse,
} from "../lib/cockpitTape";
import type { FlowStore } from "../lib/flow";
import { useMediaQuery } from "../lib/hooks";
import type { Print } from "../lib/prints";
import {
  DRAWN_ROWS,
  flashClass,
  formatBtc,
  formatPrice,
  formatSigned,
  isFresh,
  summarize,
  summaryLine,
  tapeRows,
} from "../lib/tape";
import { clock, sinceLabel, utcExact, ZONE_LABEL } from "../lib/time";
import { isAbsorbed, isIceberg, withTurns, type TapeShadow } from "../lib/shadowMarks";
import { formatThreshold } from "../lib/tapeFilters";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";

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
  help,
}: {
  title: string;
  children: ReactNode;
  testId: string;
  control?: ReactNode;
  /** The panel's move handle on the Overview's grid (#156). */
  grip?: ReactNode;
  /** #330: what time the panel shows while a trade is reviewed (live, or the replay's state). */
  notice?: ReactNode;
  /** #372: the "?" beside the title. */
  help?: ReactNode;
}) {
  return (
    <section
      className="flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-3"
      data-testid={testId}
      aria-label={title}
    >
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-1">
          <h2 className="text-[13px] font-semibold" data-testid={`${testId}-title`}>
            {title}
          </h2>
          {help}
        </span>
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

/** The big players' size select (#349; owner 2026-12-28): 1, 2, 5, 10 or 20 BTC. */
function BigPicker({ value, onChange, testId }: { value: number; onChange: (btc: number) => void; testId: string }) {
  const id = useId();
  return (
    <div className="flex items-center gap-1.5 text-[12px]">
      <label htmlFor={id} className="text-muted">
        Min
      </label>
      <select
        id={id}
        aria-label="Big players minimum size, BTC"
        data-testid={`${testId}-filter`}
        className="rounded-md border border-line bg-bg px-1.5 py-0.5 text-text focus-visible:outline-2 focus-visible:outline-info"
        value={String(value)}
        onChange={(e) => onChange(Number(e.target.value))}
      >
        {BIG_CHOICES.map((p) => (
          <option key={p} value={String(p)}>
            {formatThreshold(p)} BTC
          </option>
        ))}
      </select>
    </div>
  );
}

/** One row: memoised on its print, so a frame redraws only the rows that are new or grew. The
 * strong background is the side (#349); ▲ ▼ and the row's accessible name say it too, so colour
 * is never the only signal. On the big players' tape the size is coloured by its tier. */
const TapeRow = memo(function TapeRow({
  print,
  flash,
  lane,
  absorbed,
  iceberg = false,
  tiers,
}: {
  print: Print;
  /** The flash class when the row is new (#113), "" otherwise or under reduced motion. */
  flash: string;
  /** The S column (#182: the "Shadow" switch on). */
  lane: boolean;
  /** ▣: the print is part of an absorption the shadow saw (at a defended level, or live: #201). */
  absorbed: boolean;
  /** ◇: the print hit an iceberg the shadow saw (#201). */
  iceberg?: boolean;
  /** The size's colour by the owner's tiers (the big players). */
  tiers: boolean;
}) {
  // Kept from the row's first render: a row flashes once, when it arrives.
  const [arrived] = useState(flash);
  const tier = tiers ? sizeTier(print.btc) : null;
  const label = rowLabel(print);
  return (
    <tr
      data-side={print.side}
      data-fills={print.fills.length}
      data-tier={tier?.min}
      aria-label={label}
      title={`${label} (${utcExact(print.time)})`}
      className={`border-t border-black/20 whitespace-nowrap ${arrived}`}
      style={{ backgroundColor: TAPE_BG[print.side], color: TAPE_TEXT, height: ROW_PX }}
    >
      {lane && (
        <td
          className="text-center"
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
      <td className="pl-1 text-center" aria-hidden data-testid="tape-arrow">
        {print.side === "buy" ? "▲" : "▼"}
      </td>
      <td className="pl-1" data-testid="tape-time">{shortTime(print.time)}</td>
      <td className="text-right" data-testid="tape-price">{formatPrice(print.last, 1)}</td>
      <td
        className={`pr-1 text-right ${tier ? "font-bold" : ""}`}
        data-testid="tape-btc"
        style={tier ? { color: tier.color } : undefined}
      >
        {formatBtc(print.btc)}
      </td>
    </tr>
  );
});

/** The rows' table: the shared header, the rows (with the shadow's marks when on). */
function TapeBody({
  rows,
  title,
  marks,
  paused,
  reduced,
  now,
  tiers,
}: {
  rows: Print[];
  title: string;
  marks: TapeShadow | null;
  paused: boolean;
  reduced: boolean;
  now: number;
  tiers: boolean;
}) {
  const items = useMemo(() => (marks ? withTurns(rows, marks) : null), [rows, marks]);
  const flash = (p: Print) => (paused ? "" : flashClass(reduced, isFresh(p.at, now)));
  return (
    <table className="w-full text-[12px]">
      <caption className="sr-only">{title}, newest first: green ▲ buyers, red ▼ sellers</caption>
      <thead className="sticky top-0 bg-surface text-muted">
        <tr style={{ height: ROW_PX }}>
          {marks && (
            <th scope="col" className="w-5 text-center font-normal text-shadow" title="Shadow marks">
              S
            </th>
          )}
          <th scope="col" className="w-4 font-normal">
            <span className="sr-only">Side</span>
          </th>
          <th scope="col" className="pl-1 text-left font-normal" title="Minutes and seconds, BRT">
            mm:ss
          </th>
          <th scope="col" className="text-right font-normal">Price</th>
          <th scope="col" className="pr-1 text-right font-normal">BTC</th>
        </tr>
      </thead>
      <tbody>
        {items
          ? items.map((item) =>
              item.kind === "turn" ? (
                <tr key={item.id} className="border-t border-shadow/60" data-testid="tape-turn">
                  <td colSpan={5} className="truncate py-0.5 pl-1 text-shadow" title={item.text}>
                    {item.text}
                  </td>
                </tr>
              ) : (
                <TapeRow
                  key={item.print.id}
                  print={item.print}
                  flash={flash(item.print)}
                  lane
                  absorbed={marks !== null && isAbsorbed(item.print, marks)}
                  iceberg={marks !== null && isIceberg(item.print, marks)}
                  tiers={tiers}
                />
              ),
            )
          : rows.map((p) => <TapeRow key={p.id} print={p} flash={flash(p)} lane={false} absorbed={false} tiers={tiers} />)}
      </tbody>
    </table>
  );
}

/** The pause (#182) for a view: what was shown when it was pressed, until Resume. */
function usePaused<T>(live: T, paused: boolean): T {
  const [frozen, setFrozen] = useState<T | null>(null);
  const [wasPaused, setWasPaused] = useState(paused);
  if (paused !== wasPaused) {
    setWasPaused(paused);
    setFrozen(paused ? live : null);
  }
  return paused && frozen !== null ? frozen : live;
}

/** The shadow's marks freeze with the rows (#201: they come every second now). */
function usePausedShadow(shadow: TapeShadow | null, paused: boolean): TapeShadow | null {
  const [frozen, setFrozen] = useState<TapeShadow | null>(null);
  if (paused && frozen === null && shadow) setFrozen(shadow);
  if (!paused && frozen !== null) setFrozen(null);
  return paused && frozen && shadow ? frozen : shadow;
}

/** The big players' size legend (#349): the owner's tiers in their colours, bold. */
function TierLegend() {
  return (
    <p className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px] text-muted" data-testid="tape-big-legend">
      <span className="rounded px-1" style={{ backgroundColor: TAPE_BG.buy, color: TAPE_TEXT }}>
        ▲ buy
      </span>
      <span className="rounded px-1" style={{ backgroundColor: TAPE_BG.sell, color: TAPE_TEXT }}>
        ▼ sell
      </span>
      {[...SIZE_TIERS].reverse().map((t) => (
        <span key={t.min} className="rounded px-1 font-bold" style={{ backgroundColor: TAPE_BG.sell, color: t.color }}>
          ≥{t.min}
        </span>
      ))}
      <span>BTC</span>
    </p>
  );
}

/** "T&T · big players" (#349): the aggressive orders of 1, 5 or 10 BTC or more, newest on top, on
 * the strong green and red, the size coloured by the owner's tiers, in a box `rows` tall
 * whatever the number of prints (#113). */
export function TapeTable({
  store,
  minBtc,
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
  /** 1, 5 or 10 BTC (`bigChoice`). */
  minBtc: number;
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
  const shown = usePaused(live, paused);
  const marks = usePausedShadow(shadow, paused);
  const title = `T&T · big players ≥ ${formatThreshold(minBtc)} BTC`;
  return (
    <Card
      title={title}
      testId={testId}
      grip={grip}
      notice={notice}
      control={<BigPicker value={minBtc} onChange={onChange} testId={testId} />}
      help={<HelpLink to={helpLink("reading-flow#big-players")} name="T&T · big players" />}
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
        <TapeBody
          rows={shown.rows}
          title={title}
          marks={marks}
          paused={paused}
          reduced={reduced}
          now={store.serverNow}
          tiers
        />
        {shown.rows.length === 0 && (
          <p className="py-2 text-muted">
            {store.connected
              ? `No prints of ${formatThreshold(minBtc)} BTC or more yet.`
              : (idle ?? "Waiting for the flow stream…")}
          </p>
        )}
      </div>
      <TierLegend />
    </Card>
  );
}

/** The flow's pulse (#349): 60 cells, one a second, the newest on the right, green or red by the
 * second's net aggression and more opaque for a stronger one; "net 60 s" under it. */
function PulseStrip({ value, band, testId }: { value: Pulse; band: FlowBand; testId: string }) {
  const tone = value.net > 0 ? "text-up-text" : value.net < 0 ? "text-down-text" : "text-muted";
  return (
    <div className="mt-1.5">
      <div
        className="flex h-3 gap-px overflow-hidden rounded-sm bg-bg"
        role="img"
        aria-label={pulseLabel(value, band)}
        data-testid={`${testId}-pulse`}
      >
        {value.cells.map((c) => {
          const color = pulseColor(c.net);
          return (
            <div
              key={c.at}
              className="flex-1"
              data-testid="pulse-cell"
              data-side={c.net > 1e-9 ? "buy" : c.net < -1e-9 ? "sell" : "none"}
              data-level={pulseLevel(c.net)}
              title={`${clock(c.at)} ${ZONE_LABEL}: net ${formatSigned(c.net)} BTC`}
              style={{ backgroundColor: color ?? "var(--color-line)" }}
            />
          );
        })}
      </div>
      <p className="mt-0.5 text-[12px]" data-testid={`${testId}-net`}>
        <span className="text-muted" title={`The pulse counts only the ${bandWords(band)}`}>
          net 60 s, {bandLabel(band)}{" "}
        </span>
        <span className={tone}>
          {value.net > 0 ? "▲ " : value.net < 0 ? "▼ " : ""}
          {formatSigned(value.net)} BTC
        </span>
      </p>
    </div>
  );
}

/** The flow band's two selects (owner, 2026-12-28): a bound that would not keep the lower under
 * the upper is disabled. */
function BandPicker({ band, onChange, testId }: { band: FlowBand; onChange: (b: FlowBand) => void; testId: string }) {
  const id = useId();
  const select =
    "rounded-md border border-line bg-bg px-1.5 py-0.5 text-text focus-visible:outline-2 focus-visible:outline-info";
  const pick = (bound: keyof FlowBand, value: string) => {
    const next = withBound(band, bound, Number(value));
    if (next !== null) onChange(next);
  };
  return (
    <div className="flex items-center gap-1.5 text-[12px]" role="group" aria-label="Flow T&T size band">
      <label htmlFor={`${id}-min`} className="text-muted">
        From
      </label>
      <select
        id={`${id}-min`}
        aria-label="Flow T&T lower bound, BTC (orders of this size or more)"
        data-testid={`${testId}-min`}
        className={select}
        value={String(band.min)}
        onChange={(e) => pick("min", e.target.value)}
      >
        {FLOW_MIN_CHOICES.map((b) => (
          <option key={b} value={String(b)} disabled={b >= band.max}>
            {formatThreshold(b)}
          </option>
        ))}
      </select>
      <label htmlFor={`${id}-max`} className="text-muted">
        to under
      </label>
      <select
        id={`${id}-max`}
        aria-label="Flow T&T upper bound, BTC (orders under this size)"
        data-testid={`${testId}-max`}
        className={select}
        value={String(band.max)}
        onChange={(e) => pick("max", e.target.value)}
      >
        {FLOW_MAX_CHOICES.map((b) => (
          <option key={b} value={String(b)} disabled={b <= band.min}>
            {formatThreshold(b)} BTC
          </option>
        ))}
      </select>
    </div>
  );
}

/** "T&T · flow" (#349): the noise out. Whole aggressive orders in the owner's band (default 0.1
 * to under 1 BTC, chosen in the header and remembered on this device; the fills of one
 * millisecond and side are one row, always), on the strong green and red, newest on top, in a box
 * `rows` tall; under it the 60-second pulse of the band's orders. */
export function FlowTape({
  store,
  testId,
  rows,
  grip,
  shadow = null,
  paused = false,
  notice,
  idle,
  band: givenBand,
  onBand: givenOnBand,
}: {
  store: FlowStore;
  testId: string;
  rows: number;
  grip?: ReactNode;
  shadow?: TapeShadow | null;
  paused?: boolean;
  notice?: ReactNode;
  idle?: string;
  /** The band, when the page holds it (#347: the phone's tab names it); else the tape's own. */
  band?: FlowBand;
  onBand?: (band: FlowBand) => void;
}) {
  const revision = useRevision(store);
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  const [ownBand, setBand] = useState(() => loadFlowBand(window.localStorage));
  const band = givenBand ?? ownBand;
  const onBand = (next: FlowBand) => {
    if (givenOnBand) return givenOnBand(next);
    setBand(next);
    saveFlowBand(window.localStorage, next);
  };
  const live = useMemo(
    () => ({ rows: flowRows(store.prints, DRAWN_ROWS, band), pulse: pulse(store.prints, store.serverNow, band) }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `revision` is the store's change
    [store, revision, band],
  );
  const shown = usePaused(live, paused);
  const marks = usePausedShadow(shadow, paused);
  const title = `T&T · flow ${bandLabel(band)}`;
  return (
    <Card
      title={title}
      testId={testId}
      grip={grip}
      notice={notice}
      control={<BandPicker band={band} onChange={onBand} testId={testId} />}
      help={<HelpLink to={helpLink("reading-flow#flow-tape")} name="T&T · flow" />}
    >
      <p className="mb-1 text-[12px] text-muted" data-testid={`${testId}-summary`}>
        Under {formatThreshold(band.min)} BTC dropped; one order, one row
      </p>
      <div
        className="overflow-y-auto"
        style={{ height: (rows + 1) * ROW_PX + 2 }}
        data-testid={`${testId}-box`}
        data-rows={rows}
      >
        <TapeBody
          rows={shown.rows}
          title={title}
          marks={marks}
          paused={paused}
          reduced={reduced}
          now={store.serverNow}
          tiers={false}
        />
        {shown.rows.length === 0 && (
          <p className="py-2 text-muted">
            {store.connected ? `No orders of ${bandLabel(band)} yet.` : (idle ?? "Waiting for the flow stream…")}
          </p>
        )}
      </div>
      <PulseStrip value={shown.pulse} band={band} testId={testId} />
    </Card>
  );
}
