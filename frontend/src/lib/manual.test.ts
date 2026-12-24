// #270: manual trading's pure rules: the hover type (stop vs limit by the last price), the
// drag-to-move contract, the disabled reasons, Flatten's summary, the panels and the Auto switch.
import { describe, expect, it } from "vitest";
import { manualOrder, manualState } from "./fixtures";
import {
  autoView,
  AUTO_OFF_NOTE,
  BOT_BUSY,
  bracketText,
  controls,
  CONFIRM_WAIT_MS,
  entryKind,
  fillToasts,
  flattenSummary,
  goalText,
  lineText,
  manualLines,
  onTick,
  positionView,
  preview,
  reconcileMoves,
  REFUSED_SHOWN_MS,
  settleMove,
  startMove,
  targetLevel,
  type Answer,
} from "./manual";
import { hhmm } from "./time";
import type { ManualResult } from "../schema";

const LAST = 47_000;

function result(status: ManualResult["status"], reason: string | null = null): ManualResult {
  return { id: "c1", kind: "move", status, ok: status === "done", reason, label: null, at: "2026-12-24T04:10:00Z" };
}

const answer = (http: number, r: ManualResult | null, detail: string | null = null): Answer => ({ http, result: r, detail });

describe("Scenario: holding Shift previews the order, and only the click sends it", () => {
  it("over 47,100 with the last price 47,000: a buy-stop", () => {
    const p = preview("buy", 47_100, LAST);
    expect(p.kind).toBe("stop");
    expect(p.title).toBe("buy-stop 47,100 · 1 slice");
    expect(p.stop).toBe(47_050);
    expect(p.detail).toBe("stop 47,050 (50 points) · target: the rule's level, or +50 at 47,150");
  });

  it("moved to 46,900: a buy limit", () => {
    expect(preview("buy", 46_900, LAST).title).toBe("buy limit 46,900 · 1 slice");
  });

  it("at the last price itself: a limit (the bot's rule)", () => {
    expect(entryKind("buy", LAST, LAST)).toBe("limit");
    expect(entryKind("sell", LAST, LAST)).toBe("limit");
  });

  it("snaps the mouse's price to the 0.5 tick", () => {
    expect(onTick(47_100.26)).toBe(47_100.5);
    expect(onTick(47_100.24)).toBe(47_100);
    expect(preview("buy", 47_100.3, LAST).title).toBe("buy-stop 47,100.5 · 1 slice");
  });
});

describe("Scenario: Alt previews a short", () => {
  it("over 46,900 with the last price 47,000: a sell-stop", () => {
    const p = preview("sell", 46_900, LAST);
    expect(p.title).toBe("sell-stop 46,900 · 1 slice");
    expect(p.stop).toBe(46_950);
    expect(p.target).toBe(46_850);
  });

  it("over 47,100: a sell limit", () => {
    expect(preview("sell", 47_100, LAST).title).toBe("sell limit 47,100 · 1 slice");
  });
});

describe("Scenario: disabled while the bot trades, and the other reasons", () => {
  it("the bot has a trade open: no new order, and the toolbar says so", () => {
    const state = manualState({ bot_trade_open: true, enabled: false, disabled_reason: BOT_BUSY });
    expect(controls(state, true).orders).toBe("the bot has a trade open");
  });

  it("the manual daily limit (C13)", () => {
    const reason = "C13: the manual daily drawdown is reached: until 00:00 UTC";
    const state = manualState({ enabled: false, disabled_reason: reason, book: { ...manualState().book, blocked: true, reason } });
    expect(controls(state, true).orders).toBe(reason);
  });

  it("a release window (C9), as the bot states it", () => {
    const reason = "C9: no entry from 10 min before to 30 min after US CPI (13:30 UTC)";
    expect(controls(manualState({ enabled: false, disabled_reason: reason }), true).orders).toBe(reason);
  });

  it("stale data: the bot's state older than 5 s disables moves too", () => {
    const state = manualState({ stale: true, enabled: false, disabled_reason: "the bot is not running: its manual state is older than 5 s" });
    const c = controls(state, true);
    expect(c.orders).toBe("stale data: the bot is not running: its manual state is older than 5 s");
    expect(c.manage).toBe(c.orders);
  });

  it("stale data: the market stream lost", () => {
    expect(controls(manualState(), false).orders).toBe("stale data: the market stream is not live");
  });

  it("no state yet", () => {
    expect(controls(null, true).orders).toMatch(/no state from the bot yet/);
  });

  it("five slices open: no sixth", () => {
    const trade = { trade_id: "m1", side: "buy" as const, opened_at: "", slices: 5, filled: 1000, open: 1000, average_entry: 47_000, unrealized_pnl_btc: 0, unrealized_pnl_usd: 0 };
    expect(controls(manualState({ trade }), true).orders).toBe("C2: 5 of 5 slices open");
  });

  it("a rule that blocks new orders never locks a stop in place", () => {
    const state = manualState({ bot_trade_open: false, enabled: false, disabled_reason: "C9: release window" });
    expect(controls(state, true)).toEqual({ orders: "C9: release window", manage: null });
  });

  it("enabled: nothing in the way", () => {
    expect(controls(manualState(), true)).toEqual({ orders: null, manage: null });
  });
});

