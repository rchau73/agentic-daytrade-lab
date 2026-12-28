// Taking over a bot trade (PRD E9, decision 2026-12-28): the button, its confirmation, the
// owner's lines, the Auto switch's words, the optional reason after a change, and the marks on
// the Performance page and the trade review. Against a mocked fetch: no order leaves the test.
import { describe, expect, it } from "vitest";
import { manualOrder, manualState, openTrade } from "./fixtures";
import { autoView, fillToasts, manualLines, positionLine } from "./manual";
import { ManualApi, ManualDesk, SESSION_API, type Fetcher } from "./manualDesk";
import { tradeLine } from "./performance";
import { consequence, noteOf, TAKEOVER_NOTE_MAX, TAKEOVER_REASONS, takenOverBadge, takenOverText, takeOverView } from "./takeover";
import type { ManualStateData, PerformanceTrade, TakenOverData } from "../schema";

const TAKEN: TakenOverData = {
  trade_id: "5994544",
  at: "2026-12-28T13:05:00Z", // 10:05 BRT
  price: 43_490,
  reason: "stop too far",
  note: "450 points away",
  by: "monitor",
};

function paused(over: Partial<ManualStateData> = {}): ManualStateData {
  return manualState({
    bot_trade_open: true,
    auto: { on: false, switch: "pause", since: null, by: "monitor" },
    take_over_ready: true,
    ...over,
  });
}

function takenState(over: Partial<ManualStateData> = {}): ManualStateData {
  return paused({
    taken_over: TAKEN,
    take_over_ready: false,
    trade: {
      trade_id: "5994544",
      side: "buy",
      opened_at: "2026-12-28T12:00:00Z",
      slices: 2,
      filled: 400,
      open: 400,
      average_entry: 43_526,
      unrealized_pnl_btc: null,
      unrealized_pnl_usd: null,
    },
    orders: [
      manualOrder({ label: "adl-r1-5994544-1-stop", role: "stop", type: "stop_market", price: 43_100, entry_label: "adl-r1-5994544-1" }),
      manualOrder({ label: "adl-r1-5994544-x1", role: "target", type: "limit", price: 43_700, entry_label: "adl-r1-5994544-x1", levels: ["X2"] }),
    ],
    ...over,
  });
}

describe("Scenario: Take over shows only while Auto is off and a bot trade is open", () => {
  const trade = openTrade({ trade_id: "5994544" });

  it("Auto off with the bot's trade: Take over, with the consequence it states", () => {
    const view = takeOverView(paused(), trade);
    expect(view).toEqual({ tradeId: "5994544", disabled: null, consequence: consequence("5994544") });
    expect(view?.consequence).toBe(
      "The bot stops managing trade #5994544: no stop moves, exits, slices or re-entries. You manage it as a manual trade. It stays in the bot's book, marked taken over.",
    );
  });

  it("Auto on, no bot trade, or already taken over: no button", () => {
    expect(takeOverView(paused({ auto: { on: true, switch: "trading", since: null, by: null } }), trade)).toBeNull();
    expect(takeOverView(paused({ bot_trade_open: false }), trade)).toBeNull();
    expect(takeOverView(paused(), null)).toBeNull();
    expect(takeOverView(takenState(), trade)).toBeNull();
  });

  it("the bot's refusal or a stale state disables it, with the reason", () => {
    const kill = paused({ take_over_ready: false, take_over_refusal: "refused: the kill switch (C11) is closing the trade" });
    expect(takeOverView(kill, trade)?.disabled).toBe("refused: the kill switch (C11) is closing the trade");
    expect(takeOverView(paused({ stale: true }), trade)?.disabled).toMatch(/not running/);
  });

  it("the badge reads the time in BRT, the reason and the note", () => {
    expect(takenOverText(TAKEN)).toBe("Taken over at 10:05 BRT · stop too far · 450 points away");
    expect(takenOverBadge(takenState(), "5994544")).toBe(takenOverText(TAKEN));
    expect(takenOverBadge(takenState(), "1")).toBeNull();
  });

  it("the pick list and the note's limit", () => {
    expect(TAKEOVER_REASONS).toEqual(["stop too far", "target too far", "flow turned against", "news", "other"]);
    expect(noteOf("   ")).toBeNull();
    expect(noteOf(" sellers lifted ")).toBe("sellers lifted");
    expect(noteOf("x".repeat(250))).toHaveLength(TAKEOVER_NOTE_MAX);
  });
});

