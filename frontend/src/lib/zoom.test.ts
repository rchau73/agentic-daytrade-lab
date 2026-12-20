import { describe, expect, it, vi } from "vitest";
import { debounce, debouncedSave } from "./debounce";
import { loadView, onZoomReset, parseView, resetZoom, restorePlan, saveView, STORAGE_KEY, type ChartView } from "./zoom";

function memory(): Pick<Storage, "getItem" | "setItem" | "removeItem"> {
  const data = new Map<string, string>();
  return {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => void data.set(k, v),
    removeItem: (k) => void data.delete(k),
  };
}

const following: ChartView = { barSpacing: 18.5, follow: true, rightOffset: 4, from: null, to: null, price: { auto: true } };
const parked: ChartView = {
  barSpacing: 9,
  follow: false,
  rightOffset: 0,
  from: 1_000_000,
  to: 1_036_000,
  price: { auto: false, from: 98_000, to: 99_500 },
};

describe("each chart's zoom, remembered on this device (#218)", () => {
  it("Scenario: I zoomed the 5 min chart; after a reload the same zoom is back", () => {
    const storage = memory();
    saveView(storage, "5m", following);
    saveView(storage, "30s", parked);
    expect(loadView(storage, "5m")).toEqual(following);
    expect(loadView(storage, "30s")).toEqual(parked); // each chart its own
    expect(loadView(storage, "1h")).toBeNull(); // never zoomed: its opening span
  });

  it("ignores a bad or unreadable save (the chart opens on its default span)", () => {
    expect(parseView(null)).toBeNull();
    expect(parseView({ ...following, barSpacing: 0 })).toBeNull();
    expect(parseView({ ...following, barSpacing: "wide" })).toBeNull();
    expect(parseView({ ...following, follow: undefined })).toBeNull();
    expect(parseView({ ...parked, from: parked.to })).toBeNull(); // parked without its times
    // a bad price range is read as automatic, the zoom kept
    expect(parseView({ ...parked, price: { auto: false, from: 2, to: 1 } })?.price).toEqual({ auto: true });
    const storage = memory();
    storage.setItem(STORAGE_KEY, "{oops");
    expect(loadView(storage, "5m")).toBeNull();
    expect(loadView(undefined, "5m")).toBeNull();
  });

  it("never throws when the storage refuses", () => {
    const refusing = {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("full");
      },
      removeItem: () => {
        throw new Error("denied");
      },
    };
    expect(() => saveView(refusing, "5m", following)).not.toThrow();
    expect(loadView(refusing, "5m")).toBeNull();
    expect(() => resetZoom(refusing)).not.toThrow();
  });

  it("is forgotten by Reset layout, which tells every chart", () => {
    const storage = memory();
    saveView(storage, "5m", following);
    const heard = vi.fn();
    const stop = onZoomReset(heard);
    resetZoom(storage);
    expect(heard).toHaveBeenCalledTimes(1);
    expect(loadView(storage, "5m")).toBeNull();
    stop();
    resetZoom(storage);
    expect(heard).toHaveBeenCalledTimes(1);
  });
});

describe("putting a saved zoom back (#218)", () => {
  it("Scenario: a chart following the live edge keeps following, at its zoom", () => {
    expect(restorePlan(following, 0, 2_000_000)).toEqual({ kind: "edge", barSpacing: 18.5, rightOffset: 4 });
  });

  it("puts a parked chart back on its times while they are loaded", () => {
    expect(restorePlan(parked, 900_000, 2_000_000)).toEqual({ kind: "range", from: 1_000_000, to: 1_036_000 });
  });

  it("falls back to the same zoom at the live edge when the parked times are no longer loaded", () => {
    expect(restorePlan(parked, 1_010_000, 2_000_000)).toEqual({ kind: "edge", barSpacing: 9, rightOffset: 4 });
  });
});

describe("debounced saves (#218)", () => {
  const fake = () => {
    let pending: (() => void) | null = null;
    return {
      timers: { set: (fn: () => void) => ((pending = fn), 1), clear: () => void (pending = null) },
      fire: () => pending?.(),
    };
  };

  it("writes once, after the last change", () => {
    const { timers, fire } = fake();
    const fn = vi.fn();
    const d = debounce(fn, 300, timers);
    d.call();
    d.call();
    d.call();
    expect(fn).not.toHaveBeenCalled();
    fire();
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("flushes a pending write at once, and cancels one", () => {
    vi.useFakeTimers();
    try {
      const write = vi.fn();
      const saver = debouncedSave(write, 300);
      saver.save(1);
      saver.save(2);
      saver.flush();
      expect(write).toHaveBeenCalledExactlyOnceWith(2);
      saver.flush(); // nothing pending
      expect(write).toHaveBeenCalledTimes(1);
      saver.save(3);
      saver.cancel();
      vi.advanceTimersByTime(1000);
      expect(write).toHaveBeenCalledTimes(1);
      saver.save(4);
      vi.advanceTimersByTime(300);
      expect(write).toHaveBeenLastCalledWith(4);
    } finally {
      vi.useRealTimers();
    }
  });
});
