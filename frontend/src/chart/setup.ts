// Each chart's `ChartSetup`, by its timeframe: one place says which chart draws what.
import type { Timeframe } from "../schema";
import type { ChartSetup } from "./controller";

/** The bar interval, in seconds. */
export const STEP: Record<Timeframe, number> = { "30s": 30, "5m": 300, "15m": 900, "1h": 3600 };
/** How much each chart opens on, in seconds (handoff: 1 h, 6 h, 1 day, 5 days). */
export const OPEN_SPAN: Record<Timeframe, number> = {
  "30s": 3600,
  "5m": 6 * 3600,
  "15m": 24 * 3600,
  "1h": 5 * 24 * 3600,
};
/** The charts that draw the anchored volume profile (#247, #257): the 5 min and 30 s charts, the
 * same profile on both; never the 15 min or 1 h charts. */
export const PROFILE_TIMEFRAMES: readonly Timeframe[] = ["5m", "30s"];

export function drawsProfile(tf: Timeframe): boolean {
  return PROFILE_TIMEFRAMES.includes(tf);
}

/** The charts the owner trades on by hand (#270): Shift/Alt + click, the lines to drag, the X;
 * never the 15 min or 1 h charts. */
export const MANUAL_TIMEFRAMES: readonly Timeframe[] = ["5m", "30s"];

export function drawsManual(tf: Timeframe): boolean {
  return MANUAL_TIMEFRAMES.includes(tf);
}

/** The charts with the delta pane under their volume and RSI 14 panes: the 5 min and 30 s
 * charts. #416: the 15 min and 1 h charts have the volume and RSI 14 panes, not the delta. */
export const DELTA_TIMEFRAMES: readonly Timeframe[] = ["5m", "30s"];

export function drawsDelta(tf: Timeframe): boolean {
  return DELTA_TIMEFRAMES.includes(tf);
}

/** The setup `PriceChart` builds its chart with; `panes` and `signals` come from the page. */
export function chartSetup(tf: Timeframe, panes: boolean, signals: boolean): ChartSetup {
  return {
    panes,
    delta: panes && drawsDelta(tf),
    seconds: tf === "30s",
    signals,
    openSpan: OPEN_SPAN[tf],
    step: STEP[tf],
    name: tf,
    profile: drawsProfile(tf),
    manual: drawsManual(tf),
  };
}
