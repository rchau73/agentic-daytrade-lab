// One macro pane's chart (#350): its series on the panes' common 5-minute grid, the market's
// closed spans shaded, a right Y axis, and (the last pane only) the X axis in BRT. It follows the
// 5 min chart's span and crosshair (lib/timeSync.ts) and has no scroll or zoom of its own.
import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  createChart,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  type IChartApi,
  type ISeriesApi,
  type SeriesType,
  type UTCTimestamp,
} from "lightweight-charts";
import type { MacroPane, MacroSeries } from "../schema";
import { candleData, closedData, lineData, MACRO_STEP_S } from "../lib/macro";
import { crosshairTime, tickMark } from "../lib/time";
import { logicalAtTime, onCrosshair, onRange, publishCrosshair, sharedRange, type SharedRange } from "../lib/timeSync";
import { tokens, withAlpha } from "../lib/tokens";

/** Each series' colour (the theme's tokens), by its key. */
export const MACRO_COLORS: Record<string, string> = {
  DVOL: tokens.sigma,
  VIX: tokens.warn,
  US02Y: tokens.info,
  US05Y: tokens.wall,
  US10Y: tokens.flip,
  IBIT: tokens.info,
  FBTC: tokens.profile,
};

/** The span shown before the 5 min chart says its own: its opening 6 h. */
const OPEN_SPAN_S = 6 * 3600;

interface Drawn {
  key: string;
  api: ISeriesApi<SeriesType>;
  values: Map<number, number>;
}

export function MacroChart({
  pane,
  series,
  slots,
  axis,
  label,
}: {
  pane: MacroPane;
  series: readonly MacroSeries[];
  /** The panes' common grid (UTC seconds). */
  slots: readonly number[];
  /** The X axis (BRT) under this pane: the last one. */
  axis: boolean;
  label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const drawn = useRef<Drawn[]>([]);
  const closedRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const slotsRef = useRef<readonly number[]>(slots);
  /** Frame the pane on the 5 min chart's span now (after new data too). */
  const reframe = useRef<() => void>(() => undefined);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const chart = createChart(element, {
      autoSize: true,
      layout: {
        background: { color: tokens.chart },
        textColor: tokens.muted,
        fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
        fontSize: 10,
        attributionLogo: false,
      },
      grid: { vertLines: { color: tokens.line }, horzLines: { color: tokens.line } },
      crosshair: { mode: CrosshairMode.Normal },
      localization: { timeFormatter: crosshairTime(false) },
      rightPriceScale: { borderColor: tokens.line, scaleMargins: { top: 0.12, bottom: 0.08 } },
      timeScale: {
        visible: axis,
        borderColor: tokens.line,
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: tickMark,
        fixLeftEdge: false,
        fixRightEdge: false,
      },
      handleScroll: false,
      handleScale: false,
    });
    chartRef.current = chart;
    // the market's closed hours: a band on a hidden scale of its own, behind the lines
    closedRef.current = chart.addSeries(HistogramSeries, {
      priceScaleId: "closed",
      color: withAlpha(tokens.muted, 0.12),
      priceLineVisible: false,
      lastValueVisible: false,
      base: 0,
    });
    chart.priceScale("closed").applyOptions({ visible: false, scaleMargins: { top: 0, bottom: 0 } });

    const follow = (range: SharedRange | null) => {
      const grid = slotsRef.current;
      const first = grid[0];
      const last = grid.at(-1);
      if (first === undefined || last === undefined) return;
      const span = range ?? { from: last - OPEN_SPAN_S, to: last + MACRO_STEP_S, scaleWidth: 0 };
      if (span.scaleWidth > 0) chart.priceScale("right").applyOptions({ minimumWidth: span.scaleWidth });
      chart.timeScale().setVisibleLogicalRange({
        from: logicalAtTime(span.from, first, MACRO_STEP_S),
        to: logicalAtTime(span.to, first, MACRO_STEP_S),
      });
    };
    const stopRange = onRange(follow);
    const me = `macro-${pane}`;
    const stopCrosshair = onCrosshair((time, from) => {
      if (from === me) return;
      const target = time === null ? undefined : drawn.current.find((d) => d.values.has(time));
      const value = time === null || !target ? undefined : target.values.get(time);
      if (time === null || !target || value === undefined) chart.clearCrosshairPosition();
      else chart.setCrosshairPosition(value, time as UTCTimestamp, target.api);
    });
    // the owner's pointer on this pane moves the other panes' crosshairs (not the 5 min chart's)
    chart.subscribeCrosshairMove((param) => {
      if (!param.sourceEvent) return;
      publishCrosshair(typeof param.time === "number" ? param.time : null, me);
    });
    reframe.current = () => follow(sharedRange());
    return () => {
      stopRange();
      stopCrosshair();
      chart.remove();
      chartRef.current = null;
      drawn.current = [];
      reframe.current = () => undefined;
    };
  }, [pane, axis]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    slotsRef.current = slots;
    for (const d of drawn.current) chart.removeSeries(d.api);
    drawn.current = [];
    closedRef.current?.setData(
      closedData(series, slots, withAlpha(tokens.muted, 0.12)).map((p) => ({ ...p, time: p.time as UTCTimestamp })),
    );
    for (const s of series) {
      if (s.source === null) continue;
      const color = MACRO_COLORS[s.key] ?? tokens.text;
      const precision = s.pane === "dxy" || s.pane === "yields" || s.source === "synthetic" ? 3 : 2;
      const values = new Map<number, number>();
      let api: ISeriesApi<SeriesType>;
      if (s.kind === "volume") {
        api = chart.addSeries(HistogramSeries, {
          color: withAlpha(color, 0.75),
          priceFormat: { type: "volume" },
          priceLineVisible: false,
          lastValueVisible: true,
          title: s.label,
        });
        const data = lineData(s, slots);
        api.setData(data.map((p) => ({ ...p, time: p.time as UTCTimestamp })));
        for (const p of data) if (p.value !== undefined) values.set(p.time, p.value);
      } else if (s.pane === "dxy") {
        api = chart.addSeries(CandlestickSeries, {
          upColor: tokens.up,
          downColor: tokens.down,
          borderUpColor: tokens.up,
          borderDownColor: tokens.down,
          wickUpColor: tokens.up,
          wickDownColor: tokens.down,
          priceFormat: { type: "price", precision, minMove: 10 ** -precision },
          priceLineVisible: false,
        });
        const data = candleData(s, slots);
        api.setData(data.map((p) => ({ ...p, time: p.time as UTCTimestamp })));
        for (const p of data) if (p.close !== undefined) values.set(p.time, p.close);
      } else {
        api = chart.addSeries(LineSeries, {
          color,
          lineWidth: 2,
          priceFormat: { type: "price", precision, minMove: 10 ** -precision },
          priceLineVisible: false,
          lastValueVisible: true,
          crosshairMarkerVisible: true,
          title: s.pane === "yields" ? s.label.replace("US ", "") : "",
        });
        const data = lineData(s, slots);
        api.setData(data.map((p) => ({ ...p, time: p.time as UTCTimestamp })));
        for (const p of data) if (p.value !== undefined) values.set(p.time, p.value);
      }
      drawn.current.push({ key: s.key, api, values });
    }
    reframe.current();
  }, [series, slots]);

  return (
    <div
      ref={box}
      className="absolute inset-0"
      role="img"
      aria-label={label}
      data-testid={`macro-chart-${pane}`}
      data-series={series.filter((s) => s.source !== null).length}
    />
  );
}
