import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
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
import type { ShadowDay, VolumeProfileData } from "../schema";
import {
  barPct,
  binsToRows,
  DELTA_MIN_PX,
  DELTA_WIDTHS,
  deltaBarPct,
  largest,
  LINE_EDGE,
  loadDeltaWidth,
  profileCellLabel,
  profileMarks,
  saveDeltaWidth,
  spanHead,
  SPAN_HEADS,
  type ProfileMark,
} from "../lib/domProfile";
import { DOM_SPANS, loadDomSpan, otherSpan, saveDomSpan, SPAN_LABEL, SPAN_WORDS, type DomSpan } from "../lib/profileSpan";
import { columnAt, formatNet, netByRow, placeNet, rowsAbove, WINDOW_MS, type NetColumn } from "../lib/netLiquidity";
import { backStep, dragRows, keyRows, pxToRows, scrollChip, secondsLeft, wheelPx } from "../lib/ladderScroll";
import { RETURN_SECONDS } from "../lib/flowSettings";
import {
  COLUMN_NAME,
  columnsOf,
  defaultCss,
  defaultPx,
  fitFont,
  FONT_PX,
  measuredMins,
  minsAt,
  type MeasureText,
  KEY_STEP_PX,
  loadWidths,
  MIN_PX,
  moveEdge,
  resetColumn,
  saveWidths,
  toShares,
  widthsKey,
  type ColumnId,
  type Variant,
} from "../lib/domColumns";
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
  /** The pulled/added flag (the Shadow switch off); #390: in Right 1 or Right 2, by `flagColumn`. */
  flag: FlagKind | null;
  flagColumn: NetColumn | null;
  last: boolean;
  /** #348: the 5-minute averages on this row, "EMA 9 48,687.5 (5 min)", "" when none. */
  average: string;
  /** The first one's colour (EMA 9, SMA 20, VWAP), null when none. */
  averageColor: string | null;
  /** #348: the row's newest level-memory event: its glyph, colour and name; "" when none. */
  markGlyph: string;
  markColor: string;
  markLabel: string;
  /** #390: the profile's gray bar (% of the cell), null when no bin covers the row. #396: the
   * profile the header picks (Swing or Day). */
  vpPct: number | null;
  /** The same profile's delta bar (% of the cell, against the profile's largest |delta|, which
   * fills the "Δ bar width"), null when no bin covers the row. */
  deltaPct: number | null;
  /** The delta's sign: buyers (+) or sellers (−) dominated. */
  deltaUp: boolean;
  /** "POC", "VAH", "VAL" (several joined by a space), "" when none. */
  vpMarks: string;
  /** The left cell's words, "" when it has nothing. */
  vpLabel: string;
  /** #390: BTC added − pulled in the last 5 minutes, null when none (or off the ±10 rows). */
  net: number | null;
  netColumn: NetColumn | null;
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

/** #396: each mark's line: its colour (the theme's POC red, VAH pink (#416), VAL orange) and where
 * it sits in the row (`LINE_EDGE`). */
const LINE_CLASS: Record<ProfileMark, string> = {
  POC: "top-1/2 -translate-y-1/2 bg-poc",
  VAH: "top-0 bg-vah",
  VAL: "bottom-0 bg-val",
};

/** #390: the left cell. The profile as a gray bar from the left, its delta as a thin green
 * (buyers) or red (sellers) bar over it, and the POC, VAH or VAL at the right. A row no bin
 * covers is empty: no bar, not a zero one. #396: each mark also draws its line across this
 * cell only (POC red through the middle, VAH pink at the row's top, VAL orange at its bottom);
 * its name stays as text in the text colour, so colour is never the only signal. */