describe("Flatten says what it will do", () => {
  it("close 3 slices, cancel 4 orders", () => {
    const trade = { trade_id: "m1", side: "buy" as const, opened_at: "", slices: 3, filled: 600, open: 600, average_entry: 47_000, unrealized_pnl_btc: 0, unrealized_pnl_usd: 0 };
    const orders = [1, 2, 3, 4].map((i) => manualOrder({ label: `o${i}` }));
    expect(flattenSummary(manualState({ trade, orders }))).toBe("Flatten: close 3 slices, cancel 4 orders");
  });

  it("singular, and nothing open", () => {
    expect(flattenSummary(manualState({ orders: [manualOrder()] }))).toBe("Flatten: cancel 1 order");
    expect(flattenSummary(manualState())).toBeNull();
  });
});

describe("Lines", () => {
  it("each labelled with its type, size and price; a target with its rule level, +50 or pinned", () => {
    expect(lineText(manualOrder())).toBe("Entry 1 · buy-stop · 200 USD · 47,100");
    expect(lineText(manualOrder({ type: "limit", price: 46_900 }))).toBe("Entry 1 · buy limit · 200 USD · 46,900");
    expect(lineText(manualOrder({ role: "stop", side: "sell", type: "stop_market", price: 47_050 }))).toBe("Stop 1 · 200 USD · 47,050");
    const target = manualOrder({ role: "target", side: "sell", type: "limit", price: 47_250, levels: ["X4"] });
    expect(lineText(target)).toBe("Target 1 · X4 · 200 USD · 47,250");
    expect(targetLevel({ ...target, levels: [] })).toBe("+50");
    expect(targetLevel({ ...target, levels: [], pinned: true })).toBe("pinned");
    expect(targetLevel({ ...target, levels: ["X1", "X2"] })).toBe("X1+X2");
  });

  it("only a pending entry has an X; every line drags", () => {
    const state = manualState({
      orders: [
        manualOrder(),
        manualOrder({ label: "adl-r1-m1-1-stop", role: "stop", price: 47_050, status: "planned" }),
        manualOrder({ label: "adl-r1-m1-1-tp", role: "target", price: 47_150 }),
      ],
    });
    expect(manualLines(state).map((l) => [l.role, l.cancellable, l.draggable])).toEqual([
      ["entry", true, true],
      ["stop", false, true],
      ["target", false, true],
    ]);
  });

  it("an entry being cancelled hides its line, stop and target", () => {
    const state = manualState({
      orders: [manualOrder(), manualOrder({ label: "adl-r1-m1-1-stop", role: "stop", price: 47_050 })],
    });
    expect(manualLines(state, new Map(), new Set(["adl-r1-m1-1"]))).toEqual([]);
  });
});

