// #396: Swing | Day on the DOM, Swing | Day | Both on the charts, saved per DOM and per chart.
import { describe, expect, it } from "vitest";
import { chartDraws, loadChartSpan, loadDomSpan, otherSpan, saveChartSpan, saveDomSpan, SPAN_KEY } from "./profileSpan";

function memory(initial: Record<string, string> = {}): Storage & { data: Record<string, string> } {
  const data = { ...initial };
  return {
    data,
    getItem: (k: string) => data[k] ?? null,
    setItem: (k: string, v: string) => {
      data[k] = v;
    },
  } as unknown as Storage & { data: Record<string, string> };
}

describe("the profile span (#396)", () => {
  it("starts on Swing, the anchored profile, everywhere", () => {
    expect(loadDomSpan(memory(), "panel")).toBe("swing");
    expect(loadChartSpan(memory(), "5m")).toBe("swing");
    expect(loadChartSpan(undefined, "30s")).toBe("swing");
  });

  it("saves each DOM and each chart apart", () => {
    const store = memory();
    saveDomSpan(store, "panel", "day");
    saveChartSpan(store, "5m", "both");
    saveChartSpan(store, "30s", "day");
    expect(loadDomSpan(store, "panel")).toBe("day");
    expect(loadDomSpan(store, "phone")).toBe("swing");
    expect(loadChartSpan(store, "5m")).toBe("both");
    expect(loadChartSpan(store, "30s")).toBe("day");
    expect(JSON.parse(store.data[SPAN_KEY]!)).toEqual({ "dom:panel": "day", "chart:5m": "both", "chart:30s": "day" });
  });

  it("reads anything else as the default: not JSON, an unknown span, Both on a DOM", () => {
    expect(loadDomSpan(memory({ [SPAN_KEY]: "{" }), "panel")).toBe("swing");
    expect(loadChartSpan(memory({ [SPAN_KEY]: JSON.stringify({ "chart:5m": "week" }) }), "5m")).toBe("swing");
    expect(loadDomSpan(memory({ [SPAN_KEY]: JSON.stringify({ "dom:panel": "both" }) }), "panel")).toBe("swing");
    expect(loadDomSpan(memory({ [SPAN_KEY]: "[1]" }), "panel")).toBe("swing");
  });

  it("toggles the DOM, and says which profiles a chart draws", () => {
    expect(otherSpan("swing")).toBe("day");
    expect(otherSpan("day")).toBe("swing");
    expect(chartDraws("swing")).toEqual({ swing: true, day: false });
    expect(chartDraws("day")).toEqual({ swing: false, day: true });
    expect(chartDraws("both")).toEqual({ swing: true, day: true });
  });

  it("survives a storage that refuses to write", () => {
    const refusing = { getItem: () => null, setItem: () => { throw new Error("full"); } } as unknown as Storage;
    expect(() => saveDomSpan(refusing, "panel", "day")).not.toThrow();
  });
});
