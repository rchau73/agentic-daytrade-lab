// #347: the Flow card's words.
import { describe, expect, it } from "vitest";
import { bigNetText, gateSide, gateText, ratioText } from "./flowCard";

describe("the Flow card", () => {
  it("says which side leads the aggression, and by how much", () => {
    expect(ratioText({ buy: 15.2, sell: 10, net: 5.2, speed: 0 })).toBe("Buy 1.52× sell");
    expect(ratioText({ buy: 2, sell: 2.6, net: -0.6, speed: 0 })).toBe("Sell 1.30× buy");
    expect(ratioText({ buy: 3, sell: 0, net: 3, speed: 0 })).toBe("Buy only");
    expect(ratioText({ buy: 0, sell: 0, net: 0, speed: 0 })).toBe("No aggression yet");
  });

  it("names the side that clears the entries' gate, or says no side does", () => {
    expect(gateText({ buy: 15.2, sell: 10, net: 5.2, speed: 0 }, 1.2)).toBe("Gate 1.2× met · buy");
    expect(gateText({ buy: 10, sell: 12, net: -2, speed: 0 }, 1.2)).toBe("Gate 1.2× met · sell");
    expect(gateText({ buy: 11, sell: 10, net: 1, speed: 0 }, 1.2)).toBe("Gate 1.2× not met");
    // exactly 1.2× meets it, as the bot's `ours >= gate_min_ratio * theirs`
    expect(gateSide({ buy: 12, sell: 10, net: 2, speed: 0 }, 1.2)).toBe("buy");
    // one side only clears any ratio; nothing at all clears none
    expect(gateSide({ buy: 0, sell: 3, net: -3, speed: 0 }, 1.2)).toBe("sell");
    expect(gateSide({ buy: 0, sell: 0, net: 0, speed: 0 }, 1.2)).toBeNull();
  });

  it("the big players' net over 5 minutes", () => {
    expect(bigNetText({ prints: 2, buy: 7.5, sell: 2, net: 5.5 }, 1)).toBe("Big players ≥ 1 BTC · 5 min: net +5.50 BTC (buy 7.50 · sell 2.00)");
  });
});
