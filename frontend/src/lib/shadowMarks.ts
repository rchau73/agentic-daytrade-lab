// What the shadow sees, on the DOM and the tape (#182, handoff "what the shadow sees on the DOM
// and the tape"): pure, so it is unit-tested without a page. From `GET /api/shadow`'s day, the
// flow stream's added/pulled flags and the server's clock, it builds
// - the Shadow lane's marks (a glyph and a few words each), with how long each lingers and fades,
//   and their placement on the ladder's rows (one mark per row, the nearest free row at most 2
//   rows away, "+N" beyond);
// - the event strip's entries ("Shadow saw · last 20"), newest first;
// - the tapes' marks: ▣ on the prints of an absorption, the ↺ delta turn line between prints.
//
// Only what the detector supplies today: a defended level with its tests and score, the flow
// signs it reports at that level (absorption, DOM refill, delta turning), the shadow trade's
// prices and events, "Breakout confirmed / No breakout" after the fact, and the monitor's own
// pulled/added flags. No detection happens in the browser (ADR 0008): the words are the
// detector's, shortened.
import type { ShadowDay, ShadowSign, ShadowSignalData, ShadowTradeData } from "../schema";
import type { Flag } from "./flow";
import { price } from "./journal";
import type { Print } from "./prints";
import { formatR, isSweep, levelPrice, STATUS_WORD, sweepGlyph } from "./shadow";
import { clock } from "./time";

// --- timing ------------------------------------------------------------------------------------

/** How long a mark stays at full strength, then how long it fades (ms, the server's clock). */
export interface Timing {
  linger: number;
  fade: number;
}

/** A defended level fades over 5 s once it is no longer new or entered. */
export const LEVEL_TIMING: Timing = { linger: 0, fade: 5_000 };
/** A flow sign (absorbed, DOM refill, delta turned): 10 s, then a 5 s fade. */
export const SIGN_TIMING: Timing = { linger: 10_000, fade: 5_000 };
/** A shadow trade's event (entered, an exit, breakout confirmed or not): 8 s + 4 s. */
export const TRADE_TIMING: Timing = { linger: 8_000, fade: 4_000 };
/** The monitor's pulled/added flags in the lane: 3 s + 2 s (1 s in the price cell before #182). */
export const BOOK_TIMING: Timing = { linger: 3_000, fade: 2_000 };
/** How long the lane keeps a flag: the flow store keeps them this long. */
export const LANE_FLAG_MS = BOOK_TIMING.linger + BOOK_TIMING.fade;
/** A fading mark ends at this opacity, then disappears. */
export const FADE_FLOOR = 0.15;
/** Under reduced motion a mark drops to this opacity in one step instead of fading. */
export const REDUCED_OPACITY = 0.5;
/** A detection first read more than this long after its time (a reload, a late read) is not
 * shown in the lane: it is history, and lives in the strip. */
export const FRESH_MS = 60_000;
/** The strip keeps this many detections. */
export const STRIP_MAX = 20;
/** At most one announcement for screen readers per this many ms. */
export const ANNOUNCE_MS = 5_000;

/** A mark's opacity at `now`: 1 while it lingers, then linearly to `FADE_FLOOR` over its fade
 * (in one step to 0.5 under reduced motion), then 0: gone. `start` null: it stays (a live level,
 * the trade's prices). */
export function opacityAt(start: number | null, timing: Timing, now: number, reduced = false): number {
  if (start === null) return 1;
  const elapsed = now - start;
  if (elapsed < timing.linger) return 1;
  if (elapsed >= timing.linger + timing.fade) return 0;
  if (reduced) return REDUCED_OPACITY;
  const share = (elapsed - timing.linger) / timing.fade;
  return 1 - share * (1 - FADE_FLOOR);
}

// --- what the page has seen --------------------------------------------------------------------

/** When the page first read each detection, and when each level stopped being live (ms, the
 * server's clock: `ShadowDay.as_of`). The lane's marks linger from these moments. */
export interface Seen {
  first: ReadonlyMap<string, number>;
  ended: ReadonlyMap<string, number>;
}

export const NO_SEEN: Seen = { first: new Map(), ended: new Map() };