function VpCell({ row }: { row: LadderRowData }) {
  const marks = row.vpMarks ? (row.vpMarks.split(" ") as ProfileMark[]) : [];
  return (
    <td
      className="relative overflow-hidden p-0"
      data-testid="ladder-vp"
      data-vp={row.vpPct === null ? undefined : Math.round(row.vpPct)}
      data-delta={row.deltaPct === null ? undefined : `${row.deltaUp ? "+" : "−"}${Math.round(row.deltaPct)}`}
      data-marks={row.vpMarks || undefined}
      title={row.vpLabel || undefined}
    >
      {row.vpPct !== null && (
        <span aria-hidden className="absolute inset-y-px left-0 bg-muted/35" style={{ width: `${row.vpPct}%` }} data-testid="vp-bar" />
      )}
      {row.deltaPct !== null && row.deltaPct > 0 && (
        <span
          aria-hidden
          className={`absolute top-[5px] bottom-[5px] left-0 ${row.deltaUp ? "bg-up" : "bg-down"}`}
          // a non-zero delta keeps DELTA_MIN_PX, however thin its share of the scale
          style={{ width: `${row.deltaPct}%`, minWidth: DELTA_MIN_PX }}
          data-testid="delta-bar"
        />
      )}
      {marks.map((mark) => (
        <span
          key={mark}
          aria-hidden
          className={`absolute inset-x-0 h-0.5 ${LINE_CLASS[mark]}`}
          data-testid="vp-line"
          data-mark={mark}
          data-edge={LINE_EDGE[mark]}
        />
      ))}
      {row.vpMarks && (
        <span aria-hidden className="relative block truncate pr-0.5 text-right text-[10px] leading-none font-semibold text-text" data-testid="vp-mark">
          {row.vpMarks}
        </span>
      )}
      {row.vpLabel && <span className="sr-only">{row.vpLabel}</span>}
    </td>
  );
}

/** #390: Right 1 or Right 2: the row's net added − pulled when it goes in this column, "+26.0"
 * green or "−8.1" red (the sign says it too), after the row's yellow ⚑ added/pulled flag when one
 * is up (owner 2026-12-28: "⚑ +26.0"; the word for a screen reader and in the title). */
function NetCellView({ net, flag, testId }: { net: number | null; flag: FlagKind | null; testId: string }) {
  const words = [
    flag ? `${flag} now` : null,
    net !== null ? `${formatNet(net)} BTC added − pulled here in the last 5 minutes` : null,
  ].filter(Boolean);
  return (
    <td className="relative truncate pr-0.5 text-right" data-testid={testId} data-net={net ?? undefined} title={words.join(" · ") || undefined}>
      {/* the ⚑ over the cell's left edge, so the number keeps its whole width (it shows 1 s) */}
      {flag && (
        <span className="absolute top-1/2 left-0 -translate-y-1/2 text-[10px] leading-none text-wall" data-testid="book-flag" data-flag={flag}>
          ⚑<span className="sr-only"> {flag} </span>
        </span>
      )}
      {net !== null && (
        <span className={net > 0 ? "text-up-text" : "text-down-text"} data-testid="net-btc">
          {formatNet(net)}
        </span>
      )}
    </td>
  );
}

/** A depth bar's width (% of its cell): the size against the largest bid or ask on screen. */
export function depthPct(btc: number, scale: number): number {
  return scale > 0 ? Math.min(100, (100 * btc) / scale) : 0;
}

/** One price row: memoised on its numbers, so a frame redraws only the rows that changed.
 * #348: Bid | Price | Ask | the 12 px memory mark (then the Shadow lane when it is on).
 * The owner, 2026-12-28 (reversing #390's removal): the depth bars are back behind the Bid and
 * Ask numbers, green from the right and red from the left at 25 %, "they truly show by first look
 * where the big entries are"; the number stays on top. */
