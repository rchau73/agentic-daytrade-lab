// The bot's own trade on the 5 min and 30 s charts and in the Open trade box: its position, its
// stops, its targets and its resting entries, read only, moving with the bot (`bot_orders`).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BotPrimitive } from "../chart/botPrimitive";
import { OpenTradeView } from "../components/OpenTradeCard";
import type { BotOrderData, BotOrdersData } from "../schema";
import {
  BOT_DASH,
  botLines,
  botOrdersView,
  botPositionLine,
  levelText,
  MOVE_SHOWN_MS,
  sliceCount,
  trackBotMoves,
} from "./botOrders";
import { openTrade } from "./fixtures";
import { MarketStore } from "./market";

const TRADE = "5991984";
const P = `adl-r1-${TRADE}-`;

function order(over: Partial<BotOrderData> = {}): BotOrderData {
  return {
    label: `${P}1-stop`,
    trade_id: TRADE,
    role: "stop",
    kind: "stop",
    name: "E1",
    slice: 1,
    step: null,
    side: "sell",
    type: "stop_market",
    price: 43_100,
    trigger_price: 43_100,
    amount: 200,
    status: "resting",
    levels: [],
    reason: "the trade's stop",
    ...over,
  };
}

const STOP1 = order();
const STOP2 = order({ label: `${P}2-stop`, name: "E2", slice: 2 });
const X1 = order({
  label: `${P}x1`,
  role: "target",
  kind: "exit",
  name: "X1",
  slice: null,
  step: 1,
  type: "limit",
  price: 43_759,
  trigger_price: null,
  levels: ["X2"],
  reason: "exit 1: X2",
});
const REENTRY = order({
  label: `${P}4`,
  role: "entry",
  kind: "re-entry",
  name: null,
  slice: 4,
  side: "buy",
  type: "stop_limit",
  price: 48_215.5,
  trigger_price: 48_215.5,
  reason: "re-entry at EMA 9",
});

function data(orders: BotOrderData[], over: Partial<BotOrdersData> = {}): BotOrdersData {
  return { run: "r1", trade_id: TRADE, side: "buy", orders, stale: false, ...over };
}

