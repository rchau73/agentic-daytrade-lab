// The Performance page's chart (#155): the accumulated P&L over a zero baseline, the coin
// balance as a second line on the left scale, and a marker per closed trade with its tooltip.
// The server sends the points already bucketed; this draws them (ADR 0008).
import { useEffect, useRef, useState } from "react";
import {
  BaselineSeries,
  createChart,
  createSeriesMarkers,
  CrosshairMode,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { PerformanceData } from "../schema";
import { chartLabel, series, tradeFees, tradeLine, tradeMarkers, tradesAt, type Tone } from "../lib/performance";
import { crosshairTime, tickMark } from "../lib/time";
import { tokens, withAlpha } from "../lib/tokens";
import { navigate } from "../lib/route";
import { reviewUrl } from "../lib/tradeReview";

const MARKER_COLOR: Record<Tone, string> = {
  gain: tokens.up,
  loss: tokens.down,
  flat: tokens.muted,
  unknown: tokens.muted,
};

interface Tip {
  /** Where the tooltip's left edge goes, kept inside the chart. */
  left: number;
  y: number;
  lines: string[];
}

export function PerformanceChart({ data, className }: { data: PerformanceData; className: string }) {
  const box = useRef<HTMLDivElement>(null);
  const chartRef = useRef<{
    chart: IChartApi;
    pnl: ISeriesApi<"Baseline">;
    balance: ISeriesApi<"Line">;
    markers: ISeriesMarkersPluginApi<Time>;
  } | null>(null);
  const dataRef = useRef(data);
  const [tip, setTip] = useState<Tip | null>(null);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const chart = createChart(element, {
      autoSize: true,
      layout: {
        background: { color: tokens.chart },
        textColor: tokens.muted,
        fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
        fontSize: 11,
        attributionLogo: true,
      },
      grid: { vertLines: { color: tokens.line }, horzLines: { color: tokens.line } },
      crosshair: { mode: CrosshairMode.Normal },
      localization: { timeFormatter: crosshairTime(false) },
      rightPriceScale: { borderColor: tokens.line },
      leftPriceScale: { visible: true, borderColor: tokens.line },
      timeScale: { borderColor: tokens.line, timeVisible: true, rightOffset: 2, tickMarkFormatter: tickMark },
    });
    // The balance first, so the P&L line and its markers are drawn over it.
    const balance = chart.addSeries(LineSeries, {
      priceScaleId: "left",
      color: tokens.info,
      lineWidth: 1,
      lineStyle: LineStyle.Dotted,
      title: "Balance",
      priceLineVisible: false,
      priceFormat: { type: "price", precision: 8, minMove: 0.00000001 },
    });
    const pnl = chart.addSeries(BaselineSeries, {
      baseValue: { type: "price", price: 0 },
      topLineColor: tokens.up,
      topFillColor1: withAlpha(tokens.up, 0.18),
      topFillColor2: withAlpha(tokens.up, 0.02),
      bottomLineColor: tokens.down,
      bottomFillColor1: withAlpha(tokens.down, 0.02),
      bottomFillColor2: withAlpha(tokens.down, 0.18),
      lineWidth: 2,
      title: "P&L",
      priceLineVisible: false,
    });
    pnl.createPriceLine({
      price: 0,
      color: tokens.muted,
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: "0",
    });
    const markers = createSeriesMarkers(pnl, []);
    chart.subscribeCrosshairMove((param) => {
      const time = typeof param.time === "number" ? param.time : null;
      const found = time === null ? [] : tradesAt(dataRef.current, time);
      if (!param.point || found.length === 0) {
        setTip(null);
        return;
      }
      const left = Math.max(4, Math.min(param.point.x + 12, element.clientWidth - 344));
      setTip({
        left,
        y: param.point.y,
        lines: [
          ...found.flatMap((t) => [tradeLine(t, dataRef.current.asset), tradeFees(t)]),
          "Click to see it on the 5 min and 30 s charts",
        ],
      });
    });
    // #321: a click on a trade's marker opens the Overview frozen on that trade (Back returns here)
    chart.subscribeClick((param) => {
      const id = param.hoveredInfo?.objectId ?? param.hoveredObjectId;
      const time = typeof param.time === "number" ? param.time : null;
      const found =
        dataRef.current.trades.find((t) => t.trade_id === id) ??
        (time === null ? undefined : tradesAt(dataRef.current, time)[0]);
      if (found) navigate(reviewUrl({ trade: found.trade_id, day: found.day }));
    });
    chartRef.current = { chart, pnl, balance, markers };
    return () => {
      chart.remove();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    dataRef.current = data;
    const drawn = chartRef.current;
    if (!drawn) return;
    const lines = series(data);
    const coin = data.unit === "btc";
    drawn.pnl.applyOptions({
      title: `P&L ${coin ? data.asset : "USD"}`,
      priceFormat: coin ? { type: "price", precision: 8, minMove: 0.00000001 } : { type: "price", precision: 2, minMove: 0.01 },
    });
    drawn.balance.applyOptions({ title: `Balance ${data.asset}` });
    drawn.pnl.setData(lines.pnl.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    drawn.balance.setData(lines.balance.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    drawn.markers.setMarkers(
      tradeMarkers(data).map((m) => ({
        time: m.time as UTCTimestamp,
        position: m.position,
        shape: m.shape,
        color: MARKER_COLOR[m.tone],
        text: m.text,
        id: m.id,
      })),
    );
    drawn.chart.timeScale().fitContent();
  }, [data]);

  const first = data.points[0];
  const last = data.points.at(-1);
  return (
    <div className={`relative overflow-hidden rounded-[var(--radius-chart)] ${className}`}>
      <div
        ref={box}
        className="absolute inset-0"
        role="img"
        aria-label={chartLabel(data)}
        data-testid="performance-chart"
        data-points={data.points.length}
        data-first={first?.time ?? ""}
        data-first-pnl={first?.pnl ?? ""}
        data-last={last?.time ?? ""}
        data-markers={data.trades.length}
      />
      {tip && (
        <div
          role="tooltip"
          data-testid="performance-tip"
          className="pointer-events-none absolute z-10 max-w-[340px] rounded-md border border-line bg-surface px-2 py-1 text-[12px] text-text shadow"
          style={{ left: tip.left, top: Math.max(tip.y - 40, 4) }}
        >
          {tip.lines.map((line, i) => (
            <div key={`${i} ${line}`} className={i % 2 === 1 ? "text-muted" : ""}>
              {line}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
