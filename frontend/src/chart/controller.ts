/// <reference types="vite/client" />
// One Lightweight Charts chart: candles, indicators, swing markers, the volume and RSI 14 panes
// (#416: on every chart), and on the 5 min and 30 s charts the delta pane (handoff "Charts").
//
// Drawing order, back to front, is the order series are added to a pane:
//   1. wall ranges, walls, gamma flip, day σ (#28: the `LevelsPrimitive`, attached to the candles
//      in the "bottom" layer, under every series), the VWAP σ bands
//   2. the candles
//   3. VWAP, SMA200 (#416, purple), SMA 20, EMA 9
//   4. markers (swings; #30: signals, trades and the stop; #136: only on the 5 min and 30 s charts)
//   5. #179: the defended levels (every chart) and the shadow trades (5 min and 30 s), the
//      `ShadowPrimitive` in the "top" layer
// #247, #257: on the 5 min and 30 s charts, the anchored volume profile (`VolumeProfilePrimitive`,
// "bottom" layer, under the candles): the histogram at the right edge, the POC line, the node band.
// #396: and the UTC day's profile, a second `VolumeProfilePrimitive` in its own tint, as the
// chart's span says (Swing, Day or Both); each with its POC, VAH and VAL lines, the day's dashed.
// #203: the owner's cases are markers too (a ★ at the candle, every chart, the "My cases"
// switch), and a click on the chart picks a candle for "I'd take this".
// #218: the zoom (bar spacing, live edge or parked times, price scale) is remembered per chart
// (`lib/zoom`), saved 300 ms after the owner stops zooming or scrolling, and put back on load,
// after a reconnect's history reload, and cleared by "Reset layout".
import {
  CandlestickSeries,
  createChart,
  createSeriesMarkers,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  LineType,
  TickMarkType,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type LineWidth,
  type SeriesMarker,
  type SeriesType,
  type Time,
  type TimeScaleOptions,
  type UTCTimestamp,
} from "lightweight-charts";
import type { Levels, Series, Trades } from "../lib/market";
import type { CaseData, ShadowDay, TradeTargetChange, VolumeProfileData } from "../schema";
import { caseMarkers, caseTooltips } from "../lib/cases";
import type { Switches, WallSet } from "../lib/switches";
import { crosshairTime, tickMark } from "../lib/time";
import { tokens } from "../lib/tokens";
import { formatPrice, LINE_KEYS, swingMarkers, toPoint, type LineKey } from "./chartData";
import { buildLevels, wallsOf, type LevelsModel } from "./levels";
import { LevelsPrimitive } from "./levelsPrimitive";
import { buildShadow, shadowTooltips, type ShadowModel } from "./shadow";
import { ShadowPrimitive, type ShadowSelection } from "./shadowPrimitive";
import { buildProfile, profileSlots, type AnchorMark, type ProfileModel } from "./volumeProfile";
import { DAY_PROFILE_ID, PROFILE_ID, VolumeProfilePrimitive, type DrawnLine } from "./volumeProfilePrimitive";
import { chartDraws, DEFAULT_CHART_SPAN, type ChartSpan } from "../lib/profileSpan";
import { markerTooltips, stopLines, tradeMarkers, type StopPoint } from "./trades";
import { FlowLabelsPrimitive } from "./flowLabelsPrimitive";
import type { FlowFlag } from "../lib/flowLabels";
import { reviewStopLines, targetLines } from "./reviewLines";
import { ManualPrimitive, type ManualHit, type ManualModel } from "./manualPrimitive";
import { BotPrimitive, EMPTY_BOT, type BotModel } from "./botPrimitive";
import { ManualGestures, type Keys, type ManualHandlers, type ManualInput } from "./manualGestures";
import { debounce } from "../lib/debounce";
import { publishCrosshair, publishRange, timeAtLogical } from "../lib/timeSync";
import { withRoom } from "../lib/countdown";
import {
  EDGE_OFFSET,
  loadView,
  onZoomReset,
  restorePlan,
  SAVE_DELAY_MS,
  saveView,
  type ChartView,
} from "../lib/zoom";

export interface ChartSetup {
  /** The volume and RSI 14 panes (#416: every chart). */
  panes: boolean;
  /** The delta pane under them (the 5 min and 30 s charts, `setup.ts`). */
  delta: boolean;
  /** Seconds on the time axis (the 30 s chart). */
  seconds: boolean;
  /** The bot's signals, entries, exits and stop lines (#136: the 5 min and 30 s charts only;
   * the 15 min and 1 h charts keep candles, indicators, swings and levels). */
  signals: boolean;
  /** How much the chart opens on, in seconds (handoff: 6 h, 1 h, 1 day, 5 days). */
  openSpan: number;
  /** The bar interval, in seconds. */
  step: number;
  /** The anchored volume profile (#247): the 5 min and 30 s charts only (#257, `setup.ts`). */
  profile?: boolean;
  /** #270: the manual desk's lines and gestures (Shift/Alt + click, drag, X): the 5 min and
   * 30 s charts only (`setup.ts`). */
  manual?: boolean;
  /** #321: the trade review's window (UTC seconds). The chart opens on it, never loads or saves
   * the remembered zoom, draws the stops and targets as they rested over the trade and adds each
   * fill's reason to its tooltip. Absent: the live chart, as before. */
  review?: { from: number; to: number };
  /** A name for the browser tests' hook (`window.__adlCharts[name]`), and the key its zoom is
   * remembered under (#218). */
  name: string;
}

/** What the browser tests read from a chart: where a price and a time are drawn, the pixel
 * there, and what the levels primitive draws. Tiny and read-only, so it stays in the build. */
