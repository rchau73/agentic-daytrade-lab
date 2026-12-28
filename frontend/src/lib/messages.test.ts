import { describe, expect, it } from "vitest";
import {
  candle,
  freshness,
  indicator,
  manualOrder,
  manualState,
  message,
  openTrade,
  openTradeMessage,
  ranked,
  sigma,
  sigmaMessage,
  tradeEvent,
  tradeEventMessage,
  walls,
  wallsMessage,
} from "./fixtures";
import { parseMessage, toTime } from "./messages";
import type { MarketMessage, WallsData } from "../schema";

describe("parseMessage", () => {
  it("reads a candle, an indicator and the data's age", () => {
    for (const m of [message(candle()), message(indicator()), freshness()]) {
      const parsed = parseMessage(JSON.stringify(m));
      expect(parsed).toEqual({ ok: true, message: m });
    }
  });

  it("reads the disk's free space (#240), and a freshness without it (an older server)", () => {
    const low = freshness({ disk: { free_gb: 8.2, total_gb: 460, state: "low" } });
    expect(parseMessage(JSON.stringify(low))).toEqual({ ok: true, message: low });
    const older = freshness();
    delete (older.data as { disk?: unknown }).disk;
    expect(parseMessage(JSON.stringify(older))).toMatchObject({ ok: true });
    const bad = freshness({ disk: { free_gb: 8.2, total_gb: 460, state: "full" as "low" } });
    expect(parseMessage(JSON.stringify(bad))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("reads the newest candle gap (#294), and a freshness without it (an older server)", () => {
    const gap = freshness({ candle_gap: { start: "2026-12-25T07:35:00.000Z", end: "2026-12-25T08:00:00.000Z", seconds: 1500 } });
    expect(parseMessage(JSON.stringify(gap))).toEqual({ ok: true, message: gap });
    const older = freshness();
    delete (older.data as { candle_gap?: unknown }).candle_gap;
    expect(parseMessage(JSON.stringify(older))).toMatchObject({ ok: true });
    const bad = freshness({ candle_gap: { start: "x", end: "y", seconds: "long" as unknown as number } });
    expect(parseMessage(JSON.stringify(bad))).toMatchObject({ ok: false, reason: "malformed" });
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

  it("reads the stable walls in shadow (#249), and a row without them", () => {
    const stable = { put: [ranked(1, 39_000)], call: [ranked(1, 45_000)] };
    const m = wallsMessage(walls({ stable_strong: stable, stable_safe: null }));
    expect(parseMessage(JSON.stringify(m))).toEqual({ ok: true, message: m });
    // a server from before #249 sends no stable fields: they read as null
    const old: Partial<WallsData> = walls();
    delete old.stable_strong;
    delete old.stable_safe;
    const parsed = parseMessage(JSON.stringify({ ...wallsMessage(walls()), data: old }));
    expect(parsed).toEqual({ ok: true, message: wallsMessage(walls()) });
    const bad = wallsMessage(walls({ stable_safe: { put: [{ rank: 1 }], call: [] } as never }));
    expect(parseMessage(JSON.stringify(bad))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("reads the bot's trade events and its open trade, or none (#109)", () => {
    const stop = tradeEvent({ kind: "stop", label: "Stop", stops: [{ price: 99_700, amount: 400 }] });
    const signal = tradeEvent({ kind: "signal", label: "Look to buy", trade_id: null, amount: null });
    for (const m of [
      tradeEventMessage(tradeEvent()),
      tradeEventMessage(stop),
      tradeEventMessage(signal),
      openTradeMessage(openTrade()),
      openTradeMessage(null),
    ]) {
      expect(parseMessage(JSON.stringify(m))).toEqual({ ok: true, message: m });
    }
    const badKind = { ...tradeEventMessage(tradeEvent()), data: { ...tradeEvent(), kind: "fill" } };
    expect(parseMessage(JSON.stringify(badKind))).toMatchObject({ ok: false, reason: "malformed" });
    const badStops = { ...tradeEventMessage(stop), data: { ...stop, stops: [{ price: 1 }] } };
    expect(parseMessage(JSON.stringify(badStops))).toMatchObject({ ok: false, reason: "malformed" });
    const nullEvent = { ...tradeEventMessage(tradeEvent()), data: null };
    expect(parseMessage(JSON.stringify(nullEvent))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("reads the manual desk (#269, #270), and none (the bot never wrote one)", () => {
    const desk = manualState({ orders: [manualOrder(), manualOrder({ label: "s", role: "stop", trigger_price: null })] });
    for (const data of [desk, null]) {
      const m: MarketMessage = { v: 1, type: "manual_state", asset: "BTC", ts: "2026-12-24T04:10:00Z", data };
      expect(parseMessage(JSON.stringify(m))).toEqual({ ok: true, message: m });
    }
    const bad = { v: 1, type: "manual_state", asset: "BTC", ts: "x", data: { ...desk, orders: [{ label: "x" }] } };
    expect(parseMessage(JSON.stringify(bad))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("reads the bot's own orders, and none (the bot never wrote them)", () => {
    const data = {
      run: "r1",
      trade_id: "5991984",
      side: "buy" as const,
      stale: false,
      orders: [
        {
          label: "adl-r1-5991984-1-stop",
          trade_id: "5991984",
          role: "stop" as const,
          kind: "stop",
          name: "E1",
          slice: 1,
          step: null,
          side: "sell" as const,
          type: "stop_market" as const,
          price: 43_100,
          trigger_price: 43_100,
          amount: 200,
          status: "resting" as const,
          levels: [],
          reason: "the trade's stop",
        },
      ],
    };
    for (const d of [data, null]) {
      const m: MarketMessage = { v: 1, type: "bot_orders", asset: "BTC", ts: "2026-12-26T12:00:00Z", data: d };
      expect(parseMessage(JSON.stringify(m))).toEqual({ ok: true, message: m });
    }
    const bad = { v: 1, type: "bot_orders", asset: "BTC", ts: "x", data: { ...data, orders: [{ label: "x" }] } };
    expect(parseMessage(JSON.stringify(bad))).toMatchObject({ ok: false, reason: "malformed" });
  });

  it("ignores a type it does not know", () => {
    const event = { v: 1, type: "news", asset: "BTC", ts: "x", data: {} };
    expect(parseMessage(JSON.stringify(event))).toMatchObject({ ok: false, reason: "unknown-type" });
  });
});

it("turns an ISO time into chart seconds", () => {
  expect(toTime("2026-12-18T12:00:00.000Z")).toBe(Date.UTC(2026, 11, 18, 12) / 1000);
});
