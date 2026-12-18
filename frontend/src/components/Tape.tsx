import { useId, useState, useSyncExternalStore, type ReactNode } from "react";
import type { FlowStore } from "../lib/flow";
import {
  filterTape,
  formatBtc,
  formatPrice,
  formatSigned,
  formatTime,
  formatUsdK,
  summarize,
  summaryLine,
} from "../lib/tape";
import {
  formatThreshold,
  MAX_BTC,
  MIN_BTC,
  parseThreshold,
  PRESETS,
  rowBackground,
} from "../lib/tapeFilters";

/** Rows drawn per tape: the newest; the summary line counts the whole 5 minutes. */
const ROWS = 60;
const CUSTOM = "custom";

function useRevision(store: FlowStore): number {
  return useSyncExternalStore(store.subscribe, () => store.revision);
}

function Card({
  title,
  children,
  testId,
  control,
}: {
  title: string;
  children: ReactNode;
  testId: string;
  control?: ReactNode;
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
        {control}
      </div>
      {children}
    </section>
  );
}

/** Aggression over the last 5 minutes, from the lower of the tapes' thresholds: buy against
 * sell, and the net (handoff). */
export function AggressionBar({ store, minBtc }: { store: FlowStore; minBtc: number }) {
  useRevision(store);
  const s = summarize(store.trades, minBtc, store.serverNow);
  const total = s.buy + s.sell;
  const buyPct = total > 0 ? (100 * s.buy) / total : 50;
  const label = `Aggression, last 5 min: buy ${formatBtc(s.buy)} BTC, sell ${formatBtc(s.sell)} BTC, net ${formatSigned(s.net)} BTC`;
  return (
    <Card title={`Aggression ≥ ${formatThreshold(minBtc)} BTC, last 5 min`} testId="aggression">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-line" role="img" aria-label={label}>
        {total > 0 && (
          <>
            <div className="bg-up" style={{ width: `${buyPct}%` }} />
            <div className="bg-down" style={{ width: `${100 - buyPct}%` }} />
          </>
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap justify-between gap-x-3 text-[12px]">
        <span className="text-up-text">▲ Buy {formatBtc(s.buy)} BTC</span>
        <span className="text-down-text">▼ Sell {formatBtc(s.sell)} BTC</span>
        <span className={s.net > 0 ? "text-up-text" : s.net < 0 ? "text-down-text" : "text-muted"}>
          Net {formatSigned(s.net)} BTC
        </span>
      </div>
      {!store.connected && <p className="mt-1 text-muted">Waiting for the flow stream…</p>}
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

/** One Times & Trades tape: the prints of `minBtc` or more, newest on top, buys tinted green and
 * sells red, stronger with size (handoff "TapeTable", #102). */
export function TapeTable({
  store,
  minBtc,
  name,
  testId,
  onChange,
}: {
  store: FlowStore;
  minBtc: number;
  /** "Big players" or "Times & Trades": the title adds "≥ N BTC". */
  name: string;
  testId: string;
  onChange: (btc: number) => void;
}) {
  useRevision(store);
  const rows = filterTape(store.trades, minBtc);
  const summary = summarize(store.trades, minBtc, store.serverNow);
  const title = `${name} ≥ ${formatThreshold(minBtc)} BTC`;
  return (
    <Card
      title={title}
      testId={testId}
      control={<ThresholdPicker name={name} value={minBtc} onChange={onChange} testId={testId} />}
    >
      <p className="mb-1 text-[12px] text-muted" data-testid={`${testId}-summary`}>
        {summaryLine(summary, minBtc)}
      </p>
      <div className="max-h-[320px] overflow-y-auto">
        <table className="w-full text-[12px]">
          <caption className="sr-only">{title}, newest first</caption>
          <thead className="sticky top-0 bg-surface text-muted">
            <tr>
              <th scope="col" className="py-0.5 text-left font-normal">Time UTC</th>
              <th scope="col" className="text-right font-normal">Price</th>
              <th scope="col" className="text-right font-normal">BTC</th>
              <th scope="col" className="text-right font-normal">USD</th>
              <th scope="col" className="pl-2 text-left font-normal">Side</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, ROWS).map((t) => (
              // On the tint every cell is in `text`, >= 4.5:1 up to the 40 % tint; the side
              // keeps its ▲ Buy / ▼ Sell, so colour is never the only signal.
              <tr
                key={t.id}
                data-side={t.side}
                className={`border-t border-line text-text ${t.large ? "font-bold" : ""}`}
                style={{ backgroundColor: rowBackground(t.side, t.amount_btc, minBtc) }}
              >
                <td className="py-0.5 pl-1">{formatTime(t.time)}</td>
                <td className="text-right">{formatPrice(t.price, 1)}</td>
                <td className="text-right">{formatBtc(t.amount_btc)}</td>
                <td className="text-right">{formatUsdK(t.amount)}</td>
                <td className="pl-2 font-semibold">
                  {t.side === "buy" ? "▲ Buy" : "▼ Sell"}
                  {t.block && <span className="ml-1 font-normal">· block</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && (
          <p className="py-2 text-muted">
            {store.connected
              ? `No prints of ${formatThreshold(minBtc)} BTC or more yet.`
              : "Waiting for the flow stream…"}
          </p>
        )}
      </div>
    </Card>
  );
}
