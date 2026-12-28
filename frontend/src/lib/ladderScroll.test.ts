// #399: the ladder's scroll and its way back, the pure parts.
import { describe, expect, it } from "vitest";
import { backStep, dragRows, keyRows, pxToRows, scrollChip, secondsLeft, wheelPx } from "./ladderScroll";

describe("scrolling the DOM's ladder (#399)", () => {
  it("turns a wheel's movement into whole rows, keeping the rest for the next event", () => {
    expect(wheelPx(100, 0, 18, 40)).toBe(100);
    expect(wheelPx(3, 1, 18, 40)).toBe(54); // three lines: three rows
    expect(wheelPx(1, 2, 18, 40)).toBe(720); // a page: the ladder
    // down the screen shows lower prices: negative rows
    expect(pxToRows(40, 18)).toEqual({ rows: -2, restPx: 4 });
    expect(pxToRows(-20, 18)).toEqual({ rows: 1, restPx: -2 });
    // a trackpad's small deltas add up
    let rest = 0;
    let moved = 0;
    for (let i = 0; i < 9; i++) {
      const out = pxToRows(rest + 4, 18);
      rest = out.restPx;
      moved += out.rows;
    }
    expect(moved).toBe(-2);
  });

  it("follows the hand on a drag: dragging down shows the higher prices", () => {
    expect(dragRows(37, 18)).toEqual({ rows: 2, restPx: 1 });
    expect(dragRows(-18, 18).rows).toBe(-1);
  });

  it("moves a row with ↑ ↓ and half the ladder with PageUp / PageDown", () => {
    expect(keyRows("ArrowUp", 40)).toBe(1);
    expect(keyRows("ArrowDown", 40)).toBe(-1);
    expect(keyRows("PageUp", 40)).toBe(20);
    expect(keyRows("PageDown", 40)).toBe(-20);
    expect(keyRows("Enter", 40)).toBeNull();
  });

  it("Scenario: look at other levels, then come back (the countdown) and keep scrolling (it restarts)", () => {
    // the last scroll at t = 10 s, back after 3 s
    expect(secondsLeft(10_000, 10_000, 3)).toBe(3);
    expect(secondsLeft(10_000, 11_200, 3)).toBe(2);
    expect(secondsLeft(10_000, 13_000, 3)).toBe(0);
    expect(scrollChip(true, 2)).toBe("↕ scrolled · back in 2s");
    // a new movement at 12 s: the count starts again from it
    expect(secondsLeft(12_000, 12_500, 3)).toBe(3);
  });

  it("Scenario: auto-center off: the chip says ⟳ Center brings it back", () => {
    expect(scrollChip(false, 0)).toBe("↕ scrolled · ⟳ Center to return");
  });

  it("comes back in a few frames, slowing as it lands", () => {
    const steps: number[] = [];
    let offset = -30;
    while (offset !== 0) {
      const by = backStep(offset);
      steps.push(by);
      offset -= by;
    }
    expect(steps[0]).toBe(-10);
    expect(steps.at(-1)).toBe(-1);
    expect(steps.length).toBeLessThan(12);
    expect(backStep(0)).toBe(0);
  });
});