const ms = (iso: string) => Date.parse(iso);
const LIVE = new Set(["new", "entered"]);

export const isLive = (s: ShadowSignalData) => LIVE.has(s.status);

/** The ids of the lane's timed detections, with their time. */
function timedEvents(day: ShadowDay): [string, number][] {
  const out: [string, number][] = [];
  for (const s of day.signals) for (const sign of s.signs) out.push([signId(s, sign), ms(s.time)]);
  for (const t of day.trades) {
    out.push([`${t.id}:entry`, ms(t.entry_time)]);
    t.exits.forEach((e, i) => {
      out.push([`${t.id}:exit:${i}`, ms(e.time)]);
      if (breakoutWord(e.note)) out.push([`${t.id}:breakout:${i}`, ms(e.time)]);
    });
  }
  return out;
}

/** `prev` with this read's detections: a new one lingers from this read (`as_of`), unless its
 * time is long before it (`FRESH_MS`: the page was reloaded), when it starts at its own time and
 * so is already gone. A level that ends starts fading at the read that shows it ended; one first
 * seen ended is not shown. */
export function track(prev: Seen, day: ShadowDay | null): Seen {
  if (!day) return prev;
  const read = ms(day.as_of);
  const first = new Map(prev.first);
  const ended = new Map(prev.ended);
  const startOf = (at: number) => (read - at > FRESH_MS ? at : read);
  for (const [id, at] of timedEvents(day)) if (!first.has(id)) first.set(id, startOf(at));
  for (const s of day.signals) {
    const id = levelId(s);
    const known = first.has(id);
    if (!known) first.set(id, startOf(ms(s.time)));
    if (!isLive(s) && !ended.has(id)) ended.set(id, known ? read : ms(s.time) - LEVEL_TIMING.fade);
  }
  return { first, ended };
}

// --- the lane's marks --------------------------------------------------------------------------

export type LaneKind = "level" | "trigger" | "stop" | "target" | "trade" | "sign" | "live" | "book";

/** Which mark takes a contested row (handoff "One mark per lane row"): the level's label, the
 * trade's prices, trade events, flow signs, the detector's per-second marks (#201:
 * `shadowLive.ts`), then the book's flags. */
const RANK: Record<LaneKind, number> = { level: 0, trigger: 1, stop: 1, target: 1, trade: 2, sign: 3, live: 4, book: 5 };

export interface LaneMark {
  id: string;
  kind: LaneKind;
  /** The exact price; the row is the ladder's for it. */
  price: number;
  glyph: string;
  /** The words after the glyph, as the lane shows them. */
  text: string;
  /** What a screen reader hears, with the exact price. */
  label: string;
  /** 1 at full strength, down to `FADE_FLOOR` as it fades. */
  opacity: number;
  /** A defended level's tolerance (level ± touch_pct), shaded with ┃ on the lane. */
  zone?: { low: number; high: number };
  /** A breakout area's rows (#201), marked ┊ on the lane. */
  area?: { low: number; high: number };
}

export const levelId = (s: ShadowSignalData) => `${s.id}:level`;
const signId = (s: ShadowSignalData, sign: ShadowSign) => `${s.id}:sign:${sign.name}`;

/** Glyphs and titles of the flow signs. */
const SIGN: Record<ShadowSign["name"], { glyph: string; title: string }> = {
  absorption: { glyph: "▣", title: "Absorbed" },
  "dom refill": { glyph: "◆", title: "DOM refill" },
  "delta turning": { glyph: "↺", title: "Delta turned" },
};

/** "S 46,344 · 2 tests · 80 · new"; a sweep reclaim's (#204) "⤴ sweep 46,179 · 10.7 bp · 50 · new". */
export function levelText(s: ShadowSignalData): string {
  if (isSweep(s)) {
    const beyond = s.sweep ? ` · ${s.sweep.beyond_bp.toFixed(1)} bp` : "";
    return `${sweepGlyph(s)} sweep ${levelPrice(s.level)}${beyond} · ${Math.round(s.score)} · ${STATUS_WORD[s.status]}`;
  }
  const letter = s.kind === "support" ? "S" : "R";
  return `${letter} ${levelPrice(s.level)} · ${s.tests} test${s.tests === 1 ? "" : "s"} · ${Math.round(s.score)} · ${STATUS_WORD[s.status]}`;
}