describe("Scenario: the taken-over trade is managed with the desk's lines", () => {
  it("its stop and targets are the owner's lines, a target with an X, the stop without (C7)", () => {
    const lines = manualLines(takenState());
    expect(lines.map((l) => [l.role, l.draggable, l.cancellable])).toEqual([
      ["stop", true, false],
      ["target", true, true],
    ]);
    expect(lines[0]?.text).toMatch(/^Taken over · Stop 1 · /);
    expect(positionLine(takenState(), 43_600)?.text).toMatch(/^Taken over · Long 2\/5 · 400 USD/);
  });

  it("a manual trade's target still has no X", () => {
    const manual = manualState({ orders: [manualOrder({ role: "target", label: "adl-r1-m1-1-tp" })] });
    expect(manualLines(manual)[0]?.cancellable).toBe(false);
  });

  it("its end says it stays in the bot's book", () => {
    expect(fillToasts(takenState(), paused({ bot_trade_open: false }))).toContainEqual({
      tone: "info",
      text: "Taken-over trade #5994544 closed: in the bot's book",
    });
  });
});

describe("Scenario: Auto back on does not return the trade", () => {
  it("the switch says the trade stays the owner's, Auto on or off", () => {
    const on = autoView({ on: true, switch: "trading", since: null, by: null }, true, "5994544", false, true);
    expect(on.label).toBe("Auto: on · trade 5994544 taken over");
    expect(on.note).toMatch(/stays yours: no new bot entry until it closes/);
    const off = autoView({ on: false, switch: "pause", since: null, by: null }, true, "5994544", false, true);
    expect(off.label).toBe("Auto: paused · trade 5994544 taken over");
    // without a takeover nothing changes
    expect(autoView({ on: false, switch: "pause", since: null, by: null }, true, "5994544", false).label).toBe(
      "Auto: paused, finishing trade 5994544…",
    );
  });
});

function fakeMonitor() {
  const posts: { url: string; body: unknown }[] = [];
  const fetcher: Fetcher = async (url, init) => {
    if (url === SESSION_API) return new Response(JSON.stringify({ token: "t1" }), { status: 200 });
    posts.push({ url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const done = { id: "c1", kind: "move", status: "done", ok: true, reason: null, label: null, at: "2026-12-28T13:06:00Z" };
    return new Response(JSON.stringify(done), { status: 200 });
  };
  return { fetcher, posts };
}

const clock = { now: () => 0, setTimeout: () => 0 };

describe("Scenario: the takeover and the reasons go through the guarded API", () => {
  it("Take over posts the reason and the note", async () => {
    const m = fakeMonitor();
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock);
    desk.sync(paused());
    await desk.takeOver("flow turned against", "sellers lifted");
    expect(m.posts).toEqual([{ url: "/api/bot/take-over", body: { reason: "flow turned against", note: "sellers lifted" } }]);
  });

  it("a change on a taken-over trade asks an optional reason, sent after it, or skipped", async () => {
    const m = fakeMonitor();
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock);
    desk.sync(takenState());
    await desk.move("adl-r1-5994544-1-stop", 43_100, 43_300);
    expect(desk.snapshot().ask).toEqual({ change: "move", order: "adl-r1-5994544-1-stop", what: "Moved stop 1 (43,100) to 43,300" });
    await desk.giveReason("news", null);
    expect(desk.snapshot().ask).toBeNull();
    expect(m.posts.map((p) => p.url)).toEqual(["/api/manual/move", "/api/bot/take-over/reason"]);
    expect(m.posts[1]?.body).toEqual({ change: "move", order: "adl-r1-5994544-1-stop", reason: "news", note: null });
    await desk.cancel("adl-r1-5994544-x1");
    expect(desk.snapshot().ask?.change).toBe("cancel");
    desk.skipReason();
    expect(desk.snapshot().ask).toBeNull();
    expect(m.posts).toHaveLength(3); // skipped: nothing sent
  });

  it("a manual trade's change asks nothing", async () => {
    const m = fakeMonitor();
    const desk = new ManualDesk(new ManualApi(m.fetcher), clock);
    desk.sync(manualState({ orders: [manualOrder({ role: "stop", label: "adl-r1-m1-1-stop" })] }));
    await desk.move("adl-r1-m1-1-stop", 47_050, 47_000);
    expect(desk.snapshot().ask).toBeNull();
  });
});

describe("Scenario: the book marks it", () => {
  const trade: PerformanceTrade = {
    trade_id: "5994544",
    side: "buy",
    closed_at: "2026-12-28T13:40:10Z",
    at: "2026-12-28T13:41:00Z",
    day: "2026-12-28",
    pnl_usd: -4.3,
    pnl_btc: -0.0001,
    pnl_b_pct: -0.4,
    gross_pnl_usd: null,
    gross_pnl_btc: null,
    fees_usd: null,
    fees_btc: null,
    fees_source: null,
    taken_over_at: "2026-12-28T13:05:00Z",
  };

  it("the Performance page's line says when it was taken over, in BRT", () => {
    expect(tradeLine(trade)).toMatch(/ · taken over at 10:05 BRT$/);
    expect(tradeLine({ ...trade, taken_over_at: null })).not.toMatch(/taken over/);
  });
});
