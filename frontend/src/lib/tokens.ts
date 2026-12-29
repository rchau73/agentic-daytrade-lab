// The handoff's design tokens for the canvas (Lightweight Charts cannot read CSS variables).
// Keep in step with the @theme block of src/index.css.

export const tokens = {
  bg: "#0B0E14",
  surface: "#121722",
  chart: "#0E121B",
  line: "#1C2230",
  text: "#E6E8EB",
  muted: "#9AA4B2",
  up: "#26A69A",
  down: "#EF5350",
  ema9: "#3FB950",
  sma20: "#E3B341",
  // #416: the SMA200 on every chart and the DOM (owner: purple, and no other line purple). Checked
  // with the dataviz validator (dark, on the chart, surface and page backgrounds): ≥ 3.8:1 on each
  // background and 4.7:1 against white, and apart from every line drawn with it (OKLab ΔE ≥ 8
  // under protan and deutan, ≥ 15 for normal vision): EMA 9, SMA 20, VWAP, POC, VAL, VAH, the σ
  // lines and swings (then #B48CFF, ΔE 14.5), the volume profile (ΔE 9.7), shadow and test marks.
  sma200: "#9C40F8",
  vwap: "#F0F3F6",
  vwapBand1: "rgba(240, 243, 246, 0.40)",
  vwapBand2: "rgba(240, 243, 246, 0.25)",
  // Owner, 2026-12-28: no line but the SMA200 is purple, so the swings and the day σ lines left
  // lavender #B48CFF for mint #64ECBC (one colour for both, as before). The dataviz validator, dark,
  // on the page, surface and chart backgrounds: 12.2–13.1:1, and 3.9:1 at the σ lines' 50 %
  // opacity over the chart (lavender had 2.7:1). Against every line drawn with it, OKLab ΔE under
  // protan/deutan ≥ 8 and normal ≥ 15: EMA 9 17.1/17.5, SMA 20 12.9/19.2, VWAP 8.6/17.5 (the
  // closest), SMA200 35.9/45.1, POC 23.6/41.5, VAH 26.9/46.1, VAL 20.7/30.0, day profile gray
  // 14.8/19.8, anchored profile 26.4/30.0, shadow 12.9/33.9, test 17.8/35.4. No colour passes
  // against every marker too: the flip's cyan (11.4/11.9) and the case's lime (11.3/12.3) are
  // nearer, but neither is a line beside the σ lines: the flip is labelled, the case a ★.
  swing: "#64ECBC",
  info: "#7AB8FF",
  warn: "#FF9F43",
  // #28: the levels behind the candles (handoff "Design tokens": wall, wall-band, flip, sigma)
  wall: "#F2C94C",
  wallBand: "#8B95A3",
  flip: "#22D3EE",
  sigma: "#64ECBC",
  // The day's open (owner, 2026-12-18): a brighter yellow than the wall line and SMA 20.
  open: "#FFE14D",
  // #109: the bot's trades (handoff "Design tokens": entry / exit / stop)
  entry: "#4DA3FF",
  exit: "#FF9F43",
  stop: "#FF5C5C",
  // #179: defended levels and shadow trades (shadow mode: never an order, never in the books)
  shadow: "#F472B6",
  // #203: the owner's own cases ("I'd take this"), a ★ at the candle
  case: "#BEF264",
  // #227: test trades (C12: real testnet orders, in no metric), their own marker colour
  test: "#E879F9",
  // #247: the anchored volume profile (histogram, value area, POC line, node band)
  profile: "#818CF8",
  // #396: the day's volume profile beside the anchored one (the charts' "Day" and "Both")
  profileDay: "#9AA4B2",
  // #396: the profile's lines (owner: POC red, VAH pink since #416, VAL orange). Each line is at
  // least 3:1 against the surface, chart and page backgrounds and against white (WCAG 1.4.11), and
  // the three stay apart for colour-blind readers (OKLab ΔE ≥ 8, deutan); a text tag names each,
  // so colour is never the only signal. Their tags' words wear the text colour.
  // #416: VAH's pink is a deep one: a light pink (#F472B6-like) is too near the POC red and the
  // shadow pink for normal vision (ΔE 8–11 < 15). #D420B4 is ΔE 16.3 from the POC under deutan
  // (16.6 normal), 15.1 from the shadow pink, 15.5 from the SMA200, 4.0:1 on the surface and
  // 4.5:1 against white (the dataviz validator).
  poc: "#E5364F",
  vah: "#D420B4",
  val: "#D97A0B",
  // #410: the candle countdown badge: the surface at COUNTDOWN_ALPHA, its digits in `text`, the
  // last 5 s in `warn`. At 92 % the badge keeps 7:1 for both over anything drawn under it, white
  // included (`countdown.test.ts`); the issue's "about 85 %" fell to 5.6:1 for amber over white.
  countdownBg: "#121722",
} as const;

/** #410: the countdown badge's background opacity (`--color-countdown-bg` in index.css). */
export const COUNTDOWN_ALPHA = 0.92;

/** `#RRGGBB` at an opacity, for the semi-transparent volume bars. */
export function withAlpha(hex: string, alpha: number): string {
  const n = Number.parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** `#RRGGBB` at an opacity over `base`, as one opaque colour: a translucent look that hides what
 * is under it (the price scale's own tick labels, under an axis label). */
export function blend(hex: string, alpha: number, base: string = tokens.chart): string {
  const rgb = (h: string) => {
    const n = Number.parseInt(h.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  };
  const [top, under] = [rgb(hex), rgb(base)];
  const mixed = top.map((v, i) => Math.round(v * alpha + (under[i] ?? 0) * (1 - alpha)));
  return `rgb(${mixed.join(", ")})`;
}