/** A level's tolerance: `level × touch_pct / 100`, as the detector's. */
export function tolerance(level: number, touchPct: number): number {
  return (level * touchPct) / 100;
}

const AMOUNT = "([\\d.,]+[kM]?)";

/** The lane's short form of a flow sign, from the detector's own words: "1.21M sold in · 540k
 * absorbed", "refill 182k→64k→171k", "delta turned · buyers +41k". The detector's text as it
 * wrote it when it does not read as expected. */
export function signShort(sign: ShadowSign): string {
  const text = sign.text;
  if (sign.name === "absorption") {
    const m = new RegExp(`${AMOUNT} USD (sold|bought) into .*?, ${AMOUNT} absorbed`).exec(text);
    if (m) return `${m[1]} ${m[2]} in · ${m[3]} absorbed`;
  } else if (sign.name === "dom refill") {
    const m = new RegExp(`(?:bids|asks) at [\\d,.]+ (${AMOUNT}(?: -> ${AMOUNT})*) USD`).exec(text);
    if (m?.[1]) return `refill ${m[1].replace(/ -> /g, "→")}`;
  } else {
    const m = new RegExp(`then (buyers|sellers) ${AMOUNT} USD`).exec(text);
    if (m) return `delta turned · ${m[1]} +${m[2]}`;
  }
  return signWords(sign);
}

/** The detector's words without their "absorption: " head, arrows as →. */
export function signWords(sign: ShadowSign): string {
  return sign.text.replace(/^[a-zA-Z ]+:\s*/, "").replace(/ -> /g, " → ");
}

/** "breakout confirmed" / "no breakout" when a shadow exit's note reads so (the simulator checks
 * the breakout at the partial, after the fact; a sweep's ladder at step 4, after "exit 4 at …; "). */
export function breakoutWord(note: string | null): "confirmed" | "none" | null {
  if (!note) return null;
  if (/(^|; )breakout confirmed/.test(note)) return "confirmed";
  if (/(^|; )no breakout/.test(note)) return "none";
  return null;
}

const arrow = (side: "buy" | "sell") => (side === "buy" ? "▲" : "▼");
const exitArrow = (t: ShadowTradeData) => (t.side === "buy" ? "▼" : "▲");

/** Every mark the lane shows at `now`, faded ones included, gone ones not. `flags`: the flow
 * store's pulled/added flags (they move from the price cell to the lane). */
