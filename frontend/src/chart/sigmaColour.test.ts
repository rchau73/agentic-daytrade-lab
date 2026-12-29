// Owner, 2026-12-28: the swings and the day σ lines leave lavender (#B48CFF), since purple is the
// SMA200's alone (#416). The checks are the dataviz validator's: WCAG contrast on every background,
// and OKLab ΔE (×100) under protan and deutan (Machado 2009, severity 1) ≥ 8 and under normal
// vision ≥ 15 against every line drawn on the same chart.
import { describe, expect, it } from "vitest";
import { tokens, withAlpha } from "../lib/tokens";

const rgb = (hex: string): number[] => [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16) / 255);
const toLinear = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const linear = (hex: string) => rgb(hex).map(toLinear);

function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const [r, g, bl] = linear(hex);
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * bl!;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

const MACHADO = {
  protan: [
    [0.152286, 1.052583, -0.204868],
    [0.114503, 0.786281, 0.099216],
    [-0.003882, -0.048116, 1.051998],
  ],
  deutan: [
    [0.367322, 0.860646, -0.227968],
    [0.280085, 0.672501, 0.047413],
    [-0.01182, 0.04294, 0.968881],
  ],
} as const;

function oklab([r, g, b]: number[]): number[] {
  const l = Math.cbrt(0.4122214708 * r! + 0.5363325363 * g! + 0.0514459929 * b!);
  const m = Math.cbrt(0.2119034982 * r! + 0.6806995451 * g! + 0.1073969566 * b!);
  const s = Math.cbrt(0.0883024619 * r! + 0.2817188376 * g! + 0.6299787005 * b!);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

function deltaE(a: string, b: string, kind?: keyof typeof MACHADO): number {
  const see = (hex: string) => {
    const c = linear(hex);
    if (!kind) return c;
    return MACHADO[kind].map((row) => Math.max(0, Math.min(1, row[0] * c[0]! + row[1] * c[1]! + row[2] * c[2]!)));
  };
  const [p, q] = [oklab(see(a)), oklab(see(b))];
  return 100 * Math.hypot(p[0]! - q[0]!, p[1]! - q[1]!, p[2]! - q[2]!);
}

/** The colours drawn on a price chart beside the σ lines and the swings. */
const CHART_LINES = {
  ema9: tokens.ema9,
  sma20: tokens.sma20,
  vwap: tokens.vwap,
  sma200: tokens.sma200,
  poc: tokens.poc,
  vah: tokens.vah,
  val: tokens.val,
  profile: tokens.profile,
  profileDay: tokens.profileDay,
  shadow: tokens.shadow,
  test: tokens.test,
};

describe("the swings' and the day σ lines' colour", () => {
  it("is mint, one colour for both, and no longer purple", () => {
    expect(tokens.sigma).toBe("#64ECBC");
    expect(tokens.swing).toBe(tokens.sigma);
    expect(tokens.sigma).not.toBe("#B48CFF");
  });

  it("is 3.8:1 or more on every background, the σ lines' 50 % included", () => {
    for (const bg of [tokens.chart, tokens.surface, tokens.bg]) {
      expect(contrast(tokens.sigma, bg)).toBeGreaterThanOrEqual(3.8);
    }
    // the ±σ lines are drawn at 50 % over the chart: the blended colour against the chart
    const half = withAlpha(tokens.sigma, 0.5).match(/\d+/g)!.slice(0, 3).map(Number);
    const chart = rgb(tokens.chart).map((c) => c * 255);
    const blended = `#${half.map((c, i) => Math.round(c * 0.5 + chart[i]! * 0.5).toString(16).padStart(2, "0")).join("")}`;
    expect(contrast(blended, tokens.chart)).toBeGreaterThanOrEqual(3.8);
  });

  it.each(Object.entries(CHART_LINES))("stays apart from %s: ΔE ≥ 8 colour-blind, ≥ 15 normal", (_name, colour) => {
    expect(Math.min(deltaE(tokens.sigma, colour, "protan"), deltaE(tokens.sigma, colour, "deutan"))).toBeGreaterThanOrEqual(8);
    expect(deltaE(tokens.sigma, colour)).toBeGreaterThanOrEqual(15);
  });
});
