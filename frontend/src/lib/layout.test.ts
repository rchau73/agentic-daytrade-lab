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
      expect(parseLayout(layout, layout)).toEqual(layout);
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

  it("falls back to the default only for an unreadable layout", () => {
    const storage = memory();
    const good = defaultLayouts();
    good.xl = moveItem(good.xl, "dom", 17, 0);
    storage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, layouts: { ...good, "3xl": "oops" } }));
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    expect(at(loadLayouts(storage).xl, "dom").x).toBe(17); // the other widths keep theirs
    storage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, layouts: { ...good, "3xl": [] } }));
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    storage.setItem(STORAGE_KEY, JSON.stringify(good)); // not this format at all
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
    storage.setItem(STORAGE_KEY, "{oops");
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
    expect(loadLayouts(undefined)).toEqual(defaultLayouts());
  });
});

describe("migrating a saved layout after a deploy (#218)", () => {
  const storage = memory();
  const save = (layout: unknown, version = 1) =>
    storage.setItem(STORAGE_KEY, JSON.stringify({ version, layouts: { "3xl": layout } }));
  const mine = () => resizeItem(moveItem(defaultLayouts()["3xl"], "dom", 0, 0), "dom", 6, 40);

  it("keeps the owner's places and sizes, whatever the version", () => {
    save(mine());
    expect(loadLayouts(storage)["3xl"]).toEqual(mine());
    save(mine(), 0); // an older format: migrated, not wiped
    expect(loadLayouts(storage)["3xl"]).toEqual(mine());
  });

  it("gives a panel new in this deploy its default place, the others keeping theirs", () => {
    // Given a layout saved before the "aggression" panel existed, the panel under it moved up
    const before = defaultLayouts()["3xl"]
      .filter((i) => i.id !== "aggression")
      .map((i) => (i.id === "big" ? { ...i, y: 10 } : i));
    save(before);
    const after = loadLayouts(storage)["3xl"];
    sound(after);
    // the owner's panels where they were
    for (const id of ["chart5m", "chart30s", "chart15m", "chart1h", "range", "big", "small", "dom"] as const) {
      expect(at(after, id)).toEqual(at(before, id));
    }
    // the new panel in its default columns, under the panel that now holds its default place
    expect(at(after, "aggression")).toEqual({ id: "aggression", x: 14, y: 25, w: 5, h: 5 });
    // and at its default place when that is free
    save(defaultLayouts()["3xl"].filter((i) => i.id !== "aggression"));
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    expect(after.map((i) => i.id)).toEqual(PANELS.map((p) => p.id));
  });

  it("drops a panel this deploy no longer has", () => {
    save([...mine(), { id: "ladder", x: 0, y: 200, w: 4, h: 4 }]);
    expect(loadLayouts(storage)["3xl"]).toEqual(mine());
  });

  it("grows a panel to a new minimum instead of discarding the layout", () => {
    // #182 made the DOM 5 columns at least; a DOM saved 4 wide at the right edge
    const narrow = defaultLayouts()["3xl"].map((i) => (i.id === "dom" ? { ...i, x: 20, w: 4 } : i));
    save(narrow);
    const after = loadLayouts(storage)["3xl"];
    sound(after);
    expect(at(after, "dom")).toMatchObject({ x: 19, w: 5, y: 0, h: 56 });
    expect(at(after, "chart5m")).toEqual(at(narrow, "chart5m"));
    // under its minimum height too
    save(defaultLayouts()["3xl"].map((i) => (i.id === "dom" ? { ...i, h: 2 } : i)));
    expect(at(loadLayouts(storage)["3xl"], "dom").h).toBe(8);
  });

  it("mends a bad save instead of discarding it", () => {
    const good = defaultLayouts()["3xl"];
    const load = (layout: unknown) => {
      save(layout);
      const out = loadLayouts(storage)["3xl"];
      sound(out);
      expect(out.map((i) => i.id)).toEqual(PANELS.map((p) => p.id));
      return out;
    };
    // twice: the first copy kept
    expect(at(load([...good, { ...at(good, "chart5m"), y: 300 }]), "chart5m")).toEqual(at(good, "chart5m"));
    // on another panel: the later one pushed down under it, the first kept
    const over = load(good.map((i) => (i.id === "range" ? { ...i, x: 0 } : i)));
    expect(at(over, "chart5m")).toEqual(at(good, "chart5m"));
    expect(at(over, "range")).toMatchObject({ x: 0, y: 19 });
    // not on whole cells, or not a panel at all: that one takes its default place
    expect(at(load(good.map((i) => (i.id === "dom" ? { ...i, y: 0.5 } : i))), "dom")).toEqual(at(good, "dom"));
    expect(load([null, 3, ...good])).toEqual(good);
  });
});

describe("the saved layout, reset", () => {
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