export function laneMarks(
  day: ShadowDay | null,
  seen: Seen,
  flags: readonly Flag[],
  now: number,
  reduced = false,
): LaneMark[] {
  const out: LaneMark[] = [];
  const push = (mark: Omit<LaneMark, "opacity">, start: number | null, timing: Timing) => {
    const opacity = opacityAt(start, timing, now, reduced);
    if (opacity > 0) out.push({ ...mark, opacity });
  };
  const startOf = (id: string, fallback: string) => seen.first.get(id) ?? ms(fallback);
  const open = new Map((day?.trades ?? []).filter((t) => t.status === "open").map((t) => [t.id, t]));
  for (const s of day?.signals ?? []) {
    const name = s.kind === "support" ? "Support" : "Resistance";
    const id = levelId(s);
    const tol = tolerance(s.level, day?.touch_pct ?? 0);
    const text = levelText(s);
    const sweep = isSweep(s);
    push(
      {
        id,
        kind: "level",
        price: s.level,
        glyph: sweep ? sweepGlyph(s) : "┃",
        text,
        label: sweep
          ? `Sweep ${s.kind === "support" ? "below" : "above"} ${price(s.level)} reclaimed, score ${Math.round(s.score)}, ${STATUS_WORD[s.status]}`
          : `${name} defended at ${price(s.level)}: ${s.tests} tests, score ${Math.round(s.score)}, ${STATUS_WORD[s.status]}`,
        zone: { low: s.level - tol, high: s.level + tol },
      },
      isLive(s) ? null : (seen.ended.get(id) ?? ms(s.time) - LEVEL_TIMING.fade),
      LEVEL_TIMING,
    );
    // the trade's prices: while the signal waits for its entry, or its shadow trade is open
    const trade = open.get(s.id);
    const prices =
      s.status === "new"
        ? { trigger: s.trigger, stop: s.stop, target: s.target }
        : trade
          ? { trigger: null, stop: trade.stop, target: trade.target }
          : null;
    if (prices) {
      if (prices.trigger !== null) {
        push(
          { id: `${s.id}:trigger`, kind: "trigger", price: prices.trigger, glyph: arrow(s.side), text: `trigger ${price(prices.trigger)}`, label: `Shadow entry trigger at ${price(prices.trigger)}` },
          null,
          LEVEL_TIMING,
        );
      }
      if (prices.stop !== null) {
        push(
          { id: `${s.id}:stop`, kind: "stop", price: prices.stop, glyph: "✕", text: `stop ${price(prices.stop)}`, label: `Shadow stop at ${price(prices.stop)}` },
          null,
          LEVEL_TIMING,
        );
      }
      if (prices.target !== null) {
        push(
          { id: `${s.id}:target`, kind: "target", price: prices.target, glyph: "◎", text: `target ${levelPrice(prices.target)}`, label: `Shadow target at ${price(prices.target)}` },
          null,
          LEVEL_TIMING,
        );
      }
    }
    for (const sign of s.signs) {
      const sid = signId(s, sign);
      push(
        {
          id: sid,
          kind: "sign",
          price: s.level,
          glyph: SIGN[sign.name].glyph,
          text: signShort(sign),
          label: `${SIGN[sign.name].title}: ${signWords(sign)}, at ${price(s.level)}`,
        },
        startOf(sid, s.time),
        SIGN_TIMING,
      );
    }
  }
  for (const t of day?.trades ?? []) {
    const eid = `${t.id}:entry`;
    push(
      { id: eid, kind: "trade", price: t.entry, glyph: arrow(t.side), text: `entered ${price(t.entry)}`, label: `Shadow entry at ${price(t.entry)}, not an order` },
      startOf(eid, t.entry_time),
      TRADE_TIMING,
    );
    t.exits.forEach((e, i) => {
      const xid = `${t.id}:exit:${i}`;
      push(
        { id: xid, kind: "trade", price: e.price, glyph: exitArrow(t), text: `${e.label} ${price(e.price)} · ${formatR(e.r)}`, label: `Shadow ${e.label} at ${price(e.price)}, ${formatR(e.r)}` },
        startOf(xid, e.time),
        TRADE_TIMING,
      );
      const word = breakoutWord(e.note);
      if (word) {
        const bid = `${t.id}:breakout:${i}`;
        const text = word === "confirmed" ? "breakout confirmed" : "no breakout";
        push(
          { id: bid, kind: "trade", price: e.price, glyph: word === "confirmed" ? "⇡" : "⇥", text, label: `${text === "no breakout" ? "No breakout" : "Breakout confirmed"} at ${price(e.price)}` },
          startOf(bid, e.time),
          TRADE_TIMING,
        );
      }
    });
  }
  for (const f of flags) {
    push(
      { id: `book:${f.side}:${f.price}:${f.at}:${f.kind}`, kind: "book", price: f.price, glyph: "⚑", text: f.kind, label: `Liquidity ${f.kind}: 5 BTC or more at ${price(f.price)}` },
      f.at,
      BOOK_TIMING,
    );
  }
  return out;
}

// --- placing them on the ladder ----------------------------------------------------------------

export interface LaneCell {
  mark: LaneMark;
  /** Marks that found no free row within 2 rows of this one: "+N". */
  extra: number;
  /** True when the mark sits on another row than its price's (its label keeps the price). */
  moved: boolean;
}

export interface Lane {
  /** By the row's price. */
  cells: Map<number, LaneCell>;
  /** The rows of a level's tolerance (┃ and the 12 % tint), with the level's opacity. */
  zone: Map<number, number>;
  /** The rows of a breakout area (┊, #201), with the area's opacity. */
  area: Map<number, number>;
}