export interface ChartProbe {
  point(time: number, price: number): { x: number; y: number } | null;
  pixel(x: number, y: number): number[];
  /** Many pixels from one screenshot (a screenshot is the whole chart: one per pixel is slow). */
  pixels(points: readonly (readonly [number, number])[]): number[][];
  paneWidth(): number;
  /** The last candle drawn and the visible time range's end (the playback follows them). */
  drawn(): { last: number | null; visibleTo: number | null };
  /** The chart's drawn size in px (#156: it follows its panel). */
  size(): { width: number; height: number };
  levels(): LevelsModel;
  /** The edge markers the last frame drew. */
  edges(): string[];
  /** The prices at the price pane's top and bottom edges. */
  priceRange(): { top: number; bottom: number } | null;
  /** The labels the chart's own options give a time (UTC seconds): the crosshair's, and the
   * axis' for a day tick and a time tick (#114: BRT). */
  timeLabels(time: number): { crosshair: string; day: string; time: string };
  /** The bot's trade markers and stop lines as drawn (#109): each stop line's priced points. */
  trades(): {
    markers: {
      time: number;
      text: string;
      shape: string;
      position: string;
      color: string;
      /** The price the marker points at (#153); null for one placed by its bar. */
      price: number | null;
      /** Its tooltip, as hovering it shows. */
      tooltip: string | null;
    }[];
    stops: { time: number; price: number }[][];
    /** #321: the review's target lines, each step's priced points; empty on a live chart. */
    targets: { title: string; points: { time: number; price: number }[] }[];
  };
  /** The defended levels and shadow trades as drawn (#179); empty with the "Shadow" switch off. */
  shadow(): ShadowModel;
  /** The detection selected in the DOM's event strip (#182), as drawn: a band and a time line. */
  shadowSelection(): ShadowSelection | null;
  /** The tooltip hovering an object of the chart shows (a marker, a level), by its id. */
  tooltip(id: string): string | null;
  /** The owner's cases as drawn (#203): each ★'s bar time, position and tooltip. */
  cases(): { id: string; time: number; text: string; position: string; tooltip: string | null }[];
  /** Pick the candle at a time, as a click on the chart does (#203). */
  pick(time: number): void;
  /** The chart's zoom as it would be saved (#218): bar spacing, live edge or parked, price scale. */
  view(): ChartView | null;
  /** The anchored volume profile as drawn (#247); empty on the 15 min and 1 h charts (#257) or
   * with its switch off. */
  volumeProfile(): ProfileModel;
  /** Where the profile's anchor line was last drawn (#257): at x, off the "left" or "right" edge,
   * or null (nothing drawn). */
  volumeProfileAnchor(): AnchorMark;
  /** #396: the day's profile as drawn; empty when the span is "Swing" or the switch is off. */
  dayVolumeProfile(): ProfileModel;
  /** #396: the profiles' POC, VAH and VAL lines as drawn (y in the pane, dashed for the day's). */
  volumeProfileLines(): { swing: DrawnLine[]; day: DrawnLine[] };
  /** #270: the manual desk as drawn (lines, the preview, the line dragged), where each line and
   * X was drawn, and the keys held; null on a chart without manual trading. */
  manual(): (ManualModel & { hits: ManualHit[]; keys: Keys; dragging: string | null }) | null;
  /** The bot's own trade as drawn (its position, stops, targets and resting entries), read only;
   * null on a chart without it (15 min, 1 h). */
  bot(): BotModel | null;
  /** #326: the owner's flow labels as flagged on the time axis (a review chart only), each with
   * the x it is drawn at (null: off the chart). */
  flowFlags(): (FlowFlag & { x: number | null })[];
  /** #410: the price scale's width and the time axis' height, px (the countdown badge keeps clear
   * of both), and the room kept right of the last bar for it. */
  axes(): { scaleWidth: number; axisHeight: number; room: number };
  /** #416: each indicator line as drawn: its colour, width, pane, whether shown, how many points
   * have a value and the last value (null: none). */
  lines(): Record<LineKey, { color: string; width: number; pane: number; visible: boolean; points: number; last: number | null }>;
  /** #416: each pane's series titles, top to bottom ("" for an untitled series), and its height. */
  panes(): { titles: string[]; height: number }[];
}

/** The test hook is there in a dev build, or with `?test` in the URL (the browser tests). */
const PROBE =
  import.meta.env.MODE !== "production" || new URLSearchParams(window.location.search).has("test");

declare global {
  interface Window {
    __adlCharts?: Record<string, ChartProbe>;
  }
}

const LINE_STYLE: Record<LineKey, { color: string; width: LineWidth; style: LineStyle }> = {
  vwap_p2: { color: tokens.vwapBand2, width: 1, style: LineStyle.LargeDashed },
  vwap_m2: { color: tokens.vwapBand2, width: 1, style: LineStyle.LargeDashed },
  vwap_p1: { color: tokens.vwapBand1, width: 1, style: LineStyle.Dashed },
  vwap_m1: { color: tokens.vwapBand1, width: 1, style: LineStyle.Dashed },
  vwap: { color: tokens.vwap, width: 1, style: LineStyle.Solid },
  sma20: { color: tokens.sma20, width: 2, style: LineStyle.Solid },
  sma200: { color: tokens.sma200, width: 2, style: LineStyle.Solid },
  ema9: { color: tokens.ema9, width: 2, style: LineStyle.Solid },
  rsi14: { color: tokens.info, width: 1, style: LineStyle.Solid },
};

/** Which switch shows each line. */
const LINE_SWITCH: Record<LineKey, keyof Switches | null> = {
  vwap_p2: "vwapBands",
  vwap_m2: "vwapBands",
  vwap_p1: "vwapBands",
  vwap_m1: "vwapBands",
  vwap: null, // always on (owner, 2026-12-18)
  sma20: null,
  sma200: null,
  ema9: null,
  rsi14: null,
};

