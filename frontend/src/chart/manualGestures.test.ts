// #270: which side a click on the 5 min or 30 s chart sends.
import { describe, expect, it } from "vitest";
import { gestureSide } from "./manualGestures";

describe("gestureSide", () => {
  it("Shift is a long, Alt a short", () => {
    expect(gestureSide({ shift: true, alt: false }, null)).toBe("buy");
    expect(gestureSide({ shift: false, alt: true }, null)).toBe("sell");
  });

  it("an armed button stands for the key; a key held wins over it", () => {
    expect(gestureSide({ shift: false, alt: false }, "sell")).toBe("sell");
    expect(gestureSide({ shift: true, alt: false }, "sell")).toBe("buy");
  });

  it("no key and nothing armed, or both keys: nothing is sent", () => {
    expect(gestureSide({ shift: false, alt: false }, null)).toBeNull();
    expect(gestureSide({ shift: true, alt: true }, "buy")).toBeNull();
  });
});