/** The order rows are tried in: the mark's own, then one away, then two. */
const NEAR = [0, -1, 1, -2, 2];

/** One mark per row: by precedence (`RANK`), a mark takes its row, else the nearest free one at
 * most 2 rows away, else adds "+1" to its row. `prices`: the ladder's rows, top to bottom;
 * `rowOf`: the row a price falls in. A mark off the ladder is not placed. */
export function placeLane(marks: readonly LaneMark[], prices: readonly number[], rowOf: (price: number) => number): Lane {
  const index = new Map(prices.map((p, i) => [p, i]));
  const cells = new Map<number, LaneCell>();
  const zone = new Map<number, number>();
  const area = new Map<number, number>();
  const sorted = [...marks].sort((a, b) => RANK[a.kind] - RANK[b.kind]);
  for (const mark of sorted) {
    const own = rowOf(mark.price);
    const at = index.get(own);
    if (at === undefined) continue;
    const free = NEAR.map((d) => prices[at + d]).find((p) => p !== undefined && !cells.has(p));
    if (free === undefined) {
      const cell = cells.get(own);
      if (cell) cells.set(own, { ...cell, extra: cell.extra + 1 });
    } else {
      cells.set(free, { mark, extra: 0, moved: free !== own });
    }
  }
  const shade = (into: Map<number, number>, span: { low: number; high: number }, opacity: number) => {
    const low = rowOf(span.low);
    const high = rowOf(span.high);
    for (const p of prices) if (p >= low && p <= high) into.set(p, Math.max(into.get(p) ?? 0, opacity));
  };
  for (const mark of marks) {
    if (mark.zone) shade(zone, mark.zone, mark.opacity);
    if (mark.area) shade(area, mark.area, mark.opacity);
  }
  return { cells, zone, area };
}

/** Where a price is against the ladder: "above" or "below" it, or null when one of its rows. */
export function offLadder(value: number, prices: readonly number[], rowOf: (price: number) => number): "above" | "below" | null {
  const top = prices[0];
  const bottom = prices[prices.length - 1];
  if (top === undefined || bottom === undefined) return null;
  const row = rowOf(value);
  if (row > top) return "above";
  if (row < bottom) return "below";
  return null;
}

// --- the event strip ---------------------------------------------------------------------------

export interface StripEntry {
  /** Stable: the strip keeps focus and the selection by it. */
  id: string;
  /** The detection's time (UTC, ISO). */
  time: string;
  glyph: string;
  title: string;
  price: number;
  /** The evidence line, in the detector's words. */
  evidence: string;
  /** Defended levels and shadow entries are announced to screen readers. */
  announce: boolean;
}

/** "open −1.5 %": the level's names with a real minus. */
const names = (s: ShadowSignalData) => s.level_names.map((n) => n.replace(/-(?=\d)/g, "−"));

function sweepEntry(s: ShadowSignalData): StripEntry {
  const below = s.kind === "support";
  const sw = s.sweep;
  const evidence = [
    ...names(s),
    sw ? `swept ${sw.beyond_bp.toFixed(1)} bp ${below ? "below" : "above"} at ${clock(sw.sweep_start)} to ${price(s.extreme)}` : null,
    sw ? `reclaimed ${sw.after === 0 ? "by the same candle" : `${sw.after} candle${sw.after === 1 ? "" : "s"} later`}, close at ${Math.round(sw.close_fraction * 100)} % of its range` : null,
    sw ? `${below ? "buys" : "sells"} ${compact(sw.ours)} vs ${below ? "sells" : "buys"} ${compact(sw.theirs)}` : null,
    `score ${Math.round(s.score)}`,
    STATUS_WORD[s.status],
    s.why ? `why: ${s.why}` : null,
    s.trigger !== null ? `trigger ${price(s.trigger)}` : null,
    s.stop !== null ? `stop ${price(s.stop)}` : null,
  ].filter(Boolean);
  const verb = isLive(s) ? "reclaimed" : s.status;
  return { id: levelId(s), time: s.time, glyph: sweepGlyph(s), title: `Sweep ${below ? "below" : "above"} ${verb}`, price: s.level, evidence: evidence.join(" · "), announce: isLive(s) };
}

