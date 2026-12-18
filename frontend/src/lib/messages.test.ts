import { describe, expect, it } from "vitest";
import { candle, freshness, indicator, message, sigma, sigmaMessage, walls, wallsMessage } from "./fixtures";
import { parseMessage, toTime } from "./messages";

describe("parseMessage", () => {
  it("reads a candle, an indicator and the data's age", () => {
    for (const m of [message(candle()), message(indicator()), freshness()]) {
      const parsed = parseMessage(JSON.stringify(m));
      expect(parsed).toEqual({ ok: true, message: m });
    }
  });

  it("refuses a schema version it does not know", () => {
    const parsed = parseMessage(JSON.stringify({ ...message(candle()), v: 2 }));
    expect(parsed).toMatchObject({ ok: false, reason: "version", detail: "schema version 2" });
  });

  it("refuses malformed data", () => {
    expect(parseMessage("not json")).toMatchObject({ ok: false, reason: "malformed" });
    const noClose = { ...message(candle()), data: { ...candle(), close: "1" } };
    expect(parseMessage(JSON.stringify(noClose))).toMatchObject({ ok: false, reason: "malformed" });
    const badTf = { ...message(indicator()), data: { ...indicator(), tf: "2m" } };
    expect(parseMessage(JSON.stringify(badTf))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("reads the walls and the day's σ, and a day with no σ", () => {
    const noWalls = walls({ put: [], call: [], regime: null, flip: null, expiry: null });
    for (const m of [wallsMessage(walls()), wallsMessage(noWalls), sigmaMessage(sigma()), sigmaMessage(null)]) {
      expect(parseMessage(JSON.stringify(m))).toEqual({ ok: true, message: m });
    }
    const badWall = { ...wallsMessage(walls()), data: { ...walls(), put: [{ rank: 1 }] } };
    expect(parseMessage(JSON.stringify(badWall))).toMatchObject({ ok: false, reason: "malformed" });
    const nullWalls = { ...wallsMessage(walls()), data: null };
    expect(parseMessage(JSON.stringify(nullWalls))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("ignores the types later stories add", () => {
    const event = { v: 1, type: "trade_event", asset: "BTC", ts: "x", data: {} };
    expect(parseMessage(JSON.stringify(event))).toMatchObject({ ok: false, reason: "unknown-type" });
  });
});

it("turns an ISO time into chart seconds", () => {
  expect(toTime("2026-12-18T12:00:00.000Z")).toBe(Date.UTC(2026, 11, 18, 12) / 1000);
});
