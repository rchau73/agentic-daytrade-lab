// #390: the DOM's resizable columns: an edge moves between two columns, the next absorbs it,
// neither goes under its minimum, the widths are saved per DOM and set of columns.
import { describe, expect, it } from "vitest";
import {
  columnsOf,
  defaultPx,
  fitFont,
  measuredMins,
  minsAt,
  loadWidths,
  MIN_PX,
  moveEdge,
  resetColumn,
  saveWidths,
  toShares,
  validShares,
  WIDTHS_KEY,
  widthsKey,
} from "./domColumns";

const sum = (xs: readonly number[]) => xs.reduce((a, b) => a + b, 0);

function memoryStorage(): Pick<Storage, "getItem" | "setItem"> & { data: Record<string, string> } {
  const data: Record<string, string> = {};
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

describe("the DOM's columns", () => {
  it("are VP · Δ day | Bid | Price | Ask | memory | Right 1 | Right 2, then the lane", () => {
    expect(columnsOf("none")).toEqual(["vp", "bid", "price", "ask", "mark", "r1", "r2"]);
    expect(columnsOf("lane").at(-1)).toBe("lane");
  });

  it("default to their minimums and share the rest; the whole width, never more", () => {
    for (const variant of ["none", "lane", "compact"] as const) {
      for (const width of [120, 170, 226, 300, 600]) {
        const px = defaultPx(variant, width);
        expect(sum(px)).toBeCloseTo(width);
        if (width >= sum(columnsOf(variant).map((c) => MIN_PX[c]))) {
          columnsOf(variant).forEach((c, i) => expect(px[i]).toBeGreaterThanOrEqual(MIN_PX[c] - 1e-9));
        }
      }
    }
  });

  it("under the minimums narrow the profile and the lane first", () => {
    const columns = columnsOf("lane");
    const px = defaultPx("lane", 254); // 6 px under the minimums (260)
    const at = (id: string) => px[columns.indexOf(id as never)]!;
    expect(at("price")).toBe(MIN_PX.price);
    expect(at("r1")).toBe(MIN_PX.r1);
    expect(at("vp")).toBeLessThan(MIN_PX.vp);
    expect(at("lane")).toBeLessThan(MIN_PX.lane);
  });

  it("an edge widens its column and the next one absorbs it", () => {
    const px = [40, 40, 50, 40];
    const mins = [16, 36, 44, 36]; // the test's own minimums
    expect(moveEdge(px, 0, 4, mins)).toEqual([44, 36, 50, 40]);
    expect(moveEdge(px, 1, -4, mins)).toEqual([40, 36, 54, 40]);
    expect(sum(moveEdge(px, 2, 3, mins))).toBe(sum(px));
  });

  it("stops at either column's minimum", () => {
    const mins = [16, 36, 44, 36];
    expect(moveEdge([40, 40, 50, 40], 0, 40, mins)).toEqual([44, 36, 50, 40]); // Bid at its 36
    expect(moveEdge([40, 40, 50, 40], 0, -40, mins)).toEqual([16, 64, 50, 40]); // VP at its 16
    expect(moveEdge([16, 36, 50, 40], 0, 10, mins)).toEqual([16, 36, 50, 40]); // nothing to take
    expect(moveEdge([40, 40], 1, 10, mins)).toEqual([40, 40]); // the last column has no edge
  });

  it("a double-click puts one column back to its default, its neighbour absorbing", () => {
    const mins = [16, 36, 44, 36];
    expect(resetColumn([60, 40, 50, 40], 0, [40, 60, 50, 40], mins)).toEqual([40, 60, 50, 40]);
    expect(resetColumn([40, 40, 50, 60], 3, [40, 40, 50, 40], mins)).toEqual([40, 40, 70, 40]);
  });

  it("saves shares per DOM and per set of columns, and reads back only valid ones", () => {
    const storage = memoryStorage();
    const panel = widthsKey("panel", columnsOf("none"));
    const phone = widthsKey("phone", columnsOf("none"));
    const shares = toShares([20, 36, 44, 36, 12, 38, 38]);
    saveWidths(storage, panel, shares);
    expect(loadWidths(storage, panel, 7)?.map((s) => s.toFixed(3))).toEqual(shares.map((s) => s.toFixed(3)));
    expect(loadWidths(storage, phone, 7)).toBeNull(); // the phone's DOM keeps its own
    expect(loadWidths(storage, widthsKey("panel", columnsOf("lane")), 8)).toBeNull();
    saveWidths(storage, phone, toShares([1, 1, 1, 1, 1, 1, 1]));
    saveWidths(storage, panel, null); // Reset widths
    expect(loadWidths(storage, panel, 7)).toBeNull();
    expect(loadWidths(storage, phone, 7)).not.toBeNull();
  });

  it("refuses a saved value of the wrong shape", () => {
    expect(validShares([0.5, 0.5], 3)).toBeNull();
    expect(validShares([0.5, -0.5, 1], 3)).toBeNull();
    expect(validShares([0.2, 0.2, 0.2], 3)).toBeNull();
    expect(validShares("x", 1)).toBeNull();
    const storage = memoryStorage();
    storage.data[WIDTHS_KEY] = "not json";
    expect(loadWidths(storage, "panel:vp", 1)).toBeNull();
  });

  // the CI's Linux font is about 10 % wider than macOS's: the minimums come from the text itself
  const mac = (text: string, weight: number) => text.length * (weight >= 600 ? 7.4 : 7) - (text.includes(",") || text.includes(".") ? 3 : 0);
  const linux = (text: string, weight: number) => mac(text, weight) * 1.1;

  it("measures each number column's minimum from its widest text, with the cell's padding", () => {
    const mins = measuredMins(mac);
    expect(mins.bid).toBe(Math.ceil(5 * 7.4 - 3)); // a bold "888.8"
    expect(mins.price).toBe(Math.ceil(6 * 7.4 - 3 + 4)); // a semibold "88,888", 2 px a side
    expect(mins.r1).toBe(Math.ceil(6 * 7 - 3 + 2));
    expect(mins.mark).toBe(MIN_PX.mark); // not text: as before
    expect(measuredMins(linux).r1).toBeGreaterThan(mins.r1);
  });

  it("keeps 12 px when the minimums fit, and steps the font down by half pixels when not", () => {
    const mins = measuredMins(mac);
    const need = sum(columnsOf("none").map((c) => mins[c])) - MIN_PX.vp + 8; // the profile at its narrowest
    expect(fitFont("none", need, mins)).toBe(12);
    const wide = measuredMins(linux);
    const size = fitFont("none", need, wide);
    expect(size).toBeLessThan(12);
    expect(size % 0.5).toBe(0);
    // at that size the numbers fit the same ladder
    const at = minsAt(wide, size);
    expect(sum(columnsOf("none").map((c) => at[c])) - at.vp + 8).toBeLessThanOrEqual(need);
    expect(fitFont("none", 50, wide)).toBe(10); // never under 10 px
    expect(fitFont("none", 0, wide)).toBe(12); // not measured yet
  });
});