/** "1.86M", "540k": the detector's own short form of a USD amount. */
function compact(usd: number): string {
  if (Math.abs(usd) >= 1_000_000) return `${(usd / 1_000_000).toFixed(2)}M`;
  if (Math.abs(usd) >= 1_000) return `${Math.round(usd / 1_000)}k`;
  return `${Math.round(usd)}`;
}

function levelEntry(s: ShadowSignalData): StripEntry {
  if (isSweep(s)) return sweepEntry(s);
  const name = s.kind === "support" ? "Support" : "Resistance";
  const verb = isLive(s) ? "defended" : s.status;
  const tests = `${s.tests} rejected test${s.tests === 1 ? "" : "s"}${s.test_times.length ? ` (${s.test_times.map(clock).join(", ")})` : ""}`;
  const evidence = [
    ...names(s),
    tests,
    `score ${Math.round(s.score)}`,
    STATUS_WORD[s.status],
    s.why ? `why: ${s.why}` : null,
    s.trigger !== null ? `trigger ${price(s.trigger)}` : null,
    s.stop !== null ? `stop ${price(s.stop)}` : null,
  ].filter(Boolean);
  return { id: levelId(s), time: s.time, glyph: "┃", title: `${name} ${verb}`, price: s.level, evidence: evidence.join(" · "), announce: isLive(s) };
}

/** The strip's entries: one per mark (a signal with three flow signs is four entries, its level
 * read first), newest first, at most `STRIP_MAX`. Built from the whole day, so a reload
 * rebuilds it. The book's flags are not in it: there are too many. */
export function stripEntries(day: ShadowDay | null, max = STRIP_MAX): StripEntry[] {
  if (!day) return [];
  const all: { entry: StripEntry; at: number; order: number }[] = [];
  for (const s of day.signals) {
    all.push({ entry: levelEntry(s), at: ms(s.time), order: 0 });
    s.signs.forEach((sign, i) => {
      all.push({
        entry: { id: signId(s, sign), time: s.time, glyph: SIGN[sign.name].glyph, title: SIGN[sign.name].title, price: s.level, evidence: signWords(sign), announce: false },
        at: ms(s.time),
        order: 1 + i,
      });
    });
  }
  for (const t of day.trades) {
    all.push({
      entry: {
        id: `${t.id}:entry`,
        time: t.entry_time,
        glyph: arrow(t.side),
        title: "Shadow entry",
        price: t.entry,
        evidence: `${t.side === "buy" ? "buy" : "sell"} ${t.amount_usd.toLocaleString("en-US", { maximumFractionDigits: 0 })} USD at ${price(t.entry)} · stop ${price(t.initial_stop)} · score ${Math.round(t.score)} · not an order`,
        announce: true,
      },
      at: ms(t.entry_time),
      order: 0,
    });
    t.exits.forEach((e, i) => {
      const word = breakoutWord(e.note);
      if (word) {
        all.push({
          entry: { id: `${t.id}:breakout:${i}`, time: e.time, glyph: word === "confirmed" ? "⇡" : "⇥", title: word === "confirmed" ? "Breakout confirmed" : "No breakout", price: e.price, evidence: e.note ?? "", announce: false },
          at: ms(e.time),
          order: 0,
        });
      }
      const last = i === t.exits.length - 1 && t.status === "closed";
      const result = last && t.result_r !== null ? ` · result ${formatR(t.result_r)}` : "";
      all.push({
        entry: {
          id: `${t.id}:exit:${i}`,
          time: e.time,
          glyph: exitArrow(t),
          title: last ? `Shadow exit ${formatR(e.r)}` : `Shadow ${e.label} ${formatR(e.r)}`,
          price: e.price,
          evidence: `${e.label} ${Math.round(e.fraction * 100)} % at ${price(e.price)}${result} · not an order`,
          announce: false,
        },
        at: ms(e.time),
        order: 1,
      });
    });
  }
  return all
    .sort((a, b) => b.at - a.at || a.order - b.order)
    .slice(0, max)
    .map((x) => x.entry);
}