describe("the bot's trade lines", () => {
  it("draws nothing with no bot trade", () => {
    expect(botLines(null)).toEqual([]);
    expect(botLines(data([]))).toEqual([]);
    expect(botLines(data([STOP1], { trade_id: null, side: null }))).toEqual([]);
    expect(botPositionLine(null, 43_500)).toBeNull();
    expect(botPositionLine(openTrade({ open: 0, filled: 0, average_entry: null }), 43_500)).toBeNull();
    expect(botOrdersView(data([], { trade_id: null }))).toBeNull();
  });

  it("draws one stop line for the slices whose stops share a price, with the slices and the reason", () => {
    const lines = botLines(data([STOP1, STOP2]));
    expect(lines.map((l) => l.text)).toEqual(["BOT · Stop 2 slices · 400 USD · 43,100 · the trade's stop"]);
    expect(lines[0]).toMatchObject({ role: "stop", price: 43_100, note: null, from: null });
  });

  it("draws a stop line per price once the stops part", () => {
    const be = order({ ...STOP2, price: 43_530, trigger_price: 43_530, reason: "after the first exit: break-even" });
    const texts = botLines(data([STOP1, be])).map((l) => l.text);
    expect(texts).toEqual([
      "BOT · Stop 1 slice · 200 USD · 43,100 · the trade's stop",
      "BOT · Stop 1 slice · 200 USD · 43,530 · after the first exit: break-even",
    ]);
  });

  it("labels a target with its step and its level's name", () => {
    expect(levelText(["X2"])).toBe("X2 SMA 20");
    expect(levelText(["X1", "X2"])).toBe("X1 EMA 9 + X2 SMA 20");
    const [line] = botLines(data([X1]));
    expect(line?.text).toBe("BOT · X1 · X2 SMA 20 · 200 USD · 43,759");
    expect(line?.role).toBe("target");
  });

  it("labels the runner's target as planned", () => {
    const runner = order({
      label: `${P}runner`,
      role: "target",
      kind: "runner",
      name: "Runner",
      slice: null,
      type: "limit",
      price: 49_000,
      trigger_price: null,
      amount: 0,
      status: "planned",
      levels: ["runner"],
      reason: "a 5-minute close in or past 49,000.0 to 49,500.0 sells the rest",
    });
    expect(botLines(data([runner]))[0]?.text).toBe(
      "BOT · Runner · planned · 49,000 · a 5-minute close in or past 49,000.0 to 49,500.0 sells the rest",
    );
  });

  it("draws a resting entry dashed at its trigger, the 30 s stop entries included", () => {
    const [line] = botLines(data([REENTRY]));
    expect(line?.text).toBe("BOT · re-entry buy-stop · 200 USD · trigger 48,215.5");
    expect(line?.price).toBe(48_215.5);
    expect(line?.dash).toEqual(BOT_DASH.entry);
    const limit = order({ ...REENTRY, kind: "entry", type: "limit", trigger_price: null, price: 43_200 });
    expect(botLines(data([limit]))[0]?.text).toBe("BOT · entry buy limit · 200 USD · 43,200");
  });

  it("is read only and styled apart from the manual lines", () => {
    const lines = botLines(data([STOP1, X1, REENTRY]));
    expect(lines.every((l) => l.readOnly)).toBe(true);
    expect(lines.some((l) => "cancellable" in l || "draggable" in l)).toBe(false);
    expect(lines.every((l) => l.text.startsWith("BOT · "))).toBe(true);
    // the manual entries are [6, 4] and their stops and targets solid; the bot's are dashed apart
    expect(BOT_DASH.entry).not.toEqual([6, 4]);
    expect(BOT_DASH.stop.length).toBeGreaterThan(0);
    expect(BOT_DASH.target.length).toBeGreaterThan(0);
    expect(new BotPrimitive().hitTest()).toBeNull();
  });

  it("says when the bot's state is stale", () => {
    expect(botLines(data([STOP1], { stale: true }))[0]?.text).toMatch(/^BOT \(stale\) · Stop 1 slice/);
  });

  it("only draws the open trade's orders", () => {
    const old = order({ label: "adl-r1-1-1-stop", trade_id: "1" });
    expect(botLines(data([STOP1, old])).map((l) => l.text)).toEqual([
      "BOT · Stop 1 slice · 200 USD · 43,100 · the trade's stop",
    ]);
  });
});

describe("a line the bot moves", () => {
  const before = data([X1, REENTRY]);
  const after = data([{ ...X1, price: 43_820 }, REENTRY]);

  it("moves, with a moved-from tag and a fading trail for a few seconds", () => {
    const moves = trackBotMoves(before, after, new Map(), 1_000);
    expect([...moves.values()]).toEqual([{ label: `${P}x1`, from: 43_759, to: 43_820, at: 1_000 }]);
    const [target, entry] = botLines(after, moves, 2_000);
    expect(target).toMatchObject({ price: 43_820, note: "moved from 43,759", from: 43_759 });
    expect(target?.fade).toBeCloseTo(1 - 1_000 / MOVE_SHOWN_MS);
    expect(entry?.note).toBeNull();
    // gone once old
    const [late] = botLines(after, moves, 1_000 + MOVE_SHOWN_MS);
    expect(late).toMatchObject({ note: null, from: null, fade: 0 });
  });

  it("keeps the tag across an unchanged message, and the first price across a second move", () => {
    const moved = trackBotMoves(before, after, new Map(), 1_000);
    expect(trackBotMoves(after, after, moved, 2_000).get(`${P}x1`)?.from).toBe(43_759);
    const again = data([{ ...X1, price: 43_900 }, REENTRY]);
    expect(trackBotMoves(after, again, moved, 3_000).get(`${P}x1`)).toEqual({
      label: `${P}x1`,
      from: 43_759,
      to: 43_900,
      at: 3_000,
    });
    expect(trackBotMoves(after, after, moved, 1_000 + MOVE_SHOWN_MS).size).toBe(0);
  });

  it("tags a re-armed 30 s entry, and a stop moved to break-even", () => {
    const rearmed = data([{ ...REENTRY, price: 48_190, trigger_price: 48_190 }, { ...STOP1, price: 43_530 }]);
    const moves = trackBotMoves(data([REENTRY, STOP1]), rearmed, new Map(), 0);
    const notes = botLines(rearmed, moves, 100).map((l) => [l.role, l.note]);
    expect(notes).toEqual([
      ["stop", "moved from 43,100"],
      ["entry", "moved from 48,215.5"],
    ]);
  });

  it("is tracked by the market store from each bot_orders message", () => {
    const store = new MarketStore();
    store.apply({ v: 1, type: "bot_orders", asset: "BTC", ts: "2026-12-26T12:00:00.000Z", data: before }, 10);
    expect(store.botOrders).toBe(before);
    expect(store.botMoves.size).toBe(0);
    store.apply({ v: 1, type: "bot_orders", asset: "BTC", ts: "2026-12-26T12:00:01.000Z", data: after }, 20);
    expect(store.botMoves.get(`${P}x1`)).toMatchObject({ from: 43_759, to: 43_820, at: 20 });
    store.apply({ v: 1, type: "bot_orders", asset: "BTC", ts: "2026-12-26T12:00:02.000Z", data: null }, 30);
    expect(store.botOrders).toBeNull();
    expect(store.botMoves.size).toBe(0);
  });
});