export const LadderRow = memo(function LadderRow({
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
  scale,
  ...row
}: LadderRowData &
  LaneProps & {
    /** The largest bid or ask on screen: the depth bars' 100 %. */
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
      <VpCell row={row} />
      <td className={`relative truncate text-right ${bold(row.bid)}`} data-testid="ladder-bid" title={blank(row.bid) || undefined}>
        {row.bid > 0 && (
          <span
            aria-hidden
            className="absolute inset-y-px right-0 bg-up/25"
            style={{ width: `${depthPct(row.bid, scale)}%` }}
            data-testid="depth-bar"
            data-pct={Math.round(depthPct(row.bid, scale))}
          />
        )}
        <span className="relative">{blank(row.bid)}</span>
      </td>
      <td
        className={`relative truncate px-0.5 text-center ${row.averageColor ? "font-semibold" : ""}`}
        data-testid="ladder-price"
        data-average={row.average || undefined}
        title={row.average || undefined}
        style={row.averageColor ? { color: row.averageColor, boxShadow: `inset 2px 0 0 ${row.averageColor}` } : undefined}
      >
        {/* #390: the ◀ in the cell's left padding, so the narrower column keeps the price whole */}
        {row.last && (
          <span aria-label="last price" className="absolute top-1/2 left-0 -translate-y-1/2 text-[9px] leading-none">
            ◀
          </span>
        )}
        {formatPrice(row.price, decimals)}
        {row.average && <span className="sr-only">, {row.average}</span>}
      </td>
      <td className={`relative truncate pl-0.5 text-left ${bold(row.ask)}`} data-testid="ladder-ask" title={blank(row.ask) || undefined}>
        {row.ask > 0 && (
          <span
            aria-hidden
            className="absolute inset-y-px left-0 bg-down/25"
            style={{ width: `${depthPct(row.ask, scale)}%` }}
            data-testid="depth-bar"
            data-pct={Math.round(depthPct(row.ask, scale))}
          />
        )}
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
      <NetCellView net={row.netColumn === "r1" ? row.net : null} flag={row.flagColumn === "r1" ? row.flag : null} testId="ladder-r1" />
      <NetCellView net={row.netColumn === "r2" ? row.net : null} flag={row.flagColumn === "r2" ? row.flag : null} testId="ladder-r2" />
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
  /** The largest bid or ask among the rows on screen: the depth bars' 100 %. */
  scale: number;
  prices: number[];
  decimals: number;
  mid: string;
  waiting: string | null;
  group: Group;
}

/** #390: the headers' one-line readings. #396: the VP column's follows its span. */
function vpTitle(span: DomSpan): string {
  return (
    `VP · Δ ${SPAN_LABEL[span]}: gray, the volume profile ${SPAN_WORDS[span]}, its POC (red line), VAH (pink) and VAL (orange); ` +
    `over it, the same span's aggression delta per price, green where buyers dominated, red where sellers did; the profile's most one-sided price fills the Δ bar width, the others in proportion. ` +
    `Switch to ${SPAN_LABEL[otherSpan(span)]} (${SPAN_WORDS[otherSpan(span)]}) above the ladder`
  );
}
/** The header cell's spare pixel: its words fit the column with it. */
const SPAN_PAD_PX = 1;
const NET_TITLE = `+/− 5m: BTC added minus pulled at each price in the last ${WINDOW_MS / 60_000} minutes (changes of 5 BTC or more), below the price on the left, above it on the right, 10 rows each side; empty after a page load, it fills over 5 minutes. A large + where aggression keeps hitting: an iceberg or a refill holding the price`;

/** #390: the column edges' handles, over the header: drag, or focus and press ← →; a
 * double-click puts the column back to its default width. */
function EdgeHandles({
  columns,
  mins,
  px,
  onMove,
  onCommit,
  onReset,
}: {
  columns: readonly ColumnId[];
  px: readonly number[];
  /** A step of a drag: the widths drawn, not saved. */
  onMove: (px: number[]) => void;
  /** The widths to save. */
  onCommit: (px: number[]) => void;
  onReset: (index: number) => void;
  /** Each column's minimum (px), in `columns`' order. */
  mins: readonly number[];
}) {
  const drag = useRef<{ index: number; pointer: number; startX: number; start: number[]; last: number[] } | null>(null);
  const onPointerDown = (event: PointerEvent<HTMLButtonElement>, index: number) => {
    if (event.button !== 0) return;
    event.preventDefault();
    drag.current = { index, pointer: event.pointerId, startX: event.clientX, start: [...px], last: [...px] };
    event.currentTarget.setPointerCapture(event.pointerId);
    event.currentTarget.focus();
  };
  const onPointerMove = (event: PointerEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (!d || d.pointer !== event.pointerId) return;
    d.last = moveEdge(d.start, d.index, event.clientX - d.startX, mins);
    onMove(d.last);
  };
  const finish = (event: PointerEvent<HTMLButtonElement>, commit: boolean) => {
    const d = drag.current;
    if (!d || d.pointer !== event.pointerId) return;
    drag.current = null;
    if (commit && d.last.some((w, i) => w !== d.start[i])) onCommit(d.last);
    else onMove(d.start);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const dx = event.key === "ArrowLeft" ? -KEY_STEP_PX : event.key === "ArrowRight" ? KEY_STEP_PX : 0;
    if (dx === 0) return;
    event.preventDefault();
    onCommit(moveEdge(px, index, dx, mins));
  };
  const edges = px.map((_, i) => px.slice(0, i + 1).reduce((a, b) => a + b, 0));
  return (
    <>
      {columns.slice(0, -1).map((id, index) => {
        const left = edges[index] ?? 0;
        return (
          <button
            key={id}
            type="button"
            className="group absolute top-0 z-10 w-2 -translate-x-1/2 cursor-col-resize touch-none focus-visible:outline-2 focus-visible:outline-info"
            style={{ left, height: ROW_PX }}
            aria-label={`Resize ${COLUMN_NAME[id]}`}
            title={`Resize ${COLUMN_NAME[id]}: drag, or ← →; double-click for its default width`}
            data-testid={`resize-col-${id}`}
            onPointerDown={(event) => onPointerDown(event, index)}
            onPointerMove={onPointerMove}
            onPointerUp={(event) => finish(event, true)}
            onPointerCancel={(event) => finish(event, false)}
            onKeyDown={(event) => onKeyDown(event, index)}
            onDoubleClick={() => onReset(index)}
          >
            <span aria-hidden className="mx-auto block h-full w-px bg-line group-hover:bg-muted group-focus-visible:bg-info" />
          </button>
        );
      })}
    </>
  );
}

const COLUMN_IDS = Object.keys(MIN_PX) as ColumnId[];

/** Measures text as the ladder draws it (its font, tabular figures) at 12 px: a hidden span in
 * the ladder's box. */
function textMeasure(box: HTMLElement): MeasureText {
  return (text, weight) => {
    const span = document.createElement("span");
    span.textContent = text;
    span.style.cssText = `position:absolute;visibility:hidden;white-space:nowrap;font-size:${FONT_PX}px;font-weight:${weight}`;
    box.appendChild(span);
    const width = span.getBoundingClientRect().width;
    span.remove();
    return width;
  };
}

/** #399: "↕ scrolled · back in 3s", ticking on its own so the ladder does not redraw each second. */
function ScrollChip({ lastMove, autoCenter, returnS }: { lastMove: number; autoCenter: boolean; returnS: number }) {
  const now = useNow(250);
  return (
    <span className="shrink-0 rounded-full border border-info/60 px-2 py-0.5 text-[11px] text-text" data-testid="ladder-scrolled" aria-live="polite">
      {scrollChip(autoCenter, secondsLeft(lastMove, Math.max(now, lastMove), returnS))}
    </span>
  );
}

/** #399: the ladder's scrolling: the wheel (a native listener, so it can keep the page from
 * scrolling), a drag (mouse, pen or touch, past 4 px so a click stays a click), ↑ ↓ PageUp
 * PageDown on the focused ladder; then, with auto-center on, back to the price `returnS` after
 * the last movement, in a few frames (at once with reduced motion). Paused, it does not move. */
function useLadderScroll(
  store: FlowStore,
  box: HTMLElement | null,
  rows: number,
  autoCenter: boolean,
  returnS: number,
  reduced: boolean,
  paused: boolean,
) {
  const [lastMove, setLastMove] = useState<number | null>(null);
  const wheelRest = useRef(0);
  const drag = useRef<{ id: number; y: number; total: number; on: boolean } | null>(null);
  const frame = useRef<number | null>(null);
  const cancelBack = () => {
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
  };
  const move = useCallback(
    (by: number) => {
      if (by === 0 || paused || !store.ladder.centred()) return;
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      frame.current = null;
      store.scrollLadder(by);
      setLastMove(performance.now());
    },
    [store, paused],
  );
  useEffect(() => {
    if (!box) return;
    const onWheel = (event: WheelEvent) => {
      if (event.ctrlKey || !store.ladder.centred() || paused) return; // a pinch zooms the page
      event.preventDefault();
      const out = pxToRows(wheelRest.current + wheelPx(event.deltaY, event.deltaMode, ROW_PX, rows), ROW_PX);
      wheelRest.current = out.restPx;
      move(out.rows);
    };
    box.addEventListener("wheel", onWheel, { passive: false });
    return () => box.removeEventListener("wheel", onWheel);
  }, [box, rows, move, store, paused]);
  // back to the price, `returnS` after the last movement
  useEffect(() => {
    if (lastMove === null || !autoCenter) return;
    const back = () => {
      frame.current = null;
      const price = store.ladderPrice();
      const offset = price === null ? 0 : store.ladder.offsetOf(price);
      const by = backStep(offset);
      if (reduced || by === 0 || by === offset) {
        store.backLadder();
        setLastMove(null);
        return;
      }
      store.scrollLadder(by);
      frame.current = requestAnimationFrame(back);
    };
    const timer = window.setTimeout(back, Math.max(0, lastMove + returnS * 1000 - performance.now()));
    return () => {
      window.clearTimeout(timer);
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      frame.current = null;
    };
  }, [lastMove, autoCenter, returnS, reduced, store]);
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.target !== event.currentTarget) return; // a button inside keeps its keys
    const by = keyRows(event.key, rows);
    if (by === null) return;
    event.preventDefault();
    move(by);
  };
  const onPointerDown = (event: PointerEvent<HTMLElement>) => {
    if ((event.target as HTMLElement).closest("button, select, a")) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    drag.current = { id: event.pointerId, y: event.clientY, total: 0, on: false };
  };
  const onPointerMove = (event: PointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d || d.id !== event.pointerId) return;
    d.total += event.clientY - d.y;
    d.y = event.clientY;
    if (!d.on) {
      if (Math.abs(d.total) < 4) return;
      d.on = true;
      event.currentTarget.setPointerCapture(event.pointerId);
    }
    const out = dragRows(d.total, ROW_PX);
    d.total = out.restPx;
    move(out.rows);
  };
  const onPointerUp = (event: PointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d || d.id !== event.pointerId) return;
    if (d.on && event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    drag.current = null;
  };
  /** ⟳ Center: back now, nothing left to count down. */
  const stop = () => {
    cancelBack();
    setLastMove(null);
  };
  return { lastMove, onKeyDown, onPointerDown, onPointerMove, onPointerUp, stop };
}