/** The ids that came in while the DOM was paused: those not in `known` (the strip at the pause). */
export function queuedWhilePaused(entries: readonly StripEntry[], known: ReadonlySet<string> | null): Set<string> {
  if (!known) return new Set();
  return new Set(entries.filter((e) => !known.has(e.id)).map((e) => e.id));
}

/** What the polite live region says of an entry: "Shadow: support defended at 46,344, score 80". */
export function announcement(entry: StripEntry): string {
  return `Shadow: ${entry.title.toLowerCase()} at ${levelPrice(entry.price)}`;
}

/** The selection's words over the 30 s chart's band: "Support defended · 46,344 · 14:32:33". */
export function selectionText(entry: StripEntry): string {
  return `${entry.title} · ${levelPrice(entry.price)} · ${clock(entry.time)}`;
}

// --- the tapes ---------------------------------------------------------------------------------

export interface TapeShadow {
  /** An absorption's prints: from its rejection candle's start to its end, within the level's
   * tolerance, on the aggressor side into the level (sells into a support); #201: also a live
   * absorption's, over its window. */
  absorbed: { id: string; from: number; to: number; low: number; high: number; side: "buy" | "sell" }[];
  /** An iceberg's prints (#201): at its price, from its first hit to its last refill, on the
   * side that hit it (sells into the bids). */
  icebergs?: { id: string; from: number; to: number; price: number; side: "buy" | "sell" }[];
  /** A delta turn: a line between the prints at the rejection's end − `delta_turn_seconds`. */
  turns: { id: string; at: number; text: string }[];
}

export const NO_TAPE_SHADOW: TapeShadow = { absorbed: [], turns: [] };

export function tapeShadow(day: ShadowDay | null): TapeShadow {
  if (!day) return NO_TAPE_SHADOW;
  const out: TapeShadow = { absorbed: [], turns: [] };
  for (const s of day.signals) {
    const tol = tolerance(s.level, day.touch_pct);
    for (const sign of s.signs) {
      if (sign.name === "absorption") {
        out.absorbed.push({
          id: s.id,
          from: ms(s.rejection_start),
          to: ms(s.time),
          low: s.level - tol,
          high: s.level + tol,
          side: s.kind === "support" ? "sell" : "buy",
        });
      } else if (sign.name === "delta turning") {
        const at = ms(s.time) - day.delta_turn_seconds * 1000;
        out.turns.push({ id: `${s.id}:turn`, at, text: `↺ Delta turned at ${clock(new Date(at))}: ${signWords(sign)}` });
      }
    }
  }
  return out;
}

/** True when a print is part of an absorption the shadow saw (▣ in the tape's S column). */
export function isAbsorbed(print: Print, tape: TapeShadow): boolean {
  const lo = Math.min(print.first, print.last);
  const hi = Math.max(print.first, print.last);
  return tape.absorbed.some((a) => print.side === a.side && print.at >= a.from && print.at < a.to && hi >= a.low && lo <= a.high);
}

/** True when a print hit an iceberg the shadow saw (◇ in the tape's S column, #201). */
export function isIceberg(print: Print, tape: TapeShadow): boolean {
  const lo = Math.min(print.first, print.last);
  const hi = Math.max(print.first, print.last);
  return (tape.icebergs ?? []).some((i) => print.side === i.side && print.at >= i.from && print.at < i.to && hi >= i.price && lo <= i.price);
}

export type TapeItem = { kind: "print"; print: Print } | { kind: "turn"; id: string; text: string };

/** The tape's rows, newest first, with each delta turn's line between the prints it falls
 * between; a turn older than every row shown is not drawn (it scrolled away). */
export function withTurns(rows: readonly Print[], tape: TapeShadow): TapeItem[] {
  const turns = [...tape.turns].sort((a, b) => b.at - a.at);
  const out: TapeItem[] = [];
  let next = 0;
  for (const print of rows) {
    while (next < turns.length && (turns[next]?.at ?? 0) >= print.at) {
      const t = turns[next];
      if (t) out.push({ kind: "turn", id: t.id, text: t.text });
      next += 1;
    }
    out.push({ kind: "print", print });
  }
  return out;
}
