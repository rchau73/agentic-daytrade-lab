import { describe, expect, it } from "vitest";
import type { FreshnessMessage } from "../schema";
import { freshness } from "./fixtures";
import type { Freshness, Link } from "./market";
import { formatAge, streamView } from "./status";

const OPEN: Link = { state: "open", attempt: 0, retryAt: null, lostAt: null, refused: null };

function fresh(over: Parameters<typeof freshness>[0] = {}, ts?: string, receivedAt = 0): Freshness {
  const m = freshness(over, ts) as FreshnessMessage;
  return { data: m.data, ts: m.ts, receivedAt };
}

describe("Scenario: the stream drops", () => {
  it("live: no banner, every age within its C10 limit", () => {
    const view = streamView(OPEN, fresh(), 0);
    expect(view.state).toBe("live");
    expect(view.banner).toBeNull();
    expect(view.chips.map((c) => c.symbol)).toEqual(["✓", "✓", "✓"]);
  });

  it("the server loses Deribit: the page shows the data's age and that it reconnects", () => {
    const lost = fresh(
      { stream: "reconnecting", since: "2026-12-18T14:36:22.000Z", candles_30s: 40 },
      "2026-12-18T14:36:32.000Z",
      1000,
    );
    const view = streamView(OPEN, lost, 1000);
    expect(view.state).toBe("lost");
    expect(view.lostFor).toBe(10);
    expect(view.banner).toContain("Stream lost 10 s ago");
    expect(view.banner).toContain("Showing the data from 11:36:22 BRT, greyed");
    expect(view.banner).toContain("C10");
    expect(view.chips[0]).toMatchObject({ feed: "candles_30s", symbol: "!", state: "warn" });
    // 6 s later with no new message: the ages keep growing on this page's own clock
    const later = streamView(OPEN, lost, 7000);
    expect(later.lostFor).toBe(16);
    expect(later.chips[0]).toMatchObject({ age: 46, symbol: "×", state: "stale" });
  });

  it("the page loses the server: attempt and next retry, then live again", () => {
    const link: Link = { state: "lost", attempt: 3, retryAt: 42_000, lostAt: 0, refused: null };
    const view = streamView(link, fresh({}, "2026-12-18T14:36:22.000Z", 0), 38_000);
    expect(view.banner).toBe(
      "Stream lost 38 s ago. Showing the data from 11:36:22 BRT, greyed. " +
        "Reconnecting (attempt 3, next in 4 s). The bot takes no entries on stale data (C10).",
    );
    expect(streamView(OPEN, fresh(), 39_000).banner).toBeNull();
  });

  it("an unknown schema version shows the stream as lost", () => {
    const link: Link = { ...OPEN, state: "lost", refused: "schema version 2" };
    const view = streamView(link, null, 0);
    expect(view.state).toBe("lost");
    expect(view.banner).toContain("schema version 2");
  });
});

it("formats ages", () => {
  expect(formatAge(null)).toBe("never");
  expect(formatAge(0.42)).toBe("0.4 s");
  expect(formatAge(38.2)).toBe("38 s");
  expect(formatAge(600)).toBe("10 min");
});
