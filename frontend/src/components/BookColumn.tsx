import { memo, useCallback, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { helpLink } from "../lib/guide";
import { HelpLink } from "./HelpLink";
import { averageLabel, latestAverages, pinnedLabel, placeAverages } from "../lib/averages";
import { belowTick, bucketOf, DEFAULT_GROUP, GROUPS, priceDecimals, type BookSide, type Group } from "../lib/book";
import { detailLine, glyphOf, KIND_STYLE, KINDS, markLabel, memoryRows, whenText } from "../lib/levelMemory";
import type { MarketStore } from "../lib/market";
import { useLevelMemory } from "../lib/useLevelMemory";
import { FLAG_KEEP_MS, type FlagKind, type FlowStore } from "../lib/flow";
import { useMediaQuery, useNow } from "../lib/hooks";
import { heartbeat, liveLaneMarks, type LiveState } from "../lib/shadowLive";
import { levelPrice } from "../lib/shadow";
import { laneMarks, offLadder, placeLane, type LaneCell, type Seen, type StripEntry } from "../lib/shadowMarks";
import type { ShadowDay } from "../schema";
import { formatPrice } from "../lib/tape";
import { tokens } from "../lib/tokens";

/** Levels of this size or more are bold (handoff). */
const BOLD_BTC = 25;
/** A ladder row's height (px). */
const ROW_PX = 18;
/** The lane redraws a fading mark in steps of this much opacity, so a frame redraws only the
 * rows whose mark changed (#113). */
const OPACITY_STEP = 0.05;

/** What the Shadow lane needs (#182): the day the detector journaled and when the page saw each
 * detection. Null: the "Shadow" switch is off, and the DOM is as before #182. */
export interface LaneInput {
  day: ShadowDay | null;
  seen: Seen;
}

interface LadderRowData {
  price: number;
  bid: number;
  ask: number;
  /** The pulled/added flag in the price cell (the Shadow switch off). */
  flag: FlagKind | null;
  last: boolean;
  /** #348: the 5-minute averages on this row, "EMA 9 48,687.5 (5 min)", "" when none. */
  average: string;
  /** The first one's colour (EMA 9, SMA 20, VWAP), null when none. */
  averageColor: string | null;
  /** #348: the row's newest level-memory event: its glyph, colour and name; "" when none. */
  markGlyph: string;
  markColor: string;
  markLabel: string;
}

/** One Shadow lane cell, flattened so the row's memo compares numbers and strings. */
interface LaneProps {
  laneId: string | null;
  glyph: string;
  text: string;
  label: string;
  opacity: number;
  extra: number;
  book: boolean;
  level: boolean;
  /** The opacity of a level's ┃ tolerance bracket on this row, 0 when none. */
  zone: number;
  /** The opacity of a breakout area's ┊ on this row (#201), 0 when none. */
  area: number;
}

const NO_LANE: LaneProps = { laneId: null, glyph: "", text: "", label: "", opacity: 0, extra: 0, book: false, level: false, zone: 0, area: 0 };

function laneProps(cell: LaneCell | undefined, zone: number | undefined, area: number | undefined): LaneProps {
  const step = (v: number) => Math.round(v / OPACITY_STEP) * OPACITY_STEP;
  const z = zone === undefined ? 0 : step(zone);
  const a = area === undefined ? 0 : step(area);
  if (!cell) return { ...NO_LANE, zone: z, area: a };
  const m = cell.mark;
  return {
    laneId: m.id,
    glyph: m.glyph,
    text: m.text,
    label: m.label,
    opacity: step(m.opacity),
    extra: cell.extra,
    book: m.kind === "book",
    level: m.kind === "level",
    zone: z,
    area: a,
  };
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

const btc1 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
/** #348: sizes in BTC with one decimal; an empty level is blank. */
const blank = (btc: number) => (btc > 0 ? btc1.format(btc) : "");

/** The Shadow lane's cell: a glyph and a few words (glyph only on a phone), the level's ┃
 * bracket and tint over its tolerance, a breakout area's ┊ (#201), "+N" when more marks wanted
 * this row. */
function LaneCellView({ lane, compact }: { lane: LaneProps; compact: boolean }) {
  const tint = lane.zone > 0 ? { backgroundColor: `rgb(244 114 182 / ${0.12 * lane.zone})` } : undefined;
  const glyph = lane.level ? (compact ? `┃${lane.text.slice(0, 1)}` : "") : lane.glyph;
  return (
    <td
      className="truncate pl-1 text-left"
      style={tint}
      data-testid="lane"
      data-mark={lane.laneId ?? undefined}
      data-zone={lane.zone > 0 || undefined}
      data-area={lane.area > 0 || undefined}
      aria-label={lane.laneId ? lane.label : undefined}
      title={lane.laneId ? lane.label : undefined}
    >
      {lane.zone > 0 && !lane.level && (
        <span aria-hidden className="text-shadow" style={{ opacity: lane.zone }}>
          ┃
        </span>
      )}
      {lane.area > 0 && lane.zone === 0 && (
        <span aria-hidden className="text-shadow" style={{ opacity: lane.area }} data-testid="lane-area">
          ┊
        </span>
      )}
      {lane.laneId && (
        <span
          aria-hidden
          className={lane.book ? "text-wall" : "text-shadow"}
          style={{ opacity: lane.opacity }}
          data-testid={lane.book ? "book-flag" : "lane-mark"}
          data-opacity={lane.opacity}
        >
          {lane.level ? (compact ? glyph : `┃ ${lane.text}`) : compact ? glyph : `${glyph} ${lane.text}`}
          {lane.extra > 0 && <span className="ml-1 text-muted">+{lane.extra}</span>}
        </span>
      )}
    </td>
  );
}

/** The Shadow lane's header with the detector's heartbeat (#201): "Shadow · quiet · last checked
 * 1 s ago", amber when stale (no check for 5 s, or an old flow read), "detector off" when the
 * detector or its per-second marks are off. It keeps ticking while the DOM is paused, and when no
 * message comes at all. On a phone "S" and the words in its label. */
function LaneHead({ live, compact }: { live: LiveState; compact: boolean }) {
  const beat = heartbeat(live, useNow(1000));
  const tone = beat.state === "stale" ? "text-warn" : beat.state === "off" ? "text-muted" : "text-shadow";
  return (
    <th
      scope="col"
      className={`truncate pl-1 text-left font-normal ${tone}`}
      data-testid="lane-head"
      data-state={beat.state}
      title={`Shadow: ${beat.text}`}
      aria-label={`Shadow: ${beat.text}`}
    >
      {compact ? (
        "S"
      ) : (
        <>
          Shadow{" "}
          <span className={beat.state === "stale" ? "" : "text-muted"} data-testid="shadow-heartbeat">
            · {beat.text}
          </span>
        </>
      )}
    </th>
  );
}

/** One price row: memoised on its numbers, so a frame redraws only the rows that changed.
 * #348: Bid | Price | Ask | the 12 px memory mark (then the Shadow lane when it is on). */
const LadderRow = memo(function LadderRow({
  scale,
  decimals,
  showLane,
  compact,
  outlined,
  open,
  onMark,
  laneId,
  glyph,
  text,
  label,
  opacity,
  extra,
  book,
  level,
  zone,
  area,
  ...row
}: LadderRowData &
  LaneProps & {
    scale: number;
    decimals: number;
    showLane: boolean;
    compact: boolean;
    /** The row of the detection selected in the strip (#182): a `shadow` outline. */
    outlined: boolean;
    /** The row whose memory line is open under the ladder (#348). */
    open: boolean;
    onMark: (price: number) => void;
  }) {
  const lane: LaneProps = { laneId, glyph, text, label, opacity, extra, book, level, zone, area };
  const bar = (btc: number) => (scale > 0 ? Math.min(100, (100 * btc) / scale) : 0);
  const bold = (btc: number) => (btc >= BOLD_BTC ? "font-bold" : "");
  const highlight = outlined
    ? "outline outline-2 -outline-offset-2 outline-shadow"
    : row.last
      ? "outline outline-1 -outline-offset-1 outline-info"
      : "";
  return (
    <tr
      className={`border-t border-line whitespace-nowrap ${row.last ? "bg-info/20" : ""} ${highlight}`}
      style={{ height: ROW_PX }}
      data-testid="ladder-row"
      data-price={row.price}
      data-last={row.last || undefined}
      data-selected={outlined || undefined}
    >
      <td className={`relative text-right ${bold(row.bid)}`} data-testid="ladder-bid">
        <span aria-hidden className="absolute inset-y-px right-0 bg-up/25" style={{ width: `${bar(row.bid)}%` }} />
        <span className="relative">{blank(row.bid)}</span>
      </td>
      <td
        className={`px-1 text-center ${row.averageColor ? "font-semibold" : ""}`}
        data-testid="ladder-price"
        data-average={row.average || undefined}
        title={row.average || undefined}
        style={row.averageColor ? { color: row.averageColor, boxShadow: `inset 2px 0 0 ${row.averageColor}` } : undefined}
      >
        {row.last && <span aria-label="last price">◀ </span>}
        {formatPrice(row.price, decimals)}
        {row.average && <span className="sr-only">, {row.average}</span>}
        {row.flag && (
          <span className="ml-1 text-[11px] font-normal text-wall" data-testid="book-flag">
            ⚑ {row.flag}
          </span>
        )}
      </td>
      <td className={`relative text-left ${bold(row.ask)}`} data-testid="ladder-ask">
        <span aria-hidden className="absolute inset-y-px left-0 bg-down/25" style={{ width: `${bar(row.ask)}%` }} />
        <span className="relative">{blank(row.ask)}</span>
      </td>
      <td className="p-0 text-center" data-testid="ladder-memory">
        {row.markGlyph && (
          <button
            type="button"
            className="w-full leading-none font-bold focus-visible:outline-2 focus-visible:outline-info"
            style={{ color: row.markColor }}
            aria-label={row.markLabel}
            aria-expanded={open}
            title={row.markLabel}
            data-testid="memory-mark"
            onClick={() => onMark(row.price)}
          >
            {row.markGlyph}
          </button>
        )}
      </td>
      {showLane && <LaneCellView lane={lane} compact={compact} />}
    </tr>
  );
});

/** Everything the ladder draws at one moment: what a pause keeps on the screen. */
interface LadderView {
  rows: (LadderRowData & { lane: LaneProps })[];
  /** #348: the averages off the ladder, pinned above and below it. */
  above: { label: string; color: string }[];
  below: { label: string; color: string }[];
  prices: number[];
  scale: number;
  decimals: number;
  mid: string;
  waiting: string | null;
  group: Group;
}

/** Column widths (#348): Bid | Price | Ask | the 12 px memory mark, with the Shadow lane (40 %,
 * 17 % on a phone) or without it. */
const MARK_PX = "12px";
const WIDTHS = {
  none: ["30%", "40%", "30%", MARK_PX],
  lane: ["18%", "24%", "18%", MARK_PX, "40%"],
  compact: ["24%", "32%", "24%", MARK_PX, "20%"],
};

const noSubscribe = () => () => {};

/** The level memory's and the averages' legend (#348), in their colours. */
function MemoryLegend({ live, asOf }: { live: string | null; asOf: string }) {
  return (
    <div className="mt-1.5 text-[11px] text-muted" data-testid="dom-legend">
      <p className="flex flex-wrap gap-x-2">
        {KINDS.map((k) => (
          <span key={k}>
            <b style={{ color: KIND_STYLE[k].color }}>{KIND_STYLE[k].glyph}</b> {KIND_STYLE[k].word}
          </span>
        ))}
      </p>
      <p className="flex flex-wrap gap-x-2">
        <span>5 min:</span>
        <span style={{ color: tokens.ema9 }}>EMA 9</span>
        <span style={{ color: tokens.sma20 }}>SMA 20</span>
        <span style={{ color: tokens.vwap }}>VWAP</span>
      </p>
      {live !== null && (
        <p data-testid="memory-since">Kept: the last 5 days (UTC); live marks since {whenText(live, asOf)}</p>
      )}
    </div>
  );
}

/** The DOM as a price ladder (handoff "BookColumn", #113): fixed price rows of the grouping's
 * step, bids on the left and asks on the right, the last price's row marked as it moves. The
 * ladder recenters when the price comes within 20 % of its height from an edge (unless the
 * owner turns auto-center off), on ⟳ Center, and on a new grouping. `depth`: rows above and
 * below the centre (20, 14 on a phone).
 *
 * #182: with `lane` (the "Shadow" switch on) a sixth column shows what the shadow detector sees
 * at each price, the pulled/added flags move into it, and `footer` (the legend and the event
 * strip) sits under the ladder. `paused` keeps the ladder as it was: no row moves, no mark
 * fades. `selected` outlines the row of a detection picked in the strip. */
export function BookColumn({
  store,
  depth,
  autoCenter,
  onAutoCenter,
  className = "",
  grip,
  lane = null,
  compact = false,
  paused = false,
  onPause,
  selected = null,
  footer,
  notice,
  idle,
  market = null,
  memory = false,
}: {
  store: FlowStore;
  depth: number;
  autoCenter: boolean;
  onAutoCenter: (on: boolean) => void;
  className?: string;
  /** The panel's move handle on the Overview's grid (#156). */
  grip?: ReactNode;
  lane?: LaneInput | null;
  /** A phone: the lane shows glyphs only. */
  compact?: boolean;
  paused?: boolean;
  onPause?: () => void;
  selected?: StripEntry | null;
  footer?: ReactNode;
  /** #330: what time the ladder shows while a trade is reviewed (live, or the replay's state). */
  notice?: ReactNode;
  /** What an empty ladder says instead of "Waiting for the flow stream…" (#330: the replay). */
  idle?: string;
  /** #348: the 5-minute averages' source (the live market); null: none drawn (a playback). */
  market?: MarketStore | null;
  /** #348: read and show the level memory (the live DOM; not a playback). */
  memory?: boolean;
}) {
  useSyncExternalStore(store.subscribe, () => store.revision);
  // #348: redraw when a 5-minute bar comes (its averages)
  useSyncExternalStore(market?.subscribe ?? noSubscribe, () => market?.get("5m").revision ?? 0);
  const memoryData = useLevelMemory(memory);
  const [openRow, setOpenRow] = useState<number | null>(null);
  const onMark = useCallback((price: number) => setOpenRow((cur) => (cur === price ? null : price)), []);
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  const [group, setGroup] = useState<Group>(DEFAULT_GROUP);
  const rows = depth * 2;
  useEffect(() => {
    store.setLadder(rows, group, autoCenter);
  }, [store, rows, group, autoCenter]);
  const ladder = store.ladder;
  const tick = store.tickSize;
  const rowOf = (price: number) => ladder.rowOf(price);

  // --- the live view ---
  const prices = ladder.rows === rows ? ladder.prices() : [];
  const shown = new Set(prices);
  const bids = bySide(store, "bid", group, shown);
  const asks = bySide(store, "ask", group, shown);
  const flags = new Map<string, FlagKind>();
  if (!lane) {
    for (const f of store.activeFlags()) flags.set(`${f.side}${bucketOf(f.price, group, f.side, tick)}`, f.kind);
  }
  const placed = lane
    ? placeLane(
        [
          ...laneMarks(lane.day, lane.seen, store.activeFlags(FLAG_KEEP_MS), store.serverNow, reduced),
          ...liveLaneMarks(store.live, store.serverNow, reduced),
        ],
        prices,
        rowOf,
      )
    : null;
  const last = ladder.last;
  const lastRow = last === null ? null : ladder.rowOf(last.price, last.side === "buy" ? "ask" : "bid");
  const decimals = priceDecimals(group, tick);
  // #348: the averages of the newest closed 5-minute candle, on their rows or pinned off the ladder
  const averages = market ? latestAverages(market.get("5m").bars) : [];
  const onLadder = placeAverages(averages, prices, group, tick);
  const lastPrice = last?.price ?? null;
  // #348: each row's newest event from the level memory
  const memoryByRow = useMemo(() => memoryRows(memoryData, group, tick), [memoryData, group, tick]);
  const asOf = memoryData?.as_of ?? "";
  const data = prices.map((price) => {
    const avg = onLadder.rows.get(price) ?? [];
    const events = memoryByRow.get(price) ?? [];
    const newest = events[0];
    return {
      price,
      bid: bids.get(price) ?? 0,
      ask: asks.get(price) ?? 0,
      flag: flags.get(`bid${price}`) ?? flags.get(`ask${price}`) ?? null,
      last: price === lastRow,
      average: avg.map(averageLabel).join(", "),
      averageColor: avg[0]?.color ?? null,
      markGlyph: newest ? glyphOf(newest) : "",
      markColor: newest ? KIND_STYLE[newest.kind].color : "",
      markLabel: newest ? markLabel(price, decimals, events, asOf) : "",
      lane: placed ? laneProps(placed.cells.get(price), placed.zone.get(price), placed.area.get(price)) : NO_LANE,
    };
  });
  const pin = (a: (typeof averages)[number], where: "above" | "below") => ({
    label: pinnedLabel(a, where, lastPrice),
    color: a.color,
  });
  const openEvents = openRow === null ? [] : (memoryByRow.get(openRow) ?? []);
  const openFirst = openEvents[0];
  const bid = store.bestBid();
  const ask = store.bestAsk();
  const live: LadderView = {
    rows: data,
    above: onLadder.above.map((a) => pin(a, "above")),
    below: onLadder.below.map((a) => pin(a, "below")),
    prices,
    scale: Math.max(0, ...data.map((r) => Math.max(r.bid, r.ask))),
    decimals,
    mid:
      (last !== null ? `Last ${formatPrice(last.price, 1)}` : "No trade yet") +
      (bid !== null && ask !== null ? ` · spread ${formatPrice(ask - bid, 1)}` : ""),
    waiting: !store.hasBook || prices.length === 0 ? (store.connected ? "Waiting for the book…" : (idle ?? "Waiting for the flow stream…")) : null,
    group,
  };

  // --- the pause: the view as it was when the owner pressed it ---
  const [frozen, setFrozen] = useState<LadderView | null>(null);
  const [wasPaused, setWasPaused] = useState(paused);
  if (paused !== wasPaused) {
    setWasPaused(paused);
    setFrozen(paused ? live : null);
  }
  const view = paused && frozen ? frozen : live;

  const selectedRow = selected ? rowOf(selected.price) : null;
  const away = selected ? offLadder(selected.price, view.prices, rowOf) : null;
  const widths = lane ? (compact ? WIDTHS.compact : WIDTHS.lane) : WIDTHS.none;
  return (
    <section
      // relative: its screen-reader-only text stays inside the panel's scroll, not below the page
      className={`relative flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-3 ${className}`}
      aria-label="DOM"
      data-testid="dom"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-1">
          <h2 className="text-[13px] font-semibold">DOM</h2>
          <HelpLink to={helpLink("reading-flow#dom")} name="DOM" />
        </span>
        <div className="flex items-center gap-1">
          {onPause && (
            <button
              type="button"
              aria-pressed={paused}
              onClick={onPause}
              className={`rounded-full border px-2 py-0.5 text-[12px] ${
                paused ? "border-warn/70 bg-warn/15 text-text" : "border-line text-text"
              }`}
              data-testid="ladder-pause"
            >
              {paused ? "▶ Resume" : "❚❚ Pause"}
            </button>
          )}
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
      {notice}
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
        {view.mid}
      </p>
      {selected && away && (
        <button
          type="button"
          onClick={() => {
            store.centerLadder(selected.price);
            onAutoCenter(false);
          }}
          className="mt-1 self-start rounded-full border border-shadow/70 px-2 py-0.5 text-[12px] text-shadow"
          data-testid="ladder-off"
        >
          {away === "above" ? "↑" : "↓"} {levelPrice(selected.price)} is {away} the ladder · Center on it
        </button>
      )}
      {view.waiting === null &&
        view.above.map((a) => (
          <p key={a.label} className="mt-1 text-[12px] font-semibold" style={{ color: a.color }} data-testid="average-above">
            {a.label}
          </p>
        ))}
      {view.waiting !== null ? (
        <p className="mt-2 text-muted">{view.waiting}</p>
      ) : (
        <table className="mt-1 w-full table-fixed text-[12px]" data-testid="ladder" data-rows={rows}>
          <caption className="sr-only">
            Price ladder grouped by {view.group} USD: bids on the left, asks on the right, the 5-minute averages on their
            price, then each level&apos;s memory mark{lane ? "; then what the shadow detector sees at each price" : ""}
          </caption>
          <colgroup>
            {widths.map((w, i) => (
              <col key={i} style={w === "auto" ? undefined : { width: w }} />
            ))}
          </colgroup>
          <thead className="text-muted">
            <tr style={{ height: ROW_PX }}>
              <th scope="col" className="text-right font-normal">Bid</th>
              <th scope="col" className="text-center font-normal">Price</th>
              <th scope="col" className="text-left font-normal">Ask</th>
              <th scope="col" className="p-0 font-normal" title="Level memory">
                <span className="sr-only">Level memory</span>
              </th>
              {lane && <LaneHead live={store.live} compact={compact} />}
            </tr>
          </thead>
          <tbody>
            {view.rows.map(({ lane: cell, ...r }) => (
              <LadderRow
                key={r.price}
                {...r}
                {...cell}
                scale={view.scale}
                decimals={view.decimals}
                showLane={lane !== null}
                compact={compact}
                outlined={r.price === selectedRow}
                open={r.price === openRow}
                onMark={onMark}
              />
            ))}
          </tbody>
        </table>
      )}
      {view.waiting === null &&
        view.below.map((a) => (
          <p key={a.label} className="mt-1 text-[12px] font-semibold" style={{ color: a.color }} data-testid="average-below">
            {a.label}
          </p>
        ))}
      {openRow !== null && openFirst && (
        <div className="mt-1 flex items-start gap-1 rounded border border-line bg-bg p-1.5 text-[12px]" data-testid="memory-detail">
          <p className="min-w-0 flex-1" aria-live="polite">
            <span className="font-bold" style={{ color: KIND_STYLE[openFirst.kind].color }} aria-hidden>
              {glyphOf(openFirst)}{" "}
            </span>
            {detailLine(openRow, view.decimals, openEvents, asOf)}
          </p>
          <button
            type="button"
            className="text-muted hover:text-text"
            aria-label="Close the level's details"
            data-testid="memory-detail-close"
            onClick={() => setOpenRow(null)}
          >
            ✕
          </button>
        </div>
      )}
      <MemoryLegend live={memoryData?.live_since ?? null} asOf={asOf} />
      {footer}
    </section>
  );
}