describe("the stop's slice count (the owner, 2026-12-28: open of entered, not the entries' names)", () => {
  it("counts the slices a stop covers against the slices entered", () => {
    expect(sliceCount(3, 5)).toBe("3/5 slices");
    expect(sliceCount(2, 4)).toBe("2/4 slices");
    expect(sliceCount(1, 1)).toBe("1/1 slices");
    expect(sliceCount(2)).toBe("2 slices");
    expect(sliceCount(1)).toBe("1 slice");
  });

  it("labels a break-even stop over 3 of 5 slices as 3/5 on the chart", () => {
    const be = { price: 43_530, trigger_price: 43_530, reason: "after the first exit: break-even" };
    const stops = [order({ ...STOP2, ...be }), order({ ...STOP2, ...be, label: `${P}3-stop`, name: "E3", slice: 3 })];
    const lines = botLines(data([STOP1, ...stops]), new Map(), 0, 5);
    expect(lines.filter((l) => l.role === "stop").map((l) => l.text)).toEqual([
      "BOT · Stop 1/5 slices · 200 USD · 43,100 · the trade's stop",
      "BOT · Stop 2/5 slices · 400 USD · 43,530 · after the first exit: break-even",
    ]);
  });
});

describe("the bot's position and the Open trade box", () => {
  it("draws the position at the average entry with the bot's prefix and the live P&L", () => {
    const trade = openTrade({ side: "buy", slices: 2, max_slices: 5, open: 400, average_entry: 43_500 });
    const line = botPositionLine(trade, 43_587);
    expect(line).toEqual({ price: 43_500, long: true, text: "Bot · Long 2/5 · 400 USD · 43,500 · +0.80 USD" });
  });

  it("lists the bot trade's stops, targets and resting entries", () => {
    const view = botOrdersView(data([STOP1, STOP2, X1, REENTRY]), 5);
    expect(view).toEqual({
      stops: ["Stop 2/5 slices · 400 USD · 43,100 · the trade's stop"],
      targets: ["Exit 1 · X2 SMA 20 · 200 USD · 43,759"],
      entries: ["re-entry buy-stop · 200 USD · trigger 48,215.5"],
    });
    const html = renderToStaticMarkup(
      createElement(OpenTradeView, { trade: openTrade({ trade_id: TRADE }), manual: null, orders: view }),
    );
    expect(html).toContain('data-testid="open-trade-targets"');
    expect(html).toContain("Exit 1 · X2 SMA 20 · 200 USD · 43,759");
    expect(html).toContain("re-entry buy-stop · 200 USD · trigger 48,215.5");
    expect(html).toContain("Stop 2/5 slices · 400 USD · 43,100 · the trade&#x27;s stop");
  });

  it("keeps the journal's stops when the bot's orders are not there", () => {
    const html = renderToStaticMarkup(createElement(OpenTradeView, { trade: openTrade(), manual: null }));
    expect(html).not.toContain("open-trade-targets");
    expect(html).toContain("99,700.0");
  });
});