/** The price pane's format: "98,561.0" (BTC-PERPETUAL's tick is 0.5). The price scale takes the
 * format of the pane's first series, which is a VWAP σ band (drawn behind the candles), so every
 * series of the price pane carries the candles' format and the scale reads as the candles do. */
const PRICE_FORMAT = { type: "custom", formatter: formatPrice, minMove: 0.1 } as const;

/** The owner's own zoom and scroll gestures on a chart (#218). */
const TOUCH_EVENTS = ["wheel", "pointerdown", "pointerup", "touchstart", "touchend", "dblclick"] as const;

/** This device's storage, if the browser gives one. */
function storage(): Storage | undefined {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

/** #410: the room kept right of the last bar for the candle countdown badge, in px, until the
 * badge has measured itself (`setEdgeRoom`). */
export const BADGE_ROOM_PX = 120;

const PRICE_PANE = 0;
const VOLUME_PANE = 1;
const RSI_PANE = 2;
const DELTA_PANE = 3;

export class ChartController {
  private readonly chart: IChartApi;
  private readonly candles: ISeriesApi<"Candlestick">;
  private readonly lines = new Map<LineKey, ISeriesApi<"Line">>();
  private readonly volume: ISeriesApi<"Histogram"> | null = null;
  private readonly delta: ISeriesApi<"Histogram"> | null = null;
  private readonly markers: ISeriesMarkersPluginApi<Time>;
  private readonly levels: LevelsPrimitive;
  private readonly shadow: ShadowPrimitive;
  private shadowData: ShadowDay | null = null;
  private shadowTips = new Map<string, string>();
  private readonly profile: VolumeProfilePrimitive | null = null;
  /** #396: the UTC day's profile, beside or instead of the anchored one. */
  private readonly dayProfile: VolumeProfilePrimitive | null = null;
  private dayProfileData: VolumeProfileData | null = null;
  private profileSpan: ChartSpan = DEFAULT_CHART_SPAN;
  /** The profiles were last drawn before the first bars (so not at all): draw them when bars come. */
  private profileWaiting = true;
  private readonly manualLines: ManualPrimitive | null = null;
  /** The bot's own trade lines (5 min and 30 s), read only, under the manual ones. */
  private readonly botLines: BotPrimitive | null = null;
  /** #326: the owner's flow labels, on a review chart only. */
  private readonly flowLabels: FlowLabelsPrimitive | null = null;
  private botModel: BotModel = EMPTY_BOT;
  private readonly gestures: ManualGestures | null = null;
  private profileData: VolumeProfileData | null = null;
  private levelsData: Levels | null = null;
  private wallSet: WallSet = "today";
  private tradesData: Trades | null = null;
  private readonly stopSeries: ISeriesApi<"Line">[] = [];
  private drawnMarkers: SeriesMarker<Time>[] = [];
  private tooltips = new Map<string, string>();
  private casesData: readonly CaseData[] = [];
  private caseTips = new Map<string, string>();
  private onPick: ((time: number) => void) | null = null;
  private drawnStops: { time: number; price: number }[][] = [];
  /** #321: the reviewed trade's target changes and close; null on a live chart. */
  private reviewData: { targets: readonly TradeTargetChange[]; closedAt: number | null } | null = null;
  private readonly targetSeries: ISeriesApi<"Line">[] = [];
  private drawnTargets: { title: string; points: { time: number; price: number }[] }[] = [];
  private price: number | null = null;
  private switches: Switches | null = null;
  private revision = -1;
  private framed = false;
  /** #410: the px right of the last bar the countdown badge needs (`setEdgeRoom`). */
  private room = BADGE_ROOM_PX;
  private bars: Series["bars"] = [];
  /** #218: the owner zoomed or scrolled this chart since its view was last set, so its changes
   * are saved; a chart only moved by new bars or a reset saves nothing. */
  private touched = false;
  private readonly saver = debounce(() => this.saveView(), SAVE_DELAY_MS);
  private readonly stopListening: () => void;

  constructor(container: HTMLElement, private readonly setup: ChartSetup) {
    this.chart = createChart(container, {
      // The library's own ResizeObserver → resize: the chart follows its box, and so its panel
      // on the Overview's grid (#156), keeping its series, levels and markers.
      autoSize: true,
      layout: {
        background: { color: tokens.chart },
        textColor: tokens.muted,
        fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
        fontSize: 11,
        panes: { separatorColor: tokens.line, separatorHoverColor: tokens.line },
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: tokens.line },
        horzLines: { color: tokens.line },
      },
      crosshair: { mode: CrosshairMode.Normal },
      // The data stays in UTC seconds (the candles' boundaries are UTC); only the labels are in
      // BRT (#114): the crosshair's and the time axis'.
      localization: { timeFormatter: crosshairTime(setup.seconds) },
      rightPriceScale: { borderColor: tokens.line },
      timeScale: {
        borderColor: tokens.line,
        timeVisible: true,
        secondsVisible: setup.seconds,
        rightOffset: EDGE_OFFSET,
        // #410: the room right of the last bar is in px (the countdown badge's width), kept as
        // the owner zooms; the bars' `rightOffset` above only counts when it is unset
        rightOffsetPixels: BADGE_ROOM_PX,
        tickMarkFormatter: tickMark,
        // #322: a review's bars keep their places while it plays (they fill the window, as from
        // the start); live, a new bar moves the chart on when the last bar is in sight.
        shiftVisibleRangeOnNewBar: !setup.review,
      },
    });

    // 1. the VWAP σ bands, behind the candles
    for (const key of ["vwap_p2", "vwap_m2", "vwap_p1", "vwap_m1"] as const) this.addLine(key);
    // 2. the candles
    this.candles = this.chart.addSeries(
      CandlestickSeries,
      {
        upColor: tokens.up,
        downColor: tokens.down,
        borderUpColor: tokens.up,
        borderDownColor: tokens.down,
        wickUpColor: tokens.up,
        wickDownColor: tokens.down,
        priceFormat: PRICE_FORMAT,
      },
      PRICE_PANE,
    );
    this.levels = new LevelsPrimitive(setup.step);
    this.candles.attachPrimitive(this.levels);
    // #247: the volume profile, under the candles too, placed on x as the levels are
    if (setup.profile) {
      this.profile = new VolumeProfilePrimitive((time) => this.levels.xOf(time));
      this.candles.attachPrimitive(this.profile);
      this.dayProfile = new VolumeProfilePrimitive((time) => this.levels.xOf(time), "day");
      this.candles.attachPrimitive(this.dayProfile);
    }
    // 3. the lines over them
    for (const key of ["vwap", "sma200", "sma20", "ema9"] as const) this.addLine(key);
    // 4. the markers
    this.markers = createSeriesMarkers(this.candles, []);
    // 5. the defended levels and shadow trades (#179), placed on x as the levels are
    this.shadow = new ShadowPrimitive((time) => this.levels.xOf(time));
    this.candles.attachPrimitive(this.shadow);
    // #326: the owner's flow labels, flags on the time axis of a review chart
    if (setup.review) {
      this.flowLabels = new FlowLabelsPrimitive((time) => this.levels.xOf(time));
      this.candles.attachPrimitive(this.flowLabels);
    }
    // the bot's own trade lines (read only), under the manual desk's
    if (setup.manual && setup.signals) {
      this.botLines = new BotPrimitive();
      this.candles.attachPrimitive(this.botLines);
    }
    // #270: the manual desk's lines over everything, and its gestures
    if (setup.manual) {
      this.manualLines = new ManualPrimitive();
      this.candles.attachPrimitive(this.manualLines);
      this.gestures = new ManualGestures(container, this.chart, this.candles, this.manualLines, () =>
        this.chart.paneSize(PRICE_PANE),
      );
    }
    // A marker's tooltip while the pointer is on it: a signal's rule (#122), an order's fill (#153),
    // a defended level's reason and a shadow order (#179).
    this.chart.subscribeCrosshairMove((param) => {
      const id = param.hoveredInfo?.objectId ?? param.hoveredObjectId;
      const text = typeof id === "string" ? this.tooltipOf(id) : undefined;
      const host = this.chart.chartElement();
      if (host.title !== (text ?? "")) host.title = text ?? "";
    });

    // #203: a click picks its candle (the bar under the pointer) for "I'd take this".
    this.chart.subscribeClick((param) => {
      if (typeof param.time === "number") this.onPick?.(param.time);
    });

    if (setup.panes) {
      this.volume = this.chart.addSeries(
        HistogramSeries,
        { priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false, title: "Vol BTC" },
        VOLUME_PANE,
      );
      const rsi = this.addLine("rsi14", RSI_PANE);
      for (const level of [70, 50, 30]) {
        rsi.createPriceLine({
          price: level,
          color: tokens.muted,
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: false,
          title: String(level),
        });
      }
      if (setup.delta) {
        this.delta = this.chart.addSeries(
          HistogramSeries,
          { lastValueVisible: false, priceLineVisible: false, title: "Delta BTC" },
          DELTA_PANE,
        );
      }
      const panes = this.chart.panes();
      panes[PRICE_PANE]?.setStretchFactor(5);
      for (const i of [VOLUME_PANE, RSI_PANE, DELTA_PANE]) panes[i]?.setStretchFactor(1);
    }
    // #218: the owner's own zoom and scroll (wheel, drag, pinch, a double click on a scale) mark
    // the chart touched; then every change of its range is saved, debounced.
    for (const type of TOUCH_EVENTS) container.addEventListener(type, this.touch, { capture: true, passive: true });
    const onRange = () => {
      if (this.touched) this.saver.call();
    };
    this.chart.timeScale().subscribeVisibleLogicalRangeChange(onRange);
    // #350: the live 5 min chart leads the macro panes under it: its span and its crosshair
    const leads = setup.name === "5m" && !setup.review;
    const share = () => this.shareRange();
    const shareCrosshair = (param: { time?: unknown }) =>
      publishCrosshair(typeof param.time === "number" ? param.time : null, "5m");
    if (leads) {
      this.chart.timeScale().subscribeVisibleLogicalRangeChange(share);
      this.chart.subscribeCrosshairMove(shareCrosshair);
    }
    const unsubscribeReset = onZoomReset(() => this.resetView());
    // a reload right after a zoom still keeps it
    const flush = () => this.saver.flush();
    window.addEventListener("pagehide", flush);
    this.stopListening = () => {
      window.removeEventListener("pagehide", flush);
      for (const type of TOUCH_EVENTS) container.removeEventListener(type, this.touch, { capture: true });
      this.chart.timeScale().unsubscribeVisibleLogicalRangeChange(onRange);
      if (leads) {
        this.chart.timeScale().unsubscribeVisibleLogicalRangeChange(share);
        this.chart.unsubscribeCrosshairMove(shareCrosshair);
      }
      unsubscribeReset();
    };
    if (PROBE) window.__adlCharts = { ...window.__adlCharts, [setup.name]: this.probe() };
  }

  /** #350: the times at the chart's edges (its right offset included) and its price scale's
   * width, for the macro panes to line up with. */
  private shareRange(): void {
    const logical = this.chart.timeScale().getVisibleLogicalRange();
    const last = this.bars.at(-1)?.time;
    if (!logical || last === undefined) return;
    const lastIndex = this.bars.length - 1;
    publishRange({
      from: timeAtLogical(logical.from, lastIndex, last, this.setup.step),
      to: timeAtLogical(logical.to, lastIndex, last, this.setup.step),
      scaleWidth: this.chart.priceScale("right").width(),
    });
  }

  private readonly touch = () => {
    this.touched = true;
    this.saver.call();
  };

  /** The chart's zoom now (#218); null before it has a size and bars. */
  private currentView(): ChartView | null {
    const scale = this.chart.timeScale();
    const logical = scale.getVisibleLogicalRange();
    const width = scale.width();
    if (!logical || width <= 0 || this.bars.length === 0) return null;
    // The library's visible range spans width / barSpacing − 1 bars.
    const barSpacing = width / (logical.to - logical.from + 1);
    const rightOffset = scale.scrollPosition();
    // The last bar in sight: a new bar moves the chart on (the library's own rule).
    const follow = rightOffset >= -0.5;
    const times = follow ? null : scale.getVisibleRange();
    if (!follow && !times) return null;
    const price = this.chart.priceScale("right");
    const range = price.options().autoScale ? null : price.getVisibleRange();
    return {
      barSpacing,
      follow,
      rightOffset: follow ? rightOffset : 0,
      from: times ? (times.from as number) : null,
      to: times ? (times.to as number) : null,
      price: range ? { auto: false, from: range.from, to: range.to } : { auto: true },
    };
  }

  private saveView(): void {
    if (this.setup.review) return; // #321: a review never changes the remembered zoom
    const view = this.currentView();
    if (view) saveView(storage(), this.setup.name, view);
  }

  /** Put a view back: the time scale as `restorePlan` says, then the price scale. */
  private applyView(view: ChartView): void {
    const first = this.bars[0]?.time;
    const last = this.bars.at(-1)?.time;
    if (first === undefined || last === undefined) return;
    const scale = this.chart.timeScale();
    const plan = restorePlan(view, first, last);
    if (plan.kind === "range") {
      scale.setVisibleRange({ from: plan.from as UTCTimestamp, to: plan.to as UTCTimestamp });
    } else {
      scale.applyOptions({ barSpacing: plan.barSpacing });
      // #410: never less room than the countdown badge needs (a zoom saved before it, 4 bars)
      scale.scrollToPosition(Math.max(plan.rightOffset, this.room / plan.barSpacing), false);
    }
    const price = this.chart.priceScale("right");
    if (view.price.auto) {
      price.setAutoScale(true);
    } else {
      price.setAutoScale(false);
      price.setVisibleRange({ from: view.price.from, to: view.price.to });
    }
  }

  /** The opening span (handoff: 6 h, 1 h, 1 day, 5 days back from the last bar; a review's
   * window), price automatic, and #410 the countdown badge's room right of it. */
  private frameDefault(): void {
    const last = this.bars.at(-1)?.time;
    if (last === undefined) return;
    const span = this.setup.review ?? { from: last - this.setup.openSpan, to: last };
    const scale = this.chart.timeScale();
    const from = scale.timeToIndex(span.from as UTCTimestamp, true);
    const to = scale.timeToIndex(span.to as UTCTimestamp, true);
    const width = scale.width() || this.chart.chartElement().clientWidth;
    if (from === null || to === null || to < from) {
      scale.setVisibleRange({ from: span.from as UTCTimestamp, to: span.to as UTCTimestamp });
    } else {
      scale.setVisibleLogicalRange(withRoom({ from, to }, width, this.room));
    }
    this.chart.priceScale("right").setAutoScale(true);
  }

  /** #410: the countdown badge's width plus its margins, in px: the room it needs right of the
   * last bar. A live chart at its live edge moves to keep it; a parked one, or a review (its bars
   * keep their places), takes it at its next framing. */
  setEdgeRoom(px: number): void {
    if (!(px > 0) || Math.abs(px - this.room) < 1) return;
    this.room = px;
    const following = this.chart.timeScale().scrollPosition() >= -0.5;
    if (!this.framed || (!this.setup.review && following)) {
      this.chart.timeScale().applyOptions({ rightOffsetPixels: px });
    }
  }

  /** #410: where the countdown badge goes: the price scale's width (right) and the time axis'
   * height (bottom), in px from the chart's bottom-right corner. */
  badgeInsets(): { right: number; bottom: number } {
    return { right: this.chart.priceScale("right").width(), bottom: this.chart.timeScale().height() };
  }

  /** "Reset layout" (#218): back to the opening span; nothing saved until the owner zooms again. */
  private resetView(): void {
    this.saver.cancel();
    this.touched = false;
    if (this.framed) this.frameDefault();
  }

  private pixelsAt(points: readonly (readonly [number, number])[]): number[][] {
    const shot = this.chart.takeScreenshot();
    const scale = shot.width / this.chart.chartElement().clientWidth;
    const context = shot.getContext("2d");
    return points.map(([x, y]) => {
      const data = context?.getImageData(Math.round(x * scale), Math.round(y * scale), 1, 1);
      return data ? [...data.data] : [];
    });
  }

  private probe(): ChartProbe {
    return {
      point: (time, price) => {
        const x = this.levels.xOf(time);
        const y = this.candles.priceToCoordinate(price);
        return x === null || y === null ? null : { x, y };
      },
      pixel: (x, y) => this.pixelsAt([[x, y]])[0] ?? [],
      pixels: (points) => this.pixelsAt(points),
      paneWidth: () => this.chart.paneSize(PRICE_PANE).width,
      drawn: () => {
        const last = this.candles.data().at(-1);
        const range = this.chart.timeScale().getVisibleRange();
        return { last: last ? (last.time as number) : null, visibleTo: range ? (range.to as number) : null };
      },
      size: () => {
        const host = this.chart.chartElement();
        return { width: host.clientWidth, height: host.clientHeight };
      },
      levels: () => this.levels.drawn(),
      edges: () => this.levels.edges(),
      priceRange: () => {
        const top = this.candles.coordinateToPrice(0);
        const bottom = this.candles.coordinateToPrice(this.chart.paneSize(PRICE_PANE).height);
        return top === null || bottom === null ? null : { top, bottom };
      },
      timeLabels: (time) => {
        const { localization, timeScale } = this.chart.options();
        const { tickMarkFormatter } = timeScale as TimeScaleOptions;
        const t = time as UTCTimestamp;
        const tick = (type: TickMarkType) => tickMarkFormatter?.(t, type, localization.locale) ?? "";
        return {
          crosshair: localization.timeFormatter?.(t) ?? "",
          day: tick(TickMarkType.DayOfMonth),
          time: tick(TickMarkType.Time),
        };
      },
      trades: () => ({
        markers: this.drawnMarkers
          .filter((m) => m.text && !String(m.id ?? "").startsWith("case-"))
          .map((m) => ({
            time: m.time as number,
            text: m.text ?? "",
            shape: m.shape,
            position: m.position,
            color: m.color,
            price: m.price ?? null,
            tooltip: (m.id === undefined ? undefined : this.tooltips.get(m.id)) ?? null,
          })),
        stops: this.drawnStops,
        targets: this.drawnTargets,
      }),
      shadow: () => this.shadow.drawn(),
      shadowSelection: () => this.shadow.selected(),
      tooltip: (id) => this.tooltipOf(id) ?? null,
      cases: () =>
        this.drawnMarkers
          .filter((m) => String(m.id ?? "").startsWith("case-"))
          .map((m) => ({
            id: String(m.id),
            time: m.time as number,
            text: m.text ?? "",
            position: m.position,
            tooltip: this.caseTips.get(String(m.id)) ?? null,
          })),
      pick: (time) => this.onPick?.(time),
      view: () => this.currentView(),
      volumeProfile: () => this.profile?.drawn() ?? buildProfile(null, false),
      volumeProfileAnchor: () => this.profile?.drawnAnchor() ?? null,
      dayVolumeProfile: () => this.dayProfile?.drawn() ?? buildProfile(null, false, "day"),
      volumeProfileLines: () => ({ swing: this.profile?.drawnLines() ?? [], day: this.dayProfile?.drawnLines() ?? [] }),
      bot: () => this.botLines?.drawn() ?? null,
      flowFlags: () => (this.flowLabels?.drawn() ?? []).map((flag) => ({ ...flag, x: this.levels.xOf(flag.time) })),
      lines: () => {
        const out: Partial<ReturnType<ChartProbe["lines"]>> = {};
        for (const [key, series] of this.lines) {
          const options = series.options();
          const valued = series.data().flatMap((p) => ("value" in p ? [p.value] : []));
          out[key] = {
            color: options.color,
            width: options.lineWidth,
            pane: series.getPane().paneIndex(),
            visible: options.visible,
            points: valued.length,
            last: valued.at(-1) ?? null,
          };
        }
        return out as ReturnType<ChartProbe["lines"]>;
      },
      panes: () =>
        this.chart.panes().map((pane) => ({
          titles: pane.getSeries().map((s) => s.options().title),
          height: pane.getHeight(),
        })),
      manual: () => {
        if (!this.manualLines || !this.gestures) return null;
        const state = this.gestures.state();
        return { ...this.manualLines.drawn(), hits: this.manualLines.drawnHits(), keys: state.keys, dragging: state.dragging };
      },
      axes: () => {
        const insets = this.badgeInsets();
        return { scaleWidth: insets.right, axisHeight: insets.bottom, room: this.room };
      },
    };
  }

  private tooltipOf(id: string): string | undefined {
    if (id === PROFILE_ID) return this.profile?.drawn().tooltip || undefined;
    if (id === DAY_PROFILE_ID) return this.dayProfile?.drawn().tooltip || undefined;
    return this.tooltips.get(id) ?? this.shadowTips.get(id) ?? this.caseTips.get(id);
  }

  /** Where a click on the chart reports the candle it picked (#203); null: nowhere. */
  setOnPick(handler: ((time: number) => void) | null): void {
    this.onPick = handler;
  }

  /** #270: the manual desk's lines and what the gestures may do. */
  syncManual(input: ManualInput): void {
    this.gestures?.sync(input);
  }

  /** The bot's own trade lines, as the "Trades" switch says. */
  syncBot(model: BotModel): void {
    this.botModel = model;
    this.drawBot();
  }

  private drawBot(): void {
    this.botLines?.setModel((this.switches?.trades ?? true) ? this.botModel : EMPTY_BOT);
  }

    setManualHandlers(handlers: ManualHandlers | null): void {
    this.gestures?.setHandlers(handlers);
  }

  /** The owner's cases (#203): a ★ at each case's bar, as the "My cases" switch says. */
  syncCases(cases: readonly CaseData[]): void {
    if (cases === this.casesData) return;
    this.casesData = cases;
    this.drawMarkers();
  }

  private addLine(key: LineKey, pane = PRICE_PANE): ISeriesApi<"Line"> {
    const style = LINE_STYLE[key];
    const series = this.chart.addSeries(
      LineSeries,
      {
        color: style.color,
        lineWidth: style.width,
        lineStyle: style.style,
        lastValueVisible: key === "rsi14",
        priceLineVisible: false,
        crosshairMarkerVisible: false,
        title: key === "rsi14" ? "RSI 14" : "",
        ...(pane === PRICE_PANE ? { priceFormat: PRICE_FORMAT } : {}),
      },
      pane,
    );
    this.lines.set(key, series);
    return series;
  }

  /** Draw the series' changes: everything after a reset, else only the last two bars. */
  sync(series: Series): void {
    if (series.revision === this.revision) return;
    const full = series.reset || this.revision < 0 || this.bars.length === 0;
    this.revision = series.revision;
    this.bars = series.bars;
    this.levels.setTimes(series.bars.map((b) => b.time));
    this.price = series.bars.findLast((b) => b.candle)?.candle?.close ?? null;
    this.levels.setContext(this.price, this.levelsData?.sigma ?? null);
    const last = series.bars.at(-1);
    if (!last) {
      // #322: a playback seeking back before its first candle empties the chart
      if (full) {
        for (const s of [this.candles, ...this.lines.values(), this.volume, this.delta]) s?.setData([]);
        this.drawMarkers();
        this.drawStops();
        this.drawTargets();
      }
      return;
    }
    // #218: a full redraw after the chart was framed (a reconnect reloads the history) keeps the
    // zoom the owner had.
    // A review keeps its bars where they are (#322): its bars always start at the window's start,
    // so the same logical range after a seek leaves the bars after `t` as empty space that the
    // playback fills, as it does from the start. Following the last bar instead would pin it at
    // the right edge, where each new 30 s bar moves the picture by under a pixel: it looks frozen.
    const reviewRange = full && this.framed && this.setup.review ? this.chart.timeScale().getVisibleLogicalRange() : null;
    const kept = full && this.framed && !this.setup.review ? this.currentView() : null;
    if (full) {
      const points = series.bars.map(toPoint);
      this.candles.setData(points.map((p) => p.candle));
      for (const key of LINE_KEYS) this.lines.get(key)?.setData(points.map((p) => p.lines[key]));
      this.volume?.setData(points.map((p) => p.volume));
      this.delta?.setData(points.map((p) => p.delta));
    } else {
      for (const bar of series.bars.slice(-2)) {
        const p = toPoint(bar);
        const older = bar !== last;
        this.update(this.candles, p.candle, older);
        for (const key of LINE_KEYS) this.update(this.lines.get(key), p.lines[key], older);
        this.update(this.volume, p.volume, older);
        this.update(this.delta, p.delta, older);
      }
    }
    this.drawMarkers();
    this.drawStops();
    this.drawTargets();
    this.drawShadow();
    if (this.profileWaiting && this.bars.length > 0) this.drawProfile();
    if (!this.framed && series.loaded) {
      this.framed = true;
      // #218: the saved zoom, else the opening span
      const saved = this.setup.review ? null : loadView(storage(), this.setup.name);
      if (saved) this.applyView(saved);
      else this.frameDefault();
    } else if (kept) {
      this.applyView(kept);
    } else if (reviewRange) {
      this.chart.timeScale().setVisibleLogicalRange(reviewRange);
    }
  }

  private update<T extends SeriesType>(
    series: ISeriesApi<T> | null | undefined,
    point: Parameters<ISeriesApi<T>["update"]>[0],
    older: boolean,
  ): void {
    try {
      series?.update(point, older);
    } catch {
      // a bar older than the series' last one (it cannot happen with the store's order)
    }
  }

  /** The walls rows and today's σ, drawn as the switches say. */
  syncLevels(levels: Levels): void {
    if (levels === this.levelsData) return;
    this.levelsData = levels;
    this.drawLevels();
  }

  private drawLevels(): void {
    const levels = this.levelsData;
    if (!levels || !this.switches) return;
    this.levels.setContext(this.price, levels.sigma ?? null);
    const rows = wallsOf(levels.walls, this.wallSet);
    this.levels.setModel(buildLevels(rows, levels.sigma ?? null, this.switches, this.wallSet));
  }

  /** #249: which walls to draw (the 5 min chart's selector); "today" are the traded ones. */
  setWallSet(set: WallSet): void {
    if (set === this.wallSet) return;
    this.wallSet = set;
    this.drawLevels();
  }

  applySwitches(switches: Switches): void {
    this.switches = switches;
    this.drawLevels();
    for (const key of LINE_KEYS) {
      const id = LINE_SWITCH[key];
      if (id) this.lines.get(key)?.applyOptions({ visible: switches[id] });
    }
    this.drawMarkers();
    this.drawStops();
    this.drawTargets();
    this.drawShadow();
    this.drawProfile();
    this.drawBot();
  }

  /** The anchored volume profile (#247), as the "Volume profile" switch says. */
  syncVolumeProfile(data: VolumeProfileData | null): void {
    if (data === this.profileData) return;
    this.profileData = data;
    this.drawProfile();
  }

  /** #396: the UTC day's profile (`GET /api/volume-profile/day`), drawn as the span says. */
  syncDayProfile(data: VolumeProfileData | null): void {
    if (data === this.dayProfileData) return;
    this.dayProfileData = data;
    this.drawProfile();
  }

  /** #396: Swing, Day or Both (the chart's own choice, saved per chart). */
  setProfileSpan(span: ChartSpan): void {
    if (span === this.profileSpan) return;
    this.profileSpan = span;
    this.drawProfile();
  }

  private drawProfile(): void {
    this.profileWaiting = this.bars.length === 0;
    const on = (this.switches?.vpvr ?? true) && this.bars.length > 0;
    const draws = chartDraws(this.profileSpan);
    const slots = profileSlots(this.profileSpan);
    this.profile?.setSlot(slots.swing);
    this.dayProfile?.setSlot(slots.day);
    this.profile?.setModel(buildProfile(this.profileData, on && draws.swing));
    this.dayProfile?.setModel(buildProfile(this.dayProfileData, on && draws.day, "day"));
  }

  /** The day's defended levels and shadow trades (#179), as the "Shadow" switch says. */
  syncShadow(day: ShadowDay | null): void {
    if (day === this.shadowData) return;
    this.shadowData = day;
    this.drawShadow();
  }

  /** The detection selected in the DOM's event strip (#182): a band at its price and a dotted
   * line at its time; null clears them. */
  selectShadow(selection: ShadowSelection | null): void {
    this.shadow.setSelection(selection);
  }

  private drawShadow(): void {
    const show = {
      shadow: (this.switches?.shadow ?? true) && this.bars.length > 0,
      trades: this.setup.signals,
    };
    const model = buildShadow(this.shadowData, show, this.setup.step, this.lastBar());
    this.shadowTips = shadowTooltips(model);
    this.shadow.setModel(model);
  }

  /** The bot's trade events (#109): markers and the stop lines, as the switches say. */
  syncTrades(trades: Trades): void {
    if (trades === this.tradesData) return;
    this.tradesData = trades;
    this.drawMarkers();
    this.drawStops();
  }

  private lastBar(): number | null {
    return this.bars.at(-1)?.time ?? null;
  }

  /** The bot's markers at all: only on a chart that draws signals (#136), with its data. */
  private drawsBot(): boolean {
    return this.setup.signals && this.tradesData !== null && this.bars.length > 0;
  }

  /** Entries, exits and stop lines: the "Trades" switch. */
  private showsTrades(): boolean {
    return this.drawsBot() && (this.switches?.trades ?? true);
  }

  /** The "Look to buy/sell" squares: their own switch (owner, 2026-12-18). */
  private showsSignals(): boolean {
    return this.drawsBot() && (this.switches?.signals ?? true);
  }

  private drawMarkers(): void {
    const swings = this.switches?.swings ?? true;
    const show = { signals: this.showsSignals(), trades: this.showsTrades() };
    const bot = (show.signals || show.trades) && this.tradesData;
    const cases = (this.switches?.cases ?? true) && this.bars.length > 0 ? this.casesData : [];
    const markers = [
      ...(swings ? swingMarkers(this.bars) : []),
      ...(bot ? tradeMarkers(bot.events, this.setup.step, this.lastBar(), show) : []),
      ...(cases.length ? caseMarkers(cases, this.setup.step, new Set(this.bars.map((b) => b.time))) : []),
    ].sort((a, b) => (a.time as number) - (b.time as number));
    this.drawnMarkers = markers;
    this.tooltips = this.tradesData ? markerTooltips(this.tradesData.events, show, !!this.setup.review) : new Map();
    this.caseTips = caseTooltips(cases);
    this.markers.setMarkers(markers);
  }

  private drawStops(): void {
    const show = this.showsTrades();
    const events = show && this.tradesData ? this.tradesData.events : null;
    const lines = !events
      ? []
      : this.reviewData
        ? reviewStopLines(events, this.setup.step, this.lastBar(), this.reviewData.closedAt)
        : stopLines(events, this.setup.step, this.lastBar());
    while (this.stopSeries.length < lines.length) {
      this.stopSeries.push(
        this.chart.addSeries(
          LineSeries,
          {
            color: tokens.stop,
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            lineType: LineType.WithSteps,
            lastValueVisible: true,
            priceLineVisible: false,
            crosshairMarkerVisible: false,
            title: "Stop",
            priceFormat: PRICE_FORMAT,
          },
          PRICE_PANE,
        ),
      );
    }
    this.stopSeries.forEach((series, i) => series.setData(lines[i] ?? []));
    this.drawnStops = lines.map((line) =>
      line.flatMap((p) => ("value" in p ? [{ time: p.time as number, price: p.value }] : [])),
    );
  }

  /** #326: the owner's flow labels as flags (a review chart; nothing on a live one). */
  syncFlowFlags(flags: readonly FlowFlag[]): void {
    this.flowLabels?.setFlags(flags);
  }

  /** #321: the reviewed trade's target changes and close (null: a live chart, no target lines). */
  syncReview(data: { targets: readonly TradeTargetChange[]; closedAt: number | null } | null): void {
    if (data === this.reviewData) return;
    this.reviewData = data;
    this.drawStops();
    this.drawTargets();
  }

  /** #321: each exit target as a green dashed step line where its limit rested ("Trades" switch). */
  private drawTargets(): void {
    const data = this.showsTrades() ? this.reviewData : null;
    const lines = data ? targetLines(data.targets, this.setup.step, this.lastBar(), data.closedAt) : [];
    while (this.targetSeries.length < lines.length) {
      this.targetSeries.push(
        this.chart.addSeries(
          LineSeries,
          {
            color: tokens.up,
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            lineType: LineType.WithSteps,
            lastValueVisible: true,
            priceLineVisible: false,
            crosshairMarkerVisible: false,
            priceFormat: PRICE_FORMAT,
          },
          PRICE_PANE,
        ),
      );
    }
    this.targetSeries.forEach((series, i) => {
      const line = lines[i];
      series.applyOptions({ title: line ? line.title : "" });
      series.setData(line ? line.points : []);
    });
    this.drawnTargets = lines.map((line) => ({ title: line.title, points: priced(line.points) }));
  }

  destroy(): void {
    // A pending save is written now: the chart going away (a tab, a page) keeps the last zoom.
    this.saver.flush();
    this.stopListening();
    this.gestures?.destroy();
    const name = this.setup.name;
    if (window.__adlCharts) window.__adlCharts = Object.fromEntries(Object.entries(window.__adlCharts ?? {}).filter(([k]) => k !== name));
    this.chart.remove();
  }
}

function priced(points: readonly StopPoint[]): { time: number; price: number }[] {
  return points.flatMap((p) => ("value" in p ? [{ time: p.time as number, price: p.value }] : []));
}