describe("Scenario: drag a stop (the drag-to-move contract)", () => {
  const STOP = "adl-r1-m1-1-stop";
  const stop = (price: number) => manualOrder({ label: STOP, role: "stop", side: "sell", type: "stop_market", price });
  const stateAt = (price: number) => manualState({ orders: [stop(price)] });

  it("released at 47,020: the line shows pending there until the bot confirms", () => {
    const moves = startMove(new Map(), STOP, 47_050, 47_020.2, 0);
    expect(moves.get(STOP)).toMatchObject({ from: 47_050, to: 47_020, status: "pending" });
    const [line] = manualLines(stateAt(47_050), moves);
    expect(line).toMatchObject({ price: 47_020, note: "pending", refused: false });
    expect(line?.text).toBe("Stop 1 · 200 USD · 47,020");
  });

  it("confirmed: it stays at 47,020, then the state shows it and the move is dropped", () => {
    let moves = startMove(new Map(), STOP, 47_050, 47_020, 0);
    moves = settleMove(moves, STOP, answer(200, result("done")), 100);
    expect(manualLines(stateAt(47_050), moves)[0]).toMatchObject({ price: 47_020, note: null });
    moves = reconcileMoves(moves, stateAt(47_020).orders, 200);
    expect(moves.size).toBe(0);
    expect(manualLines(stateAt(47_020), moves)[0]).toMatchObject({ price: 47_020, note: null });
  });

  it("no answer in 2 s (202): still pending, until the state shows it", () => {
    let moves = startMove(new Map(), STOP, 47_050, 47_020, 0);
    moves = settleMove(moves, STOP, answer(202, result("pending")), 2000);
    expect(manualLines(stateAt(47_050), moves)[0]?.note).toBe("pending");
    expect(reconcileMoves(moves, stateAt(47_020).orders, 2500).size).toBe(0);
    // never shown: given up after a while, the line goes back to the state's price
    expect(reconcileMoves(moves, stateAt(47_050).orders, 2000 + CONFIRM_WAIT_MS + 1).size).toBe(0);
  });

  it("refused: the line returns to its old place, showing the reason, for a few seconds", () => {
    const reason = "refused: a long's stop at 47,010 is at or above the last price 47,005: it would fire at once";
    let moves = startMove(new Map(), STOP, 47_050, 47_010, 0);
    moves = settleMove(moves, STOP, answer(409, result("refused", reason)), 100);
    const [line] = manualLines(stateAt(47_050), moves);
    expect(line).toMatchObject({ price: 47_050, refused: true, note: reason.replace(/^/, "refused: ") });
    expect(reconcileMoves(moves, stateAt(47_050).orders, 100 + REFUSED_SHOWN_MS - 1).size).toBe(1);
    expect(reconcileMoves(moves, stateAt(47_050).orders, 100 + REFUSED_SHOWN_MS + 1).size).toBe(0);
  });

  it("expired, an exchange error or a monitor 403 put it back too", () => {
    for (const a of [answer(409, result("expired")), answer(502, result("error", "Deribit: 10009")), answer(403, null, "bad token")]) {
      const moves = settleMove(startMove(new Map(), STOP, 47_050, 47_020, 0), STOP, a, 1);
      expect(manualLines(stateAt(47_050), moves)[0]?.price).toBe(47_050);
    }
  });

  it("a line whose order is gone (filled) loses its move", () => {
    const moves = startMove(new Map(), STOP, 47_050, 47_020, 0);
    expect(reconcileMoves(moves, [], 10).size).toBe(0);
  });
});

describe("Panels", () => {
  it("Position: side, slices of 5, USD, average entry, unrealised P&L in USD and bp, the book against C13", () => {
    const trade = { trade_id: "m1", side: "buy" as const, opened_at: "", slices: 3, filled: 600, open: 600, average_entry: 47_012.5, unrealized_pnl_btc: 0.00002, unrealized_pnl_usd: 1.2 };
    const view = positionView(manualState({ trade, book: { ...manualState().book, day_pnl_btc: -0.00005 } }));
    expect(view).toMatchObject({
      side: "Long",
      slices: "3 of 5",
      usd: "600 USD",
      entry: "47,012.5",
      pnlUsd: "+1.20 USD",
      pnlBp: "+20.0 bp",
    });
    expect(view?.day).toBe("−0.00005 BTC of −0.00020 BTC (−0.5 % of B)");
    expect(view?.week).toBe("0.00000 BTC of −0.00060 BTC (−1.5 % of B)");
    expect(positionView(manualState())).toBeNull();
  });

  it("the daily goal line: +1 % of B in BTC and today's progress, not a lock (PRD v3.33)", () => {
    const book = (over: Partial<ReturnType<typeof manualState>["book"]>) => ({ ...manualState().book, ...over });
    expect(goalText(book({ goal_btc: 0.0153, day_pnl_btc: 0.0049, goal_progress: 0.3203 }))).toBe(
      "Goal +1 % of B: 0.0153 BTC · today 0.0049 BTC (32 %)",
    );
    expect(goalText(book({ goal_btc: 0.0153, day_pnl_btc: 0, goal_progress: 0 }))).toBe("Goal +1 % of B: 0.0153 BTC · today 0.0000 BTC (0 %)");
    expect(goalText(book({ goal_btc: 0.0153, day_pnl_btc: -0.001, goal_progress: -0.0654 }))).toBe(
      "Goal +1 % of B: 0.0153 BTC · today −0.0010 BTC (−7 %)",
    );
    expect(goalText(book({ goal_btc: 0.0153, day_pnl_btc: 0.023, goal_progress: 1.5033 }))).toBe(
      "Goal +1 % of B: 0.0153 BTC · today 0.0230 BTC (150 %)",
    );
    expect(goalText(book({ goal_btc: 0.0153, day_pnl_btc: null, goal_progress: null }))).toBe("Goal +1 % of B: 0.0153 BTC");
    expect(goalText(book({ goal_btc: null, goal_progress: null }))).toBeNull();
  });

  it("Open orders: an entry's bracket", () => {
    const orders = [
      manualOrder(),
      manualOrder({ label: "s", role: "stop", price: 47_050, status: "planned" }),
      manualOrder({ label: "t", role: "target", price: 47_150 }),
    ];
    expect(bracketText(orders[0]!, orders)).toBe("stop 47,050 · target 47,150 (+50)");
    expect(bracketText(orders[1]!, orders)).toBe("slice 1 · rests at the fill");
  });
});

