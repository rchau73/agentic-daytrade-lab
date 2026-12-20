// One small multiple of "BTC and markets" (#217): BTC's 30-day (solid) and 90-day (dashed)
// correlation with one market, on a fixed −1…+1 scale with the regime lines at ±0.5. The server
// sends the points; this draws them (ADR 0008). The same scale in every multiple, so they compare.
import { useEffect, useRef } from "react";
import { createChart, CrosshairMode, LineSeries, LineStyle, type UTCTimestamp } from "lightweight-charts";
import type { MarketSeries } from "../schema";
import { chartLabel, lines } from "../lib/markets";
import { tokens } from "../lib/tokens";

export const CORR_COLORS = { c30: tokens.info, c90: tokens.wall } as const;

const FIXED_RANGE = () => ({ priceRange: { minValue: -1, maxValue: 1 } });

export function CorrelationChart({ series }: { series: MarketSeries }) {
  const box = useRef<HTMLDivElement>(null);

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
      grid: { vertLines: { visible: false }, horzLines: { color: tokens.line } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: tokens.line },
      timeScale: { borderColor: tokens.line },
      handleScroll: false,
      handleScale: false,
    });
    const format = { type: "price" as const, precision: 2, minMove: 0.01 };
    const c90 = chart.addSeries(LineSeries, {
      color: CORR_COLORS.c90,
      lineWidth: 2,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: true,
      priceFormat: format,
      autoscaleInfoProvider: FIXED_RANGE,
    });
    const c30 = chart.addSeries(LineSeries, {
      color: CORR_COLORS.c30,
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
      priceFormat: format,
      autoscaleInfoProvider: FIXED_RANGE,
    });
    for (const price of [0.5, -0.5]) {
      c30.createPriceLine({ price, color: tokens.muted, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: "" });
    }
    c30.createPriceLine({ price: 0, color: tokens.line, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: false, title: "" });
    const data = lines(series);
    c30.setData(data.c30.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    c90.setData(data.c90.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [series]);

  return (
    <div className="relative h-[140px] overflow-hidden rounded-[var(--radius-chart)]">
      <div
        ref={box}
        className="absolute inset-0"
        role="img"
        aria-label={chartLabel(series)}
        data-testid={`markets-chart-${series.id}`}
        data-points={series.points.length}
      />
    </div>
  );
}
