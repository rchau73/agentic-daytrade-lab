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
  VERSION,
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

describe("the Overview's default layouts: the Cockpit (#347)", () => {
  it("are whole and sound at every desktop width", () => {
    for (const bp of BREAKPOINTS) {
      const layout = defaultLayouts()[bp];
      expect(parseLayout(layout, layout)).toEqual(layout);
      expect(layout.map((i) => i.id).sort()).toEqual(PANELS.map((p) => p.id).sort());
    }
  });

  it("from 1280 px: the 5 min chart, the 30 s chart over the Flow card, the DOM, the two tapes", () => {
    for (const bp of ["xl", "3xl"] as const) {
      const layout = defaultLayouts()[bp];
      const [five, thirty, flow, dom, big, small] = (["chart5m", "chart30s", "flow", "dom", "big", "small"] as const).map(
        (id) => at(layout, id),
      ) as [Item, Item, Item, Item, Item, Item];
      for (const top of [five, thirty, dom, big]) expect(top.y).toBe(0);
      expect(five.x).toBe(0);
      expect(thirty.x).toBe(five.x + five.w);
      expect(flow).toMatchObject({ x: thirty.x, y: thirty.h, w: thirty.w });
      expect(dom.x).toBe(thirty.x + thirty.w);
      expect(big.x).toBe(dom.x + dom.w);
      expect(small).toMatchObject({ x: big.x, y: big.h, w: big.w });
      expect(small.x + small.w).toBe(COLS);
      // the col 1 chart is wider than col 2 (the design's 1.3 : 1); the DOM and tapes narrow
      expect(five.w).toBeGreaterThan(thirty.w);
      // #390 (owner, 2026-12-28): 4 columns from 1600 px, 5 at 1280–1599 px
      expect(dom.w).toBe(bp === "3xl" ? 4 : 5);
      // every column as tall as the 5 min chart
      for (const bottom of [flow, dom, small]) expect(bottom.y + bottom.h).toBe(five.y + five.h);
      // #350: the macro panes under the 5 min chart, as wide as it (their time axes line up)
      expect(at(layout, "macro")).toMatchObject({ x: five.x, y: five.y + five.h, w: five.w });
      expect(rowsOf(layout)).toBe(at(layout, "macro").y + at(layout, "macro").h);
    }
  });

  it("under 1280 px the columns wrap: the charts side by side, the DOM and the tapes below", () => {
    const layout = defaultLayouts().md;
    expect(at(layout, "chart30s").x).toBe(at(layout, "chart5m").w);
    const below = at(layout, "chart5m").h;
    expect(at(layout, "dom")).toMatchObject({ x: 0, y: below });
    expect(at(layout, "big")).toMatchObject({ x: at(layout, "dom").w, y: below });
  });

  it("follow the window's width; the phone keeps its stacked layout", () => {
    expect(breakpointOf(390)).toBeNull();
    expect(breakpointOf(767)).toBeNull();
    expect(breakpointOf(768)).toBe("md");
    expect(breakpointOf(1279)).toBe("md");
    expect(breakpointOf(1280)).toBe("xl");
    expect(breakpointOf(1599)).toBe("xl");
    expect(breakpointOf(1600)).toBe("3xl");
  });
});

