// #347: the Flow card's words.
import { describe, expect, it } from "vitest";
import { bigNetText, ratioText } from "./flowCard";

describe("the Flow card", () => {
  it("says which side leads the aggression, and by how much", () => {
    expect(ratioText({ buy: 15.2, sell: 10, net: 5.2, speed: 0 })).toBe("Buy 1.52× sell");
    expect(ratioText({ buy: 2, sell: 2.6, net: -0.6, speed: 0 })).toBe("Sell 1.30× buy");
    expect(ratioText({ buy: 3, sell: 0, net: 3, speed: 0 })).toBe("Buy only");
    expect(ratioText({ buy: 0, sell: 0, net: 0, speed: 0 })).toBe("No aggression yet");
  });

  it("against the gate's ratio when it is given", () => {
    expect(ratioText({ buy: 15.2, sell: 10, net: 5.2, speed: 0 }, 1.2)).toBe("Buy 1.52× sell · gate 1.2× met");
    expect(ratioText({ buy: 11, sell: 10, net: 1, speed: 0 }, 1.2)).toBe("Buy 1.10× sell · gate 1.2× not met");
  });

  it("the big players' net over 5 minutes", () => {
    expect(bigNetText({ prints: 2, buy: 7.5, sell: 2, net: 5.5 }, 1)).toBe("Big players ≥ 1 BTC · 5 min: net +5.50 BTC (buy 7.50 · sell 2.00)");
  });
});
