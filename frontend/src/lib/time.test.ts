// #114: every time on the screen in BRT (UTC−3); the wire and the stored files stay UTC.
import { TickMarkType } from "lightweight-charts";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { toTime } from "./messages";
import { formatTime } from "./tape";
import {
  BOOKS_RESET,
  bothZones,
  clock,
  crosshairTime,
  DISPLAY_ZONE,
  tickMark,
  utcExact,
  WEEK_RESET,
  sinceLabel,
  ZONE_LABEL,
} from "./time";

const CANDLE = Date.UTC(2026, 11, 18, 0, 0) / 1000; // 2026-12-18T00:00:00Z

describe("#114 times in BRT", () => {
  it("the display zone is one constant: America/Sao_Paulo, shown as BRT", () => {
    expect(DISPLAY_ZONE).toBe("America/Sao_Paulo");
    expect(ZONE_LABEL).toBe("BRT");
  });

  it("Scenario: a trade in BRT", () => {
    // Given a trade at 2026-12-18T13:05:07.250Z
    const time = "2026-12-18T13:05:07.250Z";
    // Then the tape shows 10:05:07.250 under "Time BRT" (the header: e2e/flow.spec.ts)
    expect(formatTime(time)).toBe("10:05:07.250");
    // and the exact UTC time is in its tooltip
    expect(utcExact(time)).toBe("2026-12-18 13:05:07.250 UTC");
  });

  it("Scenario: the chart axis in BRT", () => {
    // Given a 5-minute candle opening at 2026-12-18T00:00:00Z
    // Then the time axis and crosshair show 17/12 21:00
    expect(tickMark(CANDLE, TickMarkType.DayOfMonth)).toBe("17/12 21:00");
    expect(crosshairTime(false)(CANDLE)).toBe("17/12 21:00 BRT");
    // the 30 s chart's crosshair has seconds; the axis' times are BRT too
    expect(crosshairTime(true)(CANDLE + 30)).toBe("17/12 21:00:30 BRT");
    expect(tickMark(CANDLE + 300, TickMarkType.Time)).toBe("21:05");
    expect(tickMark(CANDLE + 330, TickMarkType.TimeWithSeconds)).toBe("21:05:30");
    // the chart's data are not shifted: the candle is still at its UTC second
    expect(toTime("2026-12-18T00:00:00.000Z")).toBe(CANDLE);
  });

  it("Scenario: UTC rules shown in both", () => {
    // Then the books reset reads "21:00 BRT (00:00 UTC)"
    expect(BOOKS_RESET).toBe("21:00 BRT (00:00 UTC)");
    expect(`0DTE expiry ${bothZones("2026-12-19T08:00:00.000Z")}`).toBe("0DTE expiry 05:00 BRT (08:00 UTC)");
    expect(WEEK_RESET).toBe("Sunday 21:00 BRT (Monday 00:00 UTC)");
    // the aggression card's day delta (#113): since the UTC day's start, or a later start
    expect(`Since ${sinceLabel("2026-12-18T00:00:00.000Z")}`).toBe("Since 21:00 BRT (00:00 UTC)");
    expect(`Since ${sinceLabel(null)}`).toBe("Since 21:00 BRT (00:00 UTC)");
    expect(`Since ${sinceLabel("2026-12-18T14:02:00.000Z")}`).toBe("Since 11:02 BRT");
  });

  it("Scenario: nothing stored changes", () => {
    // Then every WebSocket message and stored file still carries UTC times: the page converts
    // only for display, and reads the message's UTC time as it is (the server's side:
    // tests/test_monitor.py::test_nothing_stored_changes_every_time_on_the_wire_stays_utc).
    const message = { ts: "2026-12-18T13:05:07.250Z" };
    expect(clock(message.ts)).toBe("10:05:07");
    expect(message.ts).toBe("2026-12-18T13:05:07.250Z");
    expect(toTime(message.ts)).toBe(Date.UTC(2026, 11, 18, 13, 5, 7) / 1000);
  });
});

// Node's own environment (the browser's types have no `process`): setting TZ changes the zone
// Node's Date uses from then on.
const env = (globalThis as unknown as { process: { env: Record<string, string | undefined> } }).process.env;

describe("#114 the device's zone never matters", () => {
  const before = env.TZ;
  beforeAll(() => {
    env.TZ = "Asia/Tokyo";
  });
  afterAll(() => {
    if (before === undefined) delete env.TZ;
    else env.TZ = before;
  });

  it("with the device in Tokyo (UTC+9), the page still shows BRT", () => {
    // The device's zone did change: a local clock would read 22:05 in Tokyo.
    expect(new Date("2026-12-18T13:05:07.250Z").getHours()).toBe(22);
    expect(formatTime("2026-12-18T13:05:07.250Z")).toBe("10:05:07.250");
    expect(tickMark(CANDLE, TickMarkType.DayOfMonth)).toBe("17/12 21:00");
    expect(crosshairTime(false)(CANDLE)).toBe("17/12 21:00 BRT");
    expect(bothZones("2026-12-19T08:00:00.000Z")).toBe("05:00 BRT (08:00 UTC)");
  });
});
