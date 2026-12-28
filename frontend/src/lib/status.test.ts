import { describe, expect, it } from "vitest";
import type { FreshnessMessage } from "../schema";
import { freshness } from "./fixtures";
import type { Freshness, Link } from "./market";
import { botLinkView, diskView, formatAge, gapView, streamView } from "./status";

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

describe("the disk guard (#240): the data volume's free space on the data-age card", () => {
  it("nothing when the disk is fine or unknown (an older server)", () => {
    expect(streamView(OPEN, fresh(), 0).disk).toBeNull();
    expect(streamView(OPEN, fresh({ disk: { free_gb: 120, total_gb: 460, state: "ok" } }), 0).disk).toBeNull();
    expect(diskView(undefined)).toBeNull();
  });

  it("under 10 GB a warning, under 5 GB what retention will delete", () => {
    const low = streamView(OPEN, fresh({ disk: { free_gb: 8.24, total_gb: 460, state: "low" } }), 0);
    expect(low.disk).toMatchObject({ state: "low", text: "! Disk 8.2 GB free" });
    expect(low.disk?.title).toContain("Under 10 GB free");
    const critical = diskView({ free_gb: 4, total_gb: 460, state: "critical" });
    expect(critical).toMatchObject({ state: "critical", text: "× Disk 4.0 GB free" });
    expect(critical?.title).toContain("deletes the oldest raw flow days");
    expect(critical?.title).toContain("never candles, walls or the journal");
  });

  it("the warning stays while the stream is lost", () => {
    const lost = fresh({ stream: "reconnecting", disk: { free_gb: 3, total_gb: 460, state: "critical" } });
    expect(streamView(OPEN, lost, 0).disk?.state).toBe("critical");
  });
});

it("formats ages", () => {
  expect(formatAge(null)).toBe("never");
  expect(formatAge(0.42)).toBe("0.4 s");
  expect(formatAge(38.2)).toBe("38 s");
  expect(formatAge(600)).toBe("10 min");
});

describe("the candle gap (#294)", () => {
  it("no hole in the last 24 h: no line", () => {
    expect(streamView(OPEN, fresh(), 0).gap).toBeNull();
    expect(gapView(undefined)).toBeNull();
  });

  it("names the newest hole, its length and its times in BRT", () => {
    const gap = { start: "2026-12-25T07:35:00.000Z", end: "2026-12-25T08:00:00.000Z", seconds: 1500 };
    const view = streamView(OPEN, fresh({ candle_gap: gap }), 0).gap;
    expect(view?.text).toBe("! Candle gap 25 min · 25/12 04:35–05:00 BRT");
    expect(view?.title).toContain("never flat fillers");
    expect(view?.title).toContain("2026-12-25 07:35:00.000 UTC");
  });
});

describe("Scenario: the bot loses the exchange (#393)", () => {
  const at = "2026-12-28T19:47:10.000Z"; // 16:47 BRT

  it("connected, or never stamped, or an older server: no line", () => {
    expect(streamView(OPEN, fresh(), 0).bot).toBeNull();
    expect(botLinkView(undefined)).toBeNull();
    expect(botLinkView({ connected_at: at, age_s: 12, connected: true })).toBeNull();
  });

  it("offline: says since when, in BRT, from the server's stamp", () => {
    const view = streamView(OPEN, fresh({ bot_link: { connected_at: at, age_s: 600, connected: false } }), 0).bot;
    expect(view?.text).toBe("! Bot offline since 16:47 BRT");
    expect(view?.title).toContain("28/12 16:47:10 BRT");
    expect(view?.title).toContain("reconciled while down");
    expect(view?.title).toContain("2026-12-28 19:47:10.000 UTC");
  });
});
