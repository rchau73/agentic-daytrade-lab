// The Overview's "Flow state" chip (#325): the open trade's side, or both when flat, the evidence
// on hover, stale and missing readings said as such. Rendered without a page.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { FlowStateNow, FlowStateReading } from "../schema";
import { FlowStateView } from "./FlowStateChip";
import { changeReason, changeText, chipText, evidenceTitle, shownReadings } from "../lib/flowState";

function reading(direction: "buy" | "sell", state: FlowStateReading["state"], evidence: string[]): FlowStateReading {
  return {
    direction,
    state,
    score: state === "against" ? -0.76 : 0.05,
    evidence,
    at: "2026-12-27T09:24:59.000Z",
    effective_usd: [-100_000, -562_000, -400_000],
    net_usd: -750_000,
    price_change: 10,
    absorption: state === "against",
    dom_bias: null,
    against_growing: false,
    spike: false,
  };
}

const NOW: FlowStateNow = {
  asset: "BTC",
  as_of: "2026-12-27T09:25:00.200Z",
  newest_end: "2026-12-27T09:25:00.000Z",
  stale: false,
  buy: reading("buy", "neutral", ["price +10.0 in 15 s, net -750k USD"]),
  sell: reading("sell", "against", ["price +10.0 in 15 s, net -750k USD", "absorption: net sell 750k USD in 15 s with price +10.0"]),
};

const render = (props: Parameters<typeof FlowStateView>[0]) => renderToStaticMarkup(createElement(FlowStateView, props));

describe("Scenario: the flow state chip on the Overview", () => {
  it("shows only the open trade's side, with its evidence on hover", () => {
    const html = render({ now: NOW, openSide: "sell", failed: false });
    expect(html).toContain('data-testid="flow-state-sell"');
    expect(html).not.toContain('data-testid="flow-state-buy"');
    expect(html).toContain("Short · Against");
    expect(html).toContain("absorption: net sell 750k USD in 15 s with price +10.0");
    expect(html).toContain("open trade");
    expect(html).not.toContain("flow-state-stale");
  });

  it("shows both sides when flat", () => {
    const html = render({ now: NOW, openSide: null, failed: false });
    expect(html).toContain("Long · Neutral");
    expect(html).toContain("Short · Against");
    expect(html).toContain("flat: both sides");
  });

  it("says stale, waiting or not refreshed, and a missing reading is a dash, not a state", () => {
    expect(render({ now: { ...NOW, stale: true }, openSide: "buy", failed: false })).toContain(">stale<");
    expect(render({ now: null, openSide: null, failed: false })).toContain(">waiting<");
    expect(render({ now: NOW, openSide: null, failed: true })).toContain(">not refreshed<");
    const missing = render({ now: { ...NOW, buy: null }, openSide: "buy", failed: false });
    expect(missing).toContain("Long · —");
    expect(missing).toContain("no reading (too few flow seconds known)");
  });
});

describe("the flow state's text", () => {
  it("picks the readings and words the hover", () => {
    expect(shownReadings(NOW, "buy").map((r) => r.side)).toEqual(["buy"]);
    expect(shownReadings(null, null)).toEqual([
      { side: "buy", reading: null },
      { side: "sell", reading: null },
    ]);
    expect(chipText("sell", NOW.sell)).toBe("Short · Against");
    const title = evidenceTitle("sell", NOW.sell, true);
    expect(title.split("\n")[0]).toBe("Short: Against (score -0.76)");
    expect(title).toContain("stale: the newest flow second is older than 1.5 s");
    expect(title).toContain("shadow: no order reads it");
  });

  it("words a journaled change for the event log", () => {
    const change = {
      time: "2026-12-27T09:24:00.000Z",
      at: null,
      direction: "sell" as const,
      state: "turning" as const,
      previous: "neutral" as const,
      score: -0.3,
      evidence: ["a", "b"],
      target: 49_765,
      stop: 49_870.5,
      reward_pts: 40,
      risk_pts: 65,
      rr: 0.62,
    };
    expect(changeText(change)).toBe("Flow turning (was neutral) · rr 0.62");
    expect(changeReason(change)).toBe("a; b");
    expect(changeText({ ...change, previous: null, rr: null })).toBe("Flow turning");
    expect(changeReason({ ...change, evidence: [] })).toBeNull();
  });
});