/** #390: the ladder's column widths: the owner's saved shares, else the defaults, and the
 * ladder's measured width (the handles' places). */
function useColumnWidths(variant: Variant, instance: string, box: HTMLElement | null) {
  const columns = useMemo(() => columnsOf(variant), [variant]);
  const key = widthsKey(instance, columns);
  const [saved, setSaved] = useState<{ key: string; shares: number[] | null }>(() => ({
    key,
    shares: loadWidths(window.localStorage, key, columns.length),
  }));
  const [dragging, setDragging] = useState<number[] | null>(null);
  if (saved.key !== key) {
    setSaved({ key, shares: loadWidths(window.localStorage, key, columns.length) });
    setDragging(null);
  }
  const [tablePx, setTablePx] = useState(0);
  // the minimums measured from the text in the font this browser uses (it differs by OS)
  const [measured, setMeasured] = useState<Record<ColumnId, number>>(MIN_PX);
  // #396: the VP header's toggle texts at 12 px, so the longest that fits is shown
  const [heads, setHeads] = useState<Record<string, number> | null>(null);
  useEffect(() => {
    // the first observation comes at once: the ladder's width, then each change of it
    if (!box || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setTablePx(entry.contentRect.width);
      const measure = textMeasure(box);
      setMeasured((current) => {
        const next = measuredMins(measure);
        return COLUMN_IDS.every((id) => next[id] === current[id]) ? current : next;
      });
      setHeads((current) => current ?? Object.fromEntries(Object.values(SPAN_HEADS).flat().map((t) => [t, measure(t, 400)])));
    });
    observer.observe(box);
    return () => observer.disconnect();
  }, [box]);
  const fontPx = fitFont(variant, tablePx, measured);
  const mins = minsAt(measured, fontPx);
  const minList = columns.map((c) => mins[c]);
  const shares = dragging ? toShares(dragging) : saved.shares;
  const px = tablePx > 0 ? (shares ? shares.map((s) => s * tablePx) : defaultPx(variant, tablePx, mins)) : null;
  const css = shares ? shares.map((s) => `${(s * 100).toFixed(3)}%`) : tablePx > 0 && px ? toShares(px).map((s) => `${(s * 100).toFixed(3)}%`) : defaultCss(variant);
  const commit = (next: number[] | null) => {
    const value = next === null ? null : toShares(next);
    saveWidths(window.localStorage, key, value);
    setSaved({ key, shares: value });
    setDragging(null);
  };
  const reset = (index: number) => {
    if (!px) return;
    commit(resetColumn(px, index, defaultPx(variant, tablePx, mins), minList));
  };
  /** #396: a text's width at the ladder's font size, once measured; null before. */
  const headPx = heads ? (text: string) => ((heads[text] ?? Infinity) * fontPx) / FONT_PX : null;
  return { columns, css, px, fontPx, mins: minList, custom: saved.shares !== null, onMove: setDragging, commit, reset, headPx };
}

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
        <span style={{ color: tokens.sma200 }}>SMA200</span>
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
  profile = null,
  dayProfile = null,
  instance = "panel",
  returnS = 3,
  onReturnS,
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
  /** #390: the chart's anchored volume profile (the left column's "Swing"), null: none. */
  profile?: VolumeProfileData | null;
  /** #390: the UTC day's volume profile (the left column's "Day", #396), null: none. */
  dayProfile?: VolumeProfileData | null;
  /** #399: seconds after the last scroll before the ladder comes back, and its select. */
  returnS?: number;
  onReturnS?: (seconds: number) => void;
  /** #390: which DOM this is ("panel", "phone"): its column widths and (#396) its profile span
   * are saved apart. */
  instance?: string;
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
  // #390: the profiles on the rows (the whole profile, so a bar's width keeps its scale as the
  // ladder moves), and the 5-minute added − pulled on the 10 rows each side of the price
  // #396: one profile, the header's pick (Swing or Day, saved per DOM): its gray bars, its lines
  // and its delta together. The gray bars are against the profile's busiest price; the delta
  // against the profile's largest |delta| over all its rows, so its most one-sided price fills the
  // "Δ bar width" (saved per DOM). Not #396's largest |delta| on screen (a breakout into a fresh,
  // lightly traded region filled the column on every row), nor #421's largest volume (net delta is
  // about 1.5 % of gross volume, so every bar sat at the 2 px minimum whatever the setting).
  const [span, setSpan] = useState<{ instance: string; span: DomSpan }>(() => ({ instance, span: loadDomSpan(window.localStorage, instance) }));
  if (span.instance !== instance) setSpan({ instance, span: loadDomSpan(window.localStorage, instance) });
  const onSpan = (next: DomSpan) => {
    saveDomSpan(window.localStorage, instance, next);
    setSpan({ instance, span: next });
  };
  const shownProfile = span.span === "day" ? dayProfile : profile;
  const vp = useMemo(() => binsToRows(shownProfile?.found ? shownProfile.bins : [], group, tick), [shownProfile, group, tick]);
  const vpScale = useMemo(() => largest(vp.volume), [vp]);
  const deltaScale = useMemo(() => largest(vp.delta), [vp]);
  const marks = useMemo(() => profileMarks(shownProfile, group, tick), [shownProfile, group, tick]);
  const [deltaWidth, setDeltaWidth] = useState<{ instance: string; pct: number }>(() => ({ instance, pct: loadDeltaWidth(window.localStorage, instance) }));
  if (deltaWidth.instance !== instance) setDeltaWidth({ instance, pct: loadDeltaWidth(window.localStorage, instance) });
  const onDeltaWidth = (pct: number) => {
    saveDeltaWidth(window.localStorage, instance, pct);
    setDeltaWidth({ instance, pct });
  };
  const step = ladder.step();
  const net = placeNet(netByRow(store.net, group, tick), prices, lastRow, last?.side ?? null, step);
  // #390: the ⚑ flag's column, on any row: above the price Right 2, below it Right 1; with no
  // price yet, by the flag's side (a bid's below, an ask's above). #399: counted from the price,
  // so it holds with the price scrolled off the ladder
  const data = prices.map((price) => {
    const avg = onLadder.rows.get(price) ?? [];
    const bidFlag = flags.get(`bid${price}`);
    const flag = bidFlag ?? flags.get(`ask${price}`) ?? null;
    const flagColumn: NetColumn | null =
      flag === null
        ? null
        : lastRow !== null
          ? columnAt(-rowsAbove(price, lastRow, step), 0, last?.side ?? null)
          : bidFlag
            ? "r1"
            : "r2";
    const events = memoryByRow.get(price) ?? [];
    const newest = events[0];
    const volume = vp.volume.get(price);
    const delta = vp.delta.get(price);
    const rowMarks = marks.get(price) ?? [];
    const cell = net.get(price);
    return {
      price,
      bid: bids.get(price) ?? 0,
      ask: asks.get(price) ?? 0,
      flag,
      flagColumn,
      last: price === lastRow,
      average: avg.map(averageLabel).join(", "),
      averageColor: avg[0]?.color ?? null,
      markGlyph: newest ? glyphOf(newest) : "",
      markColor: newest ? KIND_STYLE[newest.kind].color : "",
      markLabel: newest ? markLabel(price, decimals, events, asOf) : "",
      vpPct: volume === undefined ? null : barPct(volume, vpScale),
      deltaPct: delta === undefined ? null : deltaBarPct(delta, deltaScale, deltaWidth.pct),
      deltaUp: (delta ?? 0) > 0,
      vpMarks: rowMarks.join(" "),
      vpLabel: profileCellLabel(volume, delta, rowMarks, span.span),
      net: cell?.btc ?? null,
      netColumn: cell?.column ?? null,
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
    scale: Math.max(0, ...data.map((r) => Math.max(r.bid, r.ask))),
    prices,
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
  const [ladderBox, setLadderBox] = useState<HTMLElement | null>(null);
  const cols = useColumnWidths(lane ? (compact ? "compact" : "lane") : "none", instance, ladderBox);
  const scroll = useLadderScroll(store, ladderBox, rows, autoCenter, returnS, reduced, paused);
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
            onClick={() => {
              store.centerLadder();
              scroll.stop();
            }}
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
        {onReturnS && (
          <label className="ml-auto flex items-center gap-1 text-[12px] text-muted" title="After a scroll, the ladder comes back to the price this long after your last movement (with Auto-center on)">
            Back after
            <select
              className="rounded border border-line bg-surface px-0.5 text-text"
              value={returnS}
              onChange={(event) => onReturnS(Number(event.target.value))}
              data-testid="ladder-return"
            >
              {RETURN_SECONDS.map((s) => (
                <option key={s} value={s}>
                  {s} s
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {/* #396: the VP column's span, Swing or Day, saved per DOM. Above the ladder, not in the
          column's header: that column is 9 to 25 px wide in the Cockpit, too narrow for a button */}
      <div className="mt-1 flex flex-wrap items-center gap-1" role="group" aria-label="Volume profile span" data-testid="vp-span">
        <span className="mr-1 text-[12px] text-muted" title={vpTitle(span.span)}>
          VP · Δ
        </span>
        {DOM_SPANS.map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={span.span === option}
            title={`The VP · Δ column: the volume profile and its delta ${SPAN_WORDS[option]}`}
            onClick={() => onSpan(option)}
            className={`rounded-full border px-2 py-0.5 text-[12px] ${
              span.span === option ? "border-info/60 bg-info/15 text-text" : "border-line text-muted"
            }`}
            data-testid={`vp-span-${option}`}
          >
            {SPAN_LABEL[option]}
          </button>
        ))}
        <label
          className="ml-auto flex items-center gap-1 text-[12px] text-muted"
          title="The delta bar's full width, as a share of the VP · Δ column: the profile's most one-sided price fills it and every other price is in proportion, so a lower width keeps the volume profile readable under it"
        >
          Δ bar width
          <select
            className="rounded border border-line bg-surface px-0.5 text-text"
            value={deltaWidth.pct}
            onChange={(event) => onDeltaWidth(Number(event.target.value))}
            data-testid="delta-width"
          >
            {DELTA_WIDTHS.map((w) => (
              <option key={w} value={w}>
                {w} %
              </option>
            ))}
          </select>
        </label>
      </div>
      {belowTick(group, tick) && (
        <p className="mt-1 text-[12px] text-muted" data-testid="below-tick">
          Below the tick size ({tick}): each tick shows as it is.
        </p>
      )}
      <p className="mt-1 flex items-center gap-2 text-[12px] text-muted" data-testid="book-mid">
        <span className="min-w-0 flex-1">{view.mid}</span>
        {scroll.lastMove !== null && store.ladder.scrolled && (
          <ScrollChip lastMove={scroll.lastMove} autoCenter={autoCenter} returnS={returnS} />
        )}
        {cols.custom && (
          <button
            type="button"
            className="shrink-0 rounded-full border border-line px-2 py-0.5 text-[11px] text-muted hover:text-text"
            onClick={() => cols.commit(null)}
            data-testid="reset-widths"
          >
            Reset widths
          </button>
        )}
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
        <div
          className="relative mt-1 touch-none select-none focus-visible:outline-2 focus-visible:outline-info"
          ref={setLadderBox}
          data-testid="ladder-box"
          data-mins={cols.mins.join(",")}
          data-scrolled={store.ladder.scrolled || undefined}
          tabIndex={0}
          aria-label="Price ladder: scroll with the wheel, a drag, ↑ ↓ or Page Up / Page Down"
          onKeyDown={scroll.onKeyDown}
          onPointerDown={scroll.onPointerDown}
          onPointerMove={scroll.onPointerMove}
          onPointerUp={scroll.onPointerUp}
          onPointerCancel={scroll.onPointerUp}
        >
        {cols.px && <EdgeHandles columns={cols.columns} mins={cols.mins} px={cols.px} onMove={cols.onMove} onCommit={cols.commit} onReset={cols.reset} />}
        <table className="w-full table-fixed" style={{ fontSize: cols.fontPx }} data-testid="ladder" data-rows={rows} data-font={cols.fontPx}>
          <caption className="sr-only">
            Price ladder grouped by {view.group} USD: first the volume profile {SPAN_WORDS[span.span]} with its delta per price,
            then bids, the price and asks, the 5-minute averages on their price, each level&apos;s memory mark, then the BTC
            added minus pulled in the last 5 minutes below and above the price
            {lane ? "; then what the shadow detector sees at each price" : ""}
          </caption>
          <colgroup>
            {cols.css.map((w, i) => (
              <col key={cols.columns[i]} style={{ width: w }} data-testid={`col-${cols.columns[i]}`} />
            ))}
          </colgroup>
          <thead className="text-muted">
            <tr style={{ height: ROW_PX }}>
              <th
                scope="col"
                className="truncate p-0 text-left font-normal"
                title={vpTitle(span.span)}
                data-testid="head-vp"
                data-span={span.span}
              >
                {/* #396: the span's name, the longest words that fit the column (none when even a
                    letter would clip: the title and the toggle above the ladder say it) */}
                <span data-testid="vp-head-text">{spanHead(span.span, cols.px?.[0] ?? null, cols.headPx, SPAN_PAD_PX)}</span>
              </th>
              <th scope="col" className="truncate text-right font-normal" data-testid="head-bid">Bid</th>
              <th scope="col" className="truncate text-center font-normal" data-testid="head-price">Price</th>
              <th scope="col" className="truncate pl-0.5 text-left font-normal" data-testid="head-ask">Ask</th>
              <th scope="col" className="p-0 font-normal" title="Level memory">
                <span className="sr-only">Level memory</span>
              </th>
              <th scope="col" colSpan={2} className="truncate text-center font-normal" title={NET_TITLE} data-testid="head-net">
                +/− 5m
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
        </div>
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
