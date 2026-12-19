import { describe, expect, it } from "vitest";
import {
  BREAKPOINTS,
  breakpointOf,
  clearLayouts,
  COLS,
  defaultLayouts,
  describe as describeItem,
  loadLayouts,
  moveItem,
  overlaps,
  PANELS,
  parseLayout,
  resizeItem,
  rowsOf,
  saveLayouts,
  STORAGE_KEY,
  type Item,
  type Layout,
  type PanelId,
} from "./layout";

function memory(): Pick<Storage, "getItem" | "setItem" | "removeItem"> {
  const data = new Map<string, string>();
  return {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => void data.set(k, v),
    removeItem: (k) => void data.delete(k),
  };
}

const at = (layout: Layout, id: PanelId): Item => layout.find((i) => i.id === id)!;

function sound(layout: Layout) {
  for (const a of layout) {
    expect(a.x).toBeGreaterThanOrEqual(0);
    expect(a.x + a.w).toBeLessThanOrEqual(COLS);
    for (const b of layout) if (a !== b) expect(overlaps(a, b)).toBe(false);
  }
}

describe("the Overview's default layouts (#156, handoff 'Layout')", () => {
  it("are whole and sound at every desktop width", () => {
    for (const bp of BREAKPOINTS) {
      const layout = defaultLayouts()[bp];
      expect(parseLayout(layout)).toEqual(layout);
      expect(layout.map((i) => i.id).sort()).toEqual(PANELS.map((p) => p.id).sort());
    }
  });

  it("put the 5 min and 30 s charts side by side and the DOM on the right from 1200 px", () => {
    for (const bp of ["xl", "3xl"] as const) {
      const layout = defaultLayouts()[bp];
      expect(at(layout, "chart5m").y).toBe(at(layout, "chart30s").y);
      expect(at(layout, "chart30s").x).toBe(at(layout, "chart5m").x + at(layout, "chart5m").w);
      const dom = at(layout, "dom");
      expect(dom.x + dom.w).toBe(COLS);
      expect(dom.y).toBe(0);
      expect(dom.y + dom.h).toBe(rowsOf(layout)); // full height
    }
    expect(at(defaultLayouts().md, "dom").w).toBe(COLS); // under everything below 1200 px
  });

  it("follow the window's width; the phone keeps its stacked layout", () => {
    expect(breakpointOf(390)).toBeNull();
    expect(breakpointOf(767)).toBeNull();
    expect(breakpointOf(768)).toBe("md");
    expect(breakpointOf(1199)).toBe("md");
    expect(breakpointOf(1200)).toBe("xl");
    expect(breakpointOf(1600)).toBe("3xl");
  });
});

describe("moving and resizing a panel", () => {
  it("moves by one column or row, gaps allowed, nothing else moving", () => {
    const layout = defaultLayouts().xl;
    const down = moveItem(layout, "dom", 18, 1);
    expect(at(down, "dom")).toMatchObject({ x: 18, y: 1 });
    for (const i of down) if (i.id !== "dom") expect(i).toEqual(at(layout, i.id));
  });

  it("pushes the panels it lands on down under it", () => {
    // The DOM to the left edge (the Gherkin's "the DOM moved to the left")
    const moved = moveItem(defaultLayouts()["3xl"], "dom", 0, 0);
    expect(at(moved, "dom")).toMatchObject({ x: 0, y: 0 });
    expect(at(moved, "chart5m").y).toBe(56); // under the DOM
    expect(at(moved, "chart15m").y).toBe(56 + 19); // pushed on by the 5 min chart
    expect(at(moved, "chart30s").y).toBe(0); // not in the way: stays
    sound(moved);
  });

  it("keeps a moved panel on the grid", () => {
    const layout = defaultLayouts()["3xl"];
    expect(at(moveItem(layout, "dom", 30, -4), "dom")).toMatchObject({ x: COLS - 5, y: 0 });
    expect(at(moveItem(layout, "chart5m", -3, 2.4), "chart5m")).toMatchObject({ x: 0, y: 2 });
  });

  it("resizes within its minimum and the grid, pushing what it now covers", () => {
    const layout = defaultLayouts()["3xl"];
    const taller = resizeItem(layout, "chart5m", 7, 25);
    expect(at(taller, "chart5m")).toMatchObject({ w: 7, h: 25 });
    expect(at(taller, "chart15m").y).toBe(25);
    sound(taller);
    expect(at(resizeItem(layout, "chart5m", 1, 1), "chart5m")).toMatchObject({ w: 4, h: 8 });
    expect(at(resizeItem(layout, "dom", 40, 56), "dom").w).toBe(5); // at the grid's right edge
    const wider = resizeItem(layout, "chart5m", 10, 19);
    expect(at(wider, "chart30s").y).toBe(19);
    sound(wider);
  });

  it("describes a panel's place for a screen reader", () => {
    expect(describeItem(at(defaultLayouts()["3xl"], "chart5m"))).toBe("column 1, row 1, 7 columns by 19 rows");
  });
});