describe("Toasts for fills", () => {
  it("an entry filled, a stop filled, the trade closed", () => {
    const entry = manualOrder();
    const stop = manualOrder({ label: "s", role: "stop", price: 47_050 });
    const flat = manualState({ orders: [entry, stop] });
    const trade = { trade_id: "m1", side: "buy" as const, opened_at: "", slices: 1, filled: 200, open: 200, average_entry: 47_100, unrealized_pnl_btc: 0, unrealized_pnl_usd: 0 };
    const filled = manualState({ trade, orders: [stop] });
    expect(fillToasts(flat, filled).map((t) => t.text)).toEqual(["Entry 1 filled · buy-stop 47,100"]);
    const closed = manualState({ trade: null, orders: [] });
    expect(fillToasts(filled, closed).map((t) => t.text)).toEqual([
      "Stop 1 filled at 47,050",
      "Manual trade closed: its orders are cancelled",
    ]);
  });

  it("an entry cancelled is no fill", () => {
    expect(fillToasts(manualState({ orders: [manualOrder()] }), manualState())).toEqual([]);
  });
});

describe("The Auto switch", () => {
  const SINCE = "2026-12-24T04:10:00.000Z"; // 01:10 BRT

  it("on: its tooltip says what turning it off does", () => {
    const view = autoView({ on: true, switch: "trading", since: null, by: null }, false, null, false);
    expect(view).toMatchObject({ label: "Auto: on", action: "Turn auto off", next: false, disabled: null });
    expect(view.note).toBe(AUTO_OFF_NOTE);
    expect(AUTO_OFF_NOTE).toBe("The bot takes no new trades; a trade already open finishes with its stops and exits.");
  });

  it("paused: since when, in BRT", () => {
    expect(hhmm(SINCE)).toBe("01:10");
    const view = autoView({ on: false, switch: "pause", since: SINCE, by: "monitor" }, false, null, false);
    expect(view).toMatchObject({ label: "Auto: paused since 01:10 BRT", action: "Turn auto on", next: true, by: "by monitor" });
  });

  it("paused with a bot trade still open: finishing it", () => {
    const view = autoView({ on: false, switch: "pause", since: SINCE, by: null }, true, "5941000", false);
    expect(view.label).toBe("Auto: paused, finishing trade 5941000…");
  });

  it("the kill switch: no turning auto on from here", () => {
    const view = autoView({ on: false, switch: "flatten", since: SINCE, by: null }, false, null, false);
    expect(view.tone).toBe("kill");
    expect(view.disabled).toMatch(/only deploy\.sh start-bot clears it/);
  });

  it("the bot not running: the toggle is disabled", () => {
    expect(autoView({ on: true, switch: "trading", since: null, by: null }, false, null, true).disabled).toMatch(/not running/);
  });

  it("no state yet", () => {
    expect(autoView(null, false, null, false)).toMatchObject({ label: "Auto: unknown", action: null });
  });
});
