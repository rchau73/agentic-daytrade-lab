import { describe, expect, it } from "vitest";
import { openTrade } from "./fixtures";
import type { BotOrderData, BotOrdersData } from "../schema";
import { builtLabel, builtLine, exitLevels, exitParts, openLine, stopParts } from "./openTrade";

// #191: the owner's trade 5992464, two slices built, then X1 taken (4,540 of 30,260 USD).
const built = openTrade({ status: "open", slices: 2, max_slices: 5, filled: 30_260, average_entry: 46_455.5 });
const afterX1 = {
  ...built,
  open: 25_720,
  exits: [1, 2],
  exit_steps: [
    { step: 1, taken: 4_540, taken_price: 46_424, resting: 0, resting_price: null },
    { step: 2, taken: 0, taken_price: null, resting: 6_052, resting_price: 46_129.5 },
  ],
  stops: [{ price: 46_455, amount: 25_720 }],
};

describe("the open-trade card (#191)", () => {
  it("shows what is open now apart from what was built", () => {
    // Given 2 slices filled (30,260 USD) and X1 taken (4,540 USD)
    expect(`Open ${openLine(afterX1)}`).toBe("Open 25,720 USD · 85 % of 30,260 (≈1.7 slices)");
    expect(`${builtLabel(afterX1)} ${builtLine(afterX1)}`).toBe("Built 2 of 5 slices · average 46,455.5");
    expect(stopParts(afterX1)).toEqual(["46,455.0 · break-even (25,720 USD)"]);
  });

  it("lists a resting exit with its % and price, and ✓ once it fills", () => {
    expect(exitParts(afterX1)).toEqual(["Exit 1 ✓ 15 % at 46,424.0", "Exit 2 resting 20 % at 46,129.5"]);
    const x2Filled = {
      ...afterX1,
      exit_steps: [
        afterX1.exit_steps[0]!,
        { step: 2, taken: 6_052, taken_price: 46_129.5, resting: 0, resting_price: null },
      ],
    };
    expect(exitParts(x2Filled)).toEqual(["Exit 1 ✓ 15 % at 46,424.0", "Exit 2 ✓ 20 % at 46,129.5"]);
  });

  it("reads Open equal to Built (100 %) with no exit taken", () => {
    const full = { ...built, open: 30_260 };
    expect(openLine(full)).toBe("30,260 USD · 100 % of 30,260 (2 slices)");
    expect(exitParts(full)).toEqual([]);
    expect(stopParts({ ...full, stops: [{ price: 46_100, amount: 30_260 }] })).toEqual(["46,100.0 (30,260 USD)"]);
  });

  it("says building while the build is on, and nothing filled before the first fill", () => {
    const watching = openTrade({ status: "building", slices: 0, filled: 0, open: 0, average_entry: null });
    expect(builtLabel(watching)).toBe("Building");
    expect(builtLine(watching)).toBe("0 of 5 slices");
    expect(openLine(watching)).toBe("nothing filled yet");
  });

  it("falls back to the steps sent when the server sends no step detail", () => {
    expect(exitParts({ ...built, exits: [1] })).toEqual(["Exit 1"]);
  });
});

// #347: the card said "X1 resting" for exit 1 resting at the X5-edge level (the next range's
// edge), as if it rested at X1, the EMA 9. An exit is named by its number and its level.
describe("exits named by level (#347)", () => {
  const trade = openTrade({
    trade_id: "t-347",
    status: "open",
    slices: 2,
    filled: 400,
    open: 400,
    average_entry: 48_000,
    exits: [1],
    exit_steps: [{ step: 1, taken: 0, taken_price: null, resting: 60, resting_price: 48_144 }],
  });
  const target = (over: Partial<BotOrderData>): BotOrderData => ({
    label: "adl-t-347-x1",
    trade_id: "t-347",
    role: "target",
    kind: "exit",
    name: "X1",
    slice: null,
    step: 1,
    side: "sell",
    type: "limit",
    price: 48_144,
    trigger_price: null,
    amount: 60,
    status: "resting",
    levels: ["X5-edge"],
    reason: null,
    ...over,
  });
  const orders = (list: BotOrderData[], trade_id = "t-347"): BotOrdersData => ({
    run: "r",
    trade_id,
    side: "buy",
    orders: list,
    stale: false,
  });

  it("Scenario: exit 1 at X5-edge 48,144 reads \"Exit 1 · X5-edge 48,144\"", () => {
    expect(exitParts(trade, orders([target({})]))).toEqual(["Exit 1 · X5-edge 48,144.0 · 15 % resting"]);
  });

  it("never names a step by an X level it does not rest at", () => {
    for (const line of exitParts(trade, orders([target({})]))) expect(line).not.toMatch(/^X1/);
    // without the bot's orders the level is unknown: the number alone
    expect(exitParts(trade)).toEqual(["Exit 1 resting 15 % at 48,144.0"]);
  });

  it("joins merged levels and ignores another trade's orders", () => {
    expect(exitLevels(trade, orders([target({ levels: ["X1", "X2"] })])).get(1)).toBe("X1 + X2");
    expect(exitLevels(trade, orders([target({})], "other")).size).toBe(0);
  });
});