describe("moving and resizing a panel", () => {
  it("moves by one column or row, gaps allowed, nothing else moving", () => {
    const layout = defaultLayouts().xl;
    const down = moveItem(layout, "dom", 15, 1);
    expect(at(down, "dom")).toMatchObject({ x: 15, y: 1 });
    for (const i of down) if (i.id !== "dom") expect(i).toEqual(at(layout, i.id));
  });

  it("pushes the panels it lands on down under it", () => {
    // The DOM to the left edge (the Gherkin's "the DOM moved to the left")
    const left = moveItem(defaultLayouts()["3xl"], "dom", 0, 0);
    expect(at(left, "dom")).toMatchObject({ x: 0, y: 0 });
    expect(at(left, "chart5m").y).toBe(27); // under the DOM
    expect(at(left, "chart30s").y).toBe(0); // not in the way: stays
    sound(left);
    // onto the 30 s chart: it goes under the DOM, and the Flow card under it
    const moved = moveItem(defaultLayouts()["3xl"], "dom", 10, 0);
    expect(at(moved, "chart30s").y).toBe(27);
    expect(at(moved, "flow").y).toBe(27 + 17); // pushed on by the 30 s chart
    expect(at(moved, "chart5m").y).toBe(0);
    sound(moved);
  });

  it("keeps a moved panel on the grid", () => {
    const layout = defaultLayouts()["3xl"];
    expect(at(moveItem(layout, "dom", 30, -4), "dom")).toMatchObject({ x: COLS - 4, y: 0 });
    expect(at(moveItem(layout, "chart5m", -3, 2.4), "chart5m")).toMatchObject({ x: 0, y: 2 });
  });

  it("resizes within its minimum and the grid, pushing what it now covers", () => {
    const layout = defaultLayouts()["3xl"];
    const taller = resizeItem(layout, "chart30s", 8, 20);
    expect(at(taller, "chart30s")).toMatchObject({ w: 8, h: 20 });
    expect(at(taller, "flow").y).toBe(20);
    sound(taller);
    expect(at(resizeItem(layout, "chart5m", 1, 1), "chart5m")).toMatchObject({ w: 4, h: 8 });
    expect(at(resizeItem(layout, "dom", 40, 27), "dom").w).toBe(7); // at the grid's right edge
    // the DOM and the tapes are default sizes, not fixed ones: wider, and narrower to 2 columns
    expect(at(resizeItem(layout, "dom", 5, 27), "dom").w).toBe(5);
    expect(at(resizeItem(layout, "small", 1, 15), "small").w).toBe(2);
    const wider = resizeItem(layout, "chart5m", 11, 27);
    expect(at(wider, "chart30s").y).toBe(27);
    sound(wider);
  });

  it("describes a panel's place for a screen reader", () => {
    expect(describeItem(at(defaultLayouts()["3xl"], "chart5m"))).toBe("column 1, row 1, 10 columns by 27 rows");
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
    storage.setItem(STORAGE_KEY, JSON.stringify({ version: VERSION, layouts: { ...good, "3xl": "oops" } }));
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    expect(at(loadLayouts(storage).xl, "dom").x).toBe(17); // the other widths keep theirs
    storage.setItem(STORAGE_KEY, JSON.stringify({ version: VERSION, layouts: { ...good, "3xl": [] } }));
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
  const save = (layout: unknown, version = VERSION) =>
    storage.setItem(STORAGE_KEY, JSON.stringify({ version, layouts: { "3xl": layout } }));
  const mine = () => resizeItem(moveItem(defaultLayouts()["3xl"], "dom", 0, 0), "dom", 6, 40);

  it("keeps the owner's places and sizes, in this version or a newer one", () => {
    save(mine());
    expect(loadLayouts(storage)["3xl"]).toEqual(mine());
    save(mine(), VERSION + 1); // a rolled-back deploy: migrated, not wiped
    expect(loadLayouts(storage)["3xl"]).toEqual(mine());
  });

  it("gives the Cockpit default for a layout saved before it (#347: another panel set)", () => {
    // what version 1 saved: four charts, the range, the aggression, the tapes, the DOM, manual
    const old = [
      { id: "dom", x: 0, y: 0, w: 5, h: 50 },
      { id: "chart5m", x: 5, y: 0, w: 8, h: 20 },
      { id: "chart30s", x: 13, y: 0, w: 7, h: 19 },
      { id: "chart15m", x: 5, y: 20, w: 8, h: 11 },
      { id: "chart1h", x: 13, y: 19, w: 7, h: 11 },
      { id: "range", x: 20, y: 0, w: 4, h: 10 },
      { id: "aggression", x: 20, y: 10, w: 4, h: 5 },
      { id: "big", x: 20, y: 15, w: 4, h: 15 },
      { id: "small", x: 20, y: 30, w: 4, h: 26 },
      { id: "manual", x: 5, y: 31, w: 15, h: 12 },
    ];
    storage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, layouts: { "3xl": old, xl: old, md: old } }));
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
    save(mine(), 0);
    expect(loadLayouts(storage)).toEqual(defaultLayouts());
  });

  it("gives a panel new in this deploy its default place, the others keeping theirs", () => {
    // Given a layout saved without the Flow card, the 30 s chart grown into its place
    const before = defaultLayouts()["3xl"]
      .filter((i) => i.id !== "flow")
      .map((i) => (i.id === "chart30s" ? { ...i, h: 27 } : i));
    save(before);
    const after = loadLayouts(storage)["3xl"];
    sound(after);
    // the owner's panels where they were
    for (const id of ["chart5m", "chart30s", "big", "small", "dom"] as const) {
      expect(at(after, id)).toEqual(at(before, id));
    }
    // the new panel in its default columns, under the panel that now holds its default place
    expect(at(after, "flow")).toEqual({ id: "flow", x: 10, y: 27, w: 7, h: 10 });
    // and at its default place when that is free
    save(defaultLayouts()["3xl"].filter((i) => i.id !== "flow"));
    expect(loadLayouts(storage)["3xl"]).toEqual(defaultLayouts()["3xl"]);
    expect(after.map((i) => i.id)).toEqual(PANELS.map((p) => p.id));
  });

  it("adds the macro panes (#350) under the 5 min chart to a Cockpit layout saved before them", () => {
    // Given the owner's Cockpit layout from before #350 (the same version: no bump), the 5 min
    // chart made taller
    const before = defaultLayouts()["3xl"]
      .filter((i) => i.id !== "macro")
      .map((i) => (i.id === "chart5m" ? { ...i, h: 30 } : i));
    save(before);
    const after = loadLayouts(storage)["3xl"];
    sound(after);
    for (const i of before) expect(at(after, i.id)).toEqual(i);
    expect(at(after, "macro")).toEqual({ id: "macro", x: 0, y: 30, w: 10, h: 22 });
  });

  it("drops a panel this deploy no longer has", () => {
    save([...mine(), { id: "ladder", x: 0, y: 200, w: 4, h: 4 }]);
    expect(loadLayouts(storage)["3xl"]).toEqual(mine());
  });

  it("grows a panel to a new minimum instead of discarding the layout", () => {
    // a tape saved 1 column wide at the right edge: 2 columns, moved left to stay on the grid
    const narrow = defaultLayouts()["3xl"].map((i) => (i.id === "big" ? { ...i, x: 23, w: 1 } : i));
    save(narrow);
    const after = loadLayouts(storage)["3xl"];
    sound(after);
    expect(at(after, "big")).toMatchObject({ x: 22, w: 2, y: 0, h: 12 });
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
    const over = load(good.map((i) => (i.id === "flow" ? { ...i, x: 0 } : i)));
    expect(at(over, "chart5m")).toEqual(at(good, "chart5m"));
    expect(at(over, "flow")).toMatchObject({ x: 0, y: 27 });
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
