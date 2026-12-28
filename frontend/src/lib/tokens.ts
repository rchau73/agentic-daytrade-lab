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
  vwap: "#F0F3F6",
  vwapBand1: "rgba(240, 243, 246, 0.40)",
  vwapBand2: "rgba(240, 243, 246, 0.25)",
  swing: "#B48CFF",
  info: "#7AB8FF",
  warn: "#FF9F43",
  // #28: the levels behind the candles (handoff "Design tokens": wall, wall-band, flip, sigma)
  wall: "#F2C94C",
  wallBand: "#8B95A3",
  flip: "#22D3EE",
  sigma: "#B48CFF",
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
  // #396: the profile's lines (owner: POC red, VAH purple, VAL orange). Each line is at least
  // 3:1 against the surface, chart and page backgrounds and against white (WCAG 1.4.11), and the
  // three stay apart for colour-blind readers (OKLab ΔE ≥ 8, deutan); a text tag names each, so
  // colour is never the only signal. Their tags' words wear the text colour.
  poc: "#E5364F",
  vah: "#A66EFA",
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
