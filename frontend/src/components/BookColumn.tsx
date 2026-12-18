import { useState, useSyncExternalStore } from "react";
import {
  belowTick,
  bucketOf,
  DEFAULT_GROUP,
  GROUPS,
  groupBook,
  priceDecimals,
  type BookSide,
  type Group,
  type Row,
} from "../lib/book";
import type { FlagKind, FlowStore } from "../lib/flow";
import { formatBtc, formatPrice, formatUsdK } from "../lib/tape";

/** Levels of this size or more are bold (handoff). */
const BOLD_BTC = 25;

interface ShownRow extends Row {
  flag: FlagKind | null;
}

/** One side, grouped, the `depth` best buckets, with the flags still showing. A pulled level
 * that left the book keeps its row (0 BTC) while its flag shows, so the flash is visible. */
function sideRows(store: FlowStore, side: BookSide, group: number, depth: number): ShownRow[] {
  const flags = store.activeFlags().filter((f) => f.side === side);
  const levels = store.levels(side);
  for (const f of flags) if (f.kind === "pulled") levels.push([f.price, 0]);
  const rows = groupBook(levels, group, side, store.tickSize).slice(0, depth);
  const flagOf = new Map<number, FlagKind>();
  for (const f of flags) flagOf.set(bucketOf(f.price, group, side, store.tickSize), f.kind);
  return rows.map((r) => ({ ...r, flag: flagOf.get(r.price) ?? null }));
}

function BookRow({
  row,
  side,
  scale,
  decimals,
}: {
  row: ShownRow;
  side: BookSide;
  scale: number;
  decimals: number;
}) {
  const width = scale > 0 ? Math.min(100, (100 * row.btc) / scale) : 0;
  return (
    <tr
      className={`border-t border-line ${row.btc >= BOLD_BTC ? "font-bold" : ""}`}
      data-testid={`book-${side}-row`}
      data-price={row.price}
    >
      <td className={`py-px ${side === "bid" ? "text-up-text" : "text-down-text"}`}>
        {formatPrice(row.price, decimals)}
        {row.flag && (
          <span className="ml-1 text-[11px] font-normal text-[#F2C94C]" data-testid="book-flag">
            ⚑ {row.flag}
          </span>
        )}
      </td>
      <td className="relative text-right">
        <span
          aria-hidden
          className={`absolute inset-y-px right-0 ${side === "bid" ? "bg-up/25" : "bg-down/25"}`}
          style={{ width: `${width}%` }}
        />
        <span className="relative">{formatBtc(row.btc)}</span>
      </td>
      <td className="text-right text-muted">{formatUsdK(row.btc * row.price)}</td>
    </tr>
  );
}

/** The DOM (handoff "BookColumn"): asks above the mid, bids below, grouped by 0.01 to 1000 USD,
 * one bar scale for both sides. `depth`: levels a side (20, 14 on a phone). */
export function BookColumn({
  store,
  depth,
  className = "",
}: {
  store: FlowStore;
  depth: number;
  className?: string;
}) {
  useSyncExternalStore(store.subscribe, () => store.revision);
  const [group, setGroup] = useState<Group>(DEFAULT_GROUP);
  const tick = store.tickSize;
  const asks = sideRows(store, "ask", group, depth);
  const bids = sideRows(store, "bid", group, depth);
  const scale = Math.max(0, ...asks.map((r) => r.btc), ...bids.map((r) => r.btc));
  const decimals = priceDecimals(group, tick);
  const bid = store.bestBid();
  const ask = store.bestAsk();
  return (
    <section
      className={`flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-3 ${className}`}
      aria-label="DOM"
      data-testid="dom"
    >
      <h2 className="text-[13px] font-semibold">DOM</h2>
      <div className="mt-1.5 flex flex-wrap items-center gap-1" role="group" aria-label="Group by (USD)">
        <span className="mr-1 text-[12px] text-muted">Group</span>
        {GROUPS.map((g) => (
          <button
            key={g}
            type="button"
            aria-pressed={group === g}
            onClick={() => setGroup(g)}
            className={`rounded-full border px-2 py-0.5 text-[12px] ${
              group === g ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
            }`}
          >
            {g}
          </button>
        ))}
      </div>
      {belowTick(group, tick) && (
        <p className="mt-1 text-[12px] text-muted" data-testid="below-tick">
          Below the tick size ({tick}): each tick shows as it is.
        </p>
      )}
      {!store.hasBook ? (
        <p className="mt-2 text-muted">{store.connected ? "Waiting for the book…" : "Waiting for the flow stream…"}</p>
      ) : (
        <table className="mt-1.5 w-full text-[12px]">
          <caption className="sr-only">Order book, asks above the mid and bids below, grouped by {group} USD</caption>
          <thead className="text-muted">
            <tr>
              <th scope="col" className="text-left font-normal">Price</th>
              <th scope="col" className="text-right font-normal">BTC</th>
              <th scope="col" className="text-right font-normal">USD</th>
            </tr>
          </thead>
          <tbody>
            {[...asks].reverse().map((r) => (
              <BookRow key={`a${r.price}`} row={r} side="ask" scale={scale} decimals={decimals} />
            ))}
            <tr className="border-y border-line bg-bg/60" data-testid="book-mid">
              <td colSpan={3} className="py-1 text-center text-muted">
                {bid !== null && ask !== null
                  ? `Mid ${formatPrice((bid + ask) / 2, 2)} · spread ${formatPrice(ask - bid, 1)}`
                  : "No mid"}
              </td>
            </tr>
            {bids.map((r) => (
              <BookRow key={`b${r.price}`} row={r} side="bid" scale={scale} decimals={decimals} />
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