describe("the saved layout (localStorage, versioned key)", () => {
  it("survives a reload, per width", () => {
    const storage = memory();
    const layouts = defaultLayouts();
    layouts["3xl"] = moveItem(layouts["3xl"], "dom", 0, 0);
    saveLayouts(storage, layouts);
    const loaded = loadLayouts(storage);
    expect(at(loaded["3xl"], "dom")).toMatchObject({ x: 0, y: 0 });
    expect(loaded.xl).toEqual(defaultLayouts().xl);
  });

  it("falls back to the default for a bad, old or unreadable layout", () => {
    const storage = memory();
    const good = defaultLayouts();
    good.xl = moveItem(good.xl, "dom", 17, 0);
    const bad = (bp: string, layout: unknown) =>
      storage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, layouts: { ...good, [bp]: layout } }));

    bad("3xl", good["3xl"].slice(1)); // a panel missing
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    expect(at(loadLayouts(storage).xl, "dom").x).toBe(17); // the other widths keep theirs
    bad("3xl", [...good["3xl"].slice(1), { ...good["3xl"][0], id: "chart30s" }]); // twice
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    bad("3xl", good["3xl"].map((i) => (i.id === "dom" ? { ...i, x: 0 } : i))); // on another panel
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    bad("3xl", good["3xl"].map((i) => (i.id === "dom" ? { ...i, w: 1 } : i))); // under its minimum
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    bad("3xl", good["3xl"].map((i) => (i.id === "dom" ? { ...i, x: 20 } : i))); // off the grid
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    bad("3xl", good["3xl"].map((i) => (i.id === "dom" ? { ...i, y: 0.5 } : i))); // not a cell
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    bad("3xl", good["3xl"].map((i) => (i.id === "dom" ? { ...i, id: "ladder" } : i))); // unknown panel
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);

    // an older format, or no format at all
    storage.setItem(STORAGE_KEY, JSON.stringify({ version: 0, layouts: good }));
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
    storage.setItem(STORAGE_KEY, JSON.stringify(good));
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
    storage.setItem(STORAGE_KEY, "{oops");
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
    expect(loadLayouts(undefined)).toEqual(defaultLayouts());
  });

  it("is removed by Reset layout", () => {
    const storage = memory();
    const layouts = defaultLayouts();
    layouts["3xl"] = moveItem(layouts["3xl"], "dom", 0, 0);
    saveLayouts(storage, layouts);
    expect(clearLayouts(storage)).toEqual(defaultLayouts());
    expect(storage.getItem(STORAGE_KEY)).toBeNull();
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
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
    expect(() => saveLayouts(refusing, defaultLayouts())).not.toThrow();
    expect(clearLayouts(refusing)).toEqual(defaultLayouts());
  });
});
