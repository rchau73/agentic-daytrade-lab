import { describe, expect, it } from "vitest";
import { logicalAtTime, onCrosshair, onRange, publishCrosshair, publishRange, sharedRange, timeAtLogical } from "./timeSync";

describe("the 5 min chart's time axis, shared with the macro panes (#350)", () => {
  it("maps the chart's edges to times, past its last bar too, and back on the panes' grid", () => {
    // the last bar (index 99) opens at 30,000 s; the right offset shows 4.5 bars after it
    expect(timeAtLogical(103.5, 99, 30_000, 300)).toBe(31_350);
    expect(timeAtLogical(90, 99, 30_000, 300)).toBe(27_300);
    // the panes' grid starts at 27,000 s: the same instants are its own indexes
    expect(logicalAtTime(27_300, 27_000, 300)).toBe(1);
    expect(logicalAtTime(31_350, 27_000, 300)).toBe(14.5);
  });

  it("tells the panes the span once per change and keeps the last for a pane mounted later", () => {
    const heard: number[] = [];
    const stop = onRange((r) => heard.push(r.from));
    publishRange({ from: 1, to: 2, scaleWidth: 60 });
    publishRange({ from: 1, to: 2, scaleWidth: 60 });
    publishRange({ from: 3, to: 4, scaleWidth: 60 });
    stop();
    publishRange({ from: 5, to: 6, scaleWidth: 60 });
    expect(heard).toEqual([1, 3]);
    expect(sharedRange()).toEqual({ from: 5, to: 6, scaleWidth: 60 });
  });

  it("passes the crosshair's time with who moved it", () => {
    const heard: [number | null, string][] = [];
    const stop = onCrosshair((t, from) => heard.push([t, from]));
    publishCrosshair(600, "5m");
    publishCrosshair(null, "macro-dvol");
    stop();
    expect(heard).toEqual([
      [600, "5m"],
      [null, "macro-dvol"],
    ]);
  });
});
