import { memo, useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import { belowTick, bucketOf, DEFAULT_GROUP, GROUPS, priceDecimals, type BookSide, type Group } from "../lib/book";
import type { FlagKind, FlowStore } from "../lib/flow";
import { formatBtc, formatPrice } from "../lib/tape";

/** Levels of this size or more are bold (handoff). */
const BOLD_BTC = 25;
/** A ladder row's height (px). */
const ROW_PX = 18;

interface LadderRowData {
  price: number;
  bid: number;
  ask: number;
  /** BTC sold at the bid and bought at the ask here since the last recenter. */
  sold: number;
  bought: number;
  flag: FlagKind | null;
  last: boolean;
}

/** One side's resting BTC by ladder row (only the rows shown). */
function bySide(store: FlowStore, side: BookSide, group: number, rows: Set<number>): Map<number, number> {
  const out = new Map<number, number>();
  for (const [price, btc] of store.levels(side)) {
    const row = bucketOf(price, group, side, store.tickSize);
    if (rows.has(row)) out.set(row, (out.get(row) ?? 0) + btc);
  }
  return out;
}

const blank = (btc: number) => (btc > 0 ? formatBtc(btc) : "");

/** One price row: memoised on its numbers, so a frame redraws only the rows that changed. */
const LadderRow = memo(function LadderRow({
  scale,
  decimals,
  ...row
}: LadderRowData & {
  scale: number;
  decimals: number;
}) {
  const bar = (btc: number) => (scale > 0 ? Math.min(100, (100 * btc) / scale) : 0);
  const bold = (btc: number) => (btc >= BOLD_BTC ? "font-bold" : "");
  return (
    <tr
      className={`border-t border-line whitespace-nowrap ${row.last ? "bg-info/20 outline outline-1 -outline-offset-1 outline-info" : ""}`}
      style={{ height: ROW_PX }}
      data-testid="ladder-row"
      data-price={row.price}
      data-last={row.last || undefined}
    >
      <td className="text-right text-down-text" data-testid="ladder-sold">{blank(row.sold)}</td>
      <td className={`relative text-right ${bold(row.bid)}`} data-testid="ladder-bid">
        <span aria-hidden className="absolute inset-y-px right-0 bg-up/25" style={{ width: `${bar(row.bid)}%` }} />
        <span className="relative">{blank(row.bid)}</span>
      </td>
      <td className="px-1.5 text-center">
        {row.last && <span aria-label="last price">◀ </span>}
        {formatPrice(row.price, decimals)}
        {row.flag && (
          <span className="ml-1 text-[11px] font-normal text-[#F2C94C]" data-testid="book-flag">
            ⚑ {row.flag}
          </span>
        )}
      </td>
      <td className={`relative text-left ${bold(row.ask)}`} data-testid="ladder-ask">
        <span aria-hidden className="absolute inset-y-px left-0 bg-down/25" style={{ width: `${bar(row.ask)}%` }} />
        <span className="relative">{blank(row.ask)}</span>
      </td>
      <td className="text-left text-up-text" data-testid="ladder-bought">{blank(row.bought)}</td>
    </tr>
  );
});

/** The DOM as a price ladder (handoff "BookColumn", #113): fixed price rows of the grouping's
 * step, bids on the left and asks on the right, the last price's row marked as it moves. The
 * ladder recenters when the price comes within 20 % of its height from an edge (unless the
 * owner turns auto-center off), on ⟳ Center, and on a new grouping. `depth`: rows above and
 * below the centre (20, 14 on a phone). */
export function BookColumn({
  store,
  depth,
  autoCenter,
  onAutoCenter,
  className = "",
  grip,
}: {
  store: FlowStore;
  depth: number;
  autoCenter: boolean;
  onAutoCenter: (on: boolean) => void;
  className?: string;
  /** The panel's move handle on the Overview's grid (#156). */
  grip?: ReactNode;
}) {
  useSyncExternalStore(store.subscribe, () => store.revision);
  const [group, setGroup] = useState<Group>(DEFAULT_GROUP);
  const rows = depth * 2;
  useEffect(() => {
    store.setLadder(rows, group, autoCenter);
  }, [store, rows, group, autoCenter]);
  const ladder = store.ladder;
  const tick = store.tickSize;
  const prices = ladder.rows === rows ? ladder.prices() : [];
  const shown = new Set(prices);
  const bids = bySide(store, "bid", group, shown);
  const asks = bySide(store, "ask", group, shown);
  const flags = new Map<string, FlagKind>();
  for (const f of store.activeFlags()) flags.set(`${f.side}${bucketOf(f.price, group, f.side, tick)}`, f.kind);
  const last = ladder.last;
  const lastRow = last === null ? null : ladder.rowOf(last.price, last.side === "buy" ? "ask" : "bid");
  const data: LadderRowData[] = prices.map((price) => ({
    price,
    bid: bids.get(price) ?? 0,
    ask: asks.get(price) ?? 0,
    sold: ladder.traded.get(price)?.sell ?? 0,
    bought: ladder.traded.get(price)?.buy ?? 0,
    flag: flags.get(`bid${price}`) ?? flags.get(`ask${price}`) ?? null,
    last: price === lastRow,
  }));
  const scale = Math.max(0, ...data.map((r) => Math.max(r.bid, r.ask)));
  const decimals = priceDecimals(group, tick);
  const bid = store.bestBid();
  const ask = store.bestAsk();
  return (
    <section
      className={`flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-3 ${className}`}
      aria-label="DOM"
      data-testid="dom"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[13px] font-semibold">DOM</h2>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => store.centerLadder()}
            className="rounded-full border border-line px-2 py-0.5 text-[12px] text-text"
            data-testid="ladder-center"
          >
            ⟳ Center
          </button>
          <button
            type="button"
            aria-pressed={autoCenter}
            onClick={() => onAutoCenter(!autoCenter)}
            className={`rounded-full border px-2 py-0.5 text-[12px] ${
              autoCenter ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
            }`}
            data-testid="ladder-auto"
          >
            Auto-center
          </button>
          {grip}
        </div>
      </div>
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
      <p className="mt-1 text-[12px] text-muted" data-testid="book-mid">
        {last !== null ? `Last ${formatPrice(last.price, 1)}` : "No trade yet"}
        {bid !== null && ask !== null && ` · spread ${formatPrice(ask - bid, 1)}`}
      </p>
      {!store.hasBook || prices.length === 0 ? (
        <p className="mt-2 text-muted">{store.connected ? "Waiting for the book…" : "Waiting for the flow stream…"}</p>
      ) : (
        <table className="mt-1 w-full table-fixed text-[12px]" data-testid="ladder" data-rows={rows}>
          <caption className="sr-only">
            Price ladder grouped by {group} USD: bids and the BTC sold on the left, asks and the BTC bought on the
            right, since the last recenter
          </caption>
          <thead className="text-muted">
            <tr style={{ height: ROW_PX }}>
              <th scope="col" className="text-right font-normal">Sold</th>
              <th scope="col" className="text-right font-normal">Bid</th>
              <th scope="col" className="w-[34%] text-center font-normal">Price</th>
              <th scope="col" className="text-left font-normal">Ask</th>
              <th scope="col" className="text-left font-normal">Bought</th>
            </tr>
          </thead>
          <tbody>
            {data.map((r) => (
              <LadderRow key={r.price} {...r} scale={scale} decimals={decimals} />
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
