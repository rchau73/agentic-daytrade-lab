// A day of `GET /api/shadow` (#179) around the browser tests' made-up candles (98,560–98,640 on
// 2026-12-18): a support defended and entered (its shadow trade closed at +1.50 R), a
// resistance skipped, a support still new. Shaped as `monitor/shadow.py` answers.
import type { ShadowDay, ShadowDecisionData, ShadowSignalData, ShadowTradeData } from "../schema";

const at = (hhmm: string) => `2026-12-18T${hhmm}:00.000Z`;

export function shadowSignal(over: Partial<ShadowSignalData> = {}): ShadowSignalData {
  return {
    id: "s-1",
    time: at("13:20"),
    status: "entered",
    why: null,
    setup: "defended level",
    sweep: null,
    side: "buy",
    kind: "support",
    level: 98_560,
    level_names: ["5 min swing low"],
    tests: 2,
    test_times: [at("13:05"), at("13:15")],
    extreme: 98_555,
    score: 74,
    reason: "Support 98,560 defended: 2 tests rejected, absorption 41 BTC sold into it without a new low",
    signs: [{ name: "absorption", text: "41 BTC sold into 98,560, no new low", points: 30 }],
    rejection_start: at("13:19"),
    rejection_high: 98_580,
    rejection_low: 98_556,
    trigger: 98_575,
    stop: 98_550,
    target: 98_640,
    inside_wall_range: true,
    against_gamma: false,
    regime: "negative",
    ...over,
  };
}

export function shadowTrade(over: Partial<ShadowTradeData> = {}): ShadowTradeData {
  return {
    id: "s-1",
    setup: "defended level",
    side: "buy",
    status: "closed",
    signal_time: at("13:20"),
    entry_time: at("13:21"),
    entry: 98_575,
    stop: 98_575,
    initial_stop: 98_550,
    risk: 25,
    amount_usd: 1_000,
    size_note: "1 slice, 0.1 % of B",
    score: 74,
    target: 98_640,
    runner: false,
    exits: [
      { time: at("13:35"), label: "partial", price: 98_625, fraction: 0.5, r: 2, note: null },
      { time: at("13:50"), label: "break-even", price: 98_600, fraction: 0.5, r: 1, note: "no breakout" },
    ],
    result_r: 1.5,
    result_btc: 0.000012,
    fees_btc: 0.0000004,
    live_trade: null,
    first_exit: null,
    first_exit_levels: null,
    live_first_exit: null,
    first_exit_at: null,
    first_exit_fill: null,
    break_even_at: null,
    regime: null,
    sigma_level: null,
    sigma_band: null,
    wyckoff_phase: null,
    decision_reason: null,
    ...over,
  };
}

export const SHADOW_DAY: ShadowDay = {
  asset: "BTC",
  day: "2026-12-18",
  journal_found: true,
  signals: [
    shadowSignal(),
    shadowSignal({
      id: "s-2",
      time: at("13:40"),
      status: "skipped",
      why: "against gamma: score under 80",
      side: "sell",
      kind: "resistance",
      level: 98_640,
      score: 55,
      test_times: [at("13:30"), at("13:38")],
      reason: "Resistance 98,640 defended: 2 tests rejected, delta turning",
      against_gamma: true,
    }),
    shadowSignal({ id: "s-3", time: at("13:55"), status: "new", level: 98_580, score: 61, test_times: [at("13:45")] }),
  ],
  trades: [shadowTrade()],
  decisions: [],
  as_of: at("14:00"),
  touch_pct: 0.03,
  delta_turn_seconds: 10,
  absorption_volume_ratio: 1.5,
};

/** A sweep reclaim (#204): the day's low 98,540 swept to 98,520 at 13:40 and reclaimed by the
 * same candle, entered. */
export function sweepSignal(over: Partial<ShadowSignalData> = {}): ShadowSignalData {
  return shadowSignal({
    id: "W-1",
    time: at("13:41"),
    setup: "sweep reclaim",
    sweep: {
      types: ["day extreme", "open %"],
      sweep_start: "2026-12-18T13:40:30.000Z",
      sweep_high: 98_552,
      sweep_low: 98_520,
      after: 0,
      beyond_bp: 2.0,
      close_fraction: 0.94,
      ours: 1_860_000,
      theirs: 1_490_000,
      flow: "candle",
      day_pct: -1.96,
      day_sigma: -0.75,
      beyond_one_sigma: false,
    },
    level: 98_540,
    level_names: ["day low -1.85 %", "open -1.5 %"],
    tests: 1,
    test_times: ["2026-12-18T13:40:30.000Z"],
    extreme: 98_520,
    score: 60,
    reason: "sweep below 98,540.0 (day low -1.85 % + open -1.5 %) by 2.0 bp at 13:40:30; reclaimed by the same candle; buys 1.86M vs sells 1.49M USD (the candle); score 60",
    signs: [],
    rejection_start: "2026-12-18T13:40:30.000Z",
    rejection_high: 98_552,
    rejection_low: 98_520,
    trigger: 98_552.5,
    stop: 98_306,
    target: null,
    ...over,
  });
}

/** A direction shadow's decision (PRD v3.48) at the 13:20 close: the put range holds −1σ, negative
 * gamma blocks the live buy, "σ defence" buys. */
export function directionDecision(over: Partial<ShadowDecisionData> = {}): ShadowDecisionData {
  return {
    time: at("13:20"),
    setup: "sigma defence",
    side: "buy",
    verdict: "enter",
    reason: "Put 1 (98,500) within 0.20 width of -1σ 98,480.0 (under 0.5 width): the wall's defence, buy",
    opens: "SD-5992000",
    live_action: "nothing",
    live_rule: null,
    live_reason: "negative gamma: no buys at Put 1 (98,500)",
    live_trade: null,
    live_blocked: null,
    regime: "negative",
    sigma_level: "-1σ",
    sigma_widths: 0.2,
    sigma_bp: 4.6,
    sigma_band: "under 0.5 width",
    sigma_missing: null,
    wyckoff_phase: "B",
    wyckoff_event: null,
    ...over,
  };
}
