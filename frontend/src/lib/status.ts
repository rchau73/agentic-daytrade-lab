// What the page says about the stream and the data's age (handoff "States": Live, Stream lost).
// Ages come from the server's `freshness` (ADR 0008: never from this device's wall clock, which
// on a phone can be minutes off); between messages they grow by the time elapsed on this page's
// monotonic clock, so a page cut off from the server still shows the age growing.
import type { FlowFeed } from "../schema";
import type { Freshness, Link } from "./market";
import { clock, utcExact, ZONE_LABEL } from "./time";

/** C10's limits (src/agentic_daytrade_lab/trading/constitution.py, max_data_age), seconds. */
export const LIMITS = { candles_30s: 45, walls: 120, flow: 1 } as const;
export type Feed = keyof typeof LIMITS;

export type ChipState = "ok" | "warn" | "stale";

export interface Chip {
  feed: Feed;
  label: string;
  age: number | null;
  state: ChipState;
  symbol: "✓" | "!" | "×";
}

export interface StreamView {
  state: "connecting" | "live" | "lost" | "closed";
  /** Seconds since the stream was lost, when it is. */
  lostFor: number | null;
  /** The banner's text, or null when live. */
  banner: string | null;
  chips: Chip[];
  /** Which Deribit channels feed the tapes and the DOM (#102): "flow: raw" or "flow: 100 ms";
   * null when the server says nothing (no flow stream, or an older server). */
  flowFeed: string | null;
  /** The server's clock at its last `freshness`, "10:05:07 BRT", and the exact UTC time for the
   * tooltip (#114); null before the first one. Never this device's clock. */
  asOf: { text: string; utc: string } | null;
}

export function flowFeedLabel(feed: FlowFeed | null | undefined): string | null {
  if (feed === "raw") return "flow: raw";
  if (feed === "100ms") return "flow: 100 ms";
  return null;
}

const LABELS: Record<Feed, string> = { candles_30s: "Candles", walls: "Walls", flow: "Flow" };

export function streamView(link: Link, fresh: Freshness | null, now: number): StreamView {
  const elapsed = fresh ? Math.max(0, (now - fresh.receivedAt) / 1000) : 0;
  const serverLost = fresh !== null && fresh.data.stream !== "live";
  const lost = link.state === "lost" || serverLost;
  const chips = (Object.keys(LIMITS) as Feed[]).map((feed) => {
    const base = fresh?.data[feed] ?? null;
    const age = base === null ? null : base + elapsed;
    return chip(feed, age, lost);
  });
  const flowFeed = flowFeedLabel(fresh?.data.flow_feed);
  const asOf = fresh ? { text: `${clock(fresh.ts)} ${ZONE_LABEL}`, utc: utcExact(fresh.ts) } : null;

  if (link.refused) {
    return {
      state: "lost",
      lostFor: null,
      banner: `Stream refused: the server sends ${link.refused}, this page reads version 1. Reload the page.`,
      chips,
      flowFeed,
      asOf,
    };
  }
  if (link.state === "lost") {
    const lostFor = link.lostAt === null ? 0 : (now - link.lostAt) / 1000;
    const next = link.retryAt === null ? 0 : Math.max(0, Math.ceil((link.retryAt - now) / 1000));
    const from = fresh ? ` Showing the data from ${clock(fresh.ts)} ${ZONE_LABEL}, greyed.` : "";
    return {
      state: "lost",
      lostFor,
      banner:
        `Stream lost ${Math.round(lostFor)} s ago.${from} ` +
        `Reconnecting (attempt ${link.attempt}, next in ${next} s). ` +
        "The bot takes no entries on stale data (C10).",
      chips,
      flowFeed,
      asOf,
    };
  }
  if (fresh && serverLost) {
    const lostFor = (Date.parse(fresh.ts) - Date.parse(fresh.data.since)) / 1000 + elapsed;
    const closed = fresh.data.stream === "closed";
    return {
      state: closed ? "closed" : "lost",
      lostFor,
      banner: closed
        ? `Deribit stream closed ${Math.round(lostFor)} s ago: the server stopped it. ` +
          `Showing the data from ${clock(fresh.data.since)} ${ZONE_LABEL}, greyed. Restart the monitor.`
        : `Stream lost ${Math.round(lostFor)} s ago. Showing the data from ` +
          `${clock(fresh.data.since)} ${ZONE_LABEL}, greyed. The server is reconnecting to Deribit. ` +
          "The bot takes no entries on stale data (C10).",
      chips,
      flowFeed,
      asOf,
    };
  }
  return { state: link.state === "open" ? "live" : "connecting", lostFor: null, banner: null, chips, flowFeed, asOf };
}

function chip(feed: Feed, age: number | null, lost: boolean): Chip {
  const limit = LIMITS[feed];
  const state: ChipState = age === null || age > limit ? "stale" : lost ? "warn" : "ok";
  const symbol = state === "ok" ? "✓" : state === "warn" ? "!" : "×";
  return { feed, label: LABELS[feed], age, state, symbol };
}

/** "12 s", "3 min", "never". */
export function formatAge(age: number | null): string {
  if (age === null) return "never";
  if (age < 10) return `${age.toFixed(1)} s`;
  if (age < 120) return `${Math.round(age)} s`;
  if (age < 7200) return `${Math.round(age / 60)} min`;
  return `${Math.round(age / 3600)} h`;
}
