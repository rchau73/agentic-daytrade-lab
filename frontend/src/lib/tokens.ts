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
} as const;

/** `#RRGGBB` at an opacity, for the semi-transparent volume bars. */
export function withAlpha(hex: string, alpha: number): string {
  const n = Number.parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}
