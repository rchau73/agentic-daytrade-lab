"""Study 3 (2026-12-30): what tells the direction? No network: hand-made bars and rows, a
synthetic TradingView fixture."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data import volume_profile as vp
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import direction as di
from agentic_daytrade_lab.research import direction_filters as df
from tests.research_bars import START, bars, flat

T0 = int(START.timestamp())


def row(**kw: Any) -> di.DecisionRow:
    base: dict[str, Any] = {c: None for c in di.COLUMNS}
    base.update(
        source="backtest", kind=di.DECISION, time="2026-11-01T00:05:00+00:00",
        day="2026-11-01", oos=False, direction="sell", rule="close inside", reason="",
        episode_start=True, regime="positive", session="Asia 00-08", close=100.0, width=1.0,
        where="in a range", wall_side="call", schema=di.ROWS_SCHEMA,
    )  # fmt: skip
    base.update(kw)
    return di.DecisionRow(**base)


# --- the TradingView format (the PM's codes, 2026-12-30) ---------------------------------------


def test_the_pm_s_all_up_codes_decode_to_eight_up_slots() -> None:
    assert df.digits(43690, 4, 8) == [2] * 8
    assert df.digits(3280, 3, 8) == [1] * 8
    s = df.decode_tv([{"t": T0, "stacked_base4": 43690, "ema_gt_sma_base3": 3280}], 900, "tv")
    assert list(s.end) == [T0 + 900 * (i + 1) for i in range(8)]
    assert set(s.stacked) == {2} and set(s.ema_up) == {1}


def test_the_oldest_slot_is_the_first_digit_and_missing_stays_missing() -> None:
    # slots: 3 (missing), 0, 1, 2, then 2s; ema: 2 (missing), 0, then 1s
    stacked = int("30122222", 4)
    ema = int("20111111", 3)
    s = df.decode_tv({"bars": [{"t": T0, "stacked_base4": stacked, "ema_gt_sma_base3": ema}]},
                     900, "tv")  # fmt: skip
    assert list(s.stacked[:4]) == [-1, 0, 1, 2]
    assert list(s.ema_up[:3]) == [-1, 0, 1]
    # the state is known at the slot's close only: before the first close, nothing
    assert s.at(T0 + 899) == (None, None)
    assert s.at(T0 + 900) == (None, None)  # slot 0 is missing
    assert s.at(T0 + 1800) == (0, 0)  # slot 1 just closed
    assert s.at(T0 + 1800 + 899) == (0, 0)
    assert s.at(T0 + 2700) == (1, 1)


def test_a_slot_older_than_one_slot_is_not_read_a_closed_market_is_missing() -> None:
    s = df.decode_tv([{"t": T0, "stacked_base4": 43690, "ema_gt_sma_base3": 3280}], 900, "tv")
    end = T0 + 8 * 900
    assert s.at(end) == (2, 1)
    assert s.at(end + 900) == (None, None)


def test_nq_has_24_slots_of_5_minutes() -> None:
    code = int("2" * 24, 4)
    s = df.decode_tv([{"t": T0, "stacked_base4": code, "ema_gt_sma_base3": int("1" * 24, 3)}],
                     300, "tv")  # fmt: skip
    assert len(s.end) == 24 and s.end[-1] == T0 + 7200


def test_a_code_with_too_many_digits_is_refused() -> None:
    try:
        df.digits(4**8, 4, 8)
    except ValueError:
        return
    raise AssertionError("a code beyond 8 digits must be refused")


# --- the live cross-asset closes ---------------------------------------------------------------


def minute(t: int, close: float, session: bool = True) -> dict[str, Any]:
    iso = datetime.fromtimestamp(t, UTC).isoformat()
    return {"start": iso, "index_close": close, "us_cash": session, "fx_hours": session}


def test_bucket_closes_take_the_last_minute_and_leave_gaps_and_closed_hours_missing() -> None:
    ms = [minute(T0 + 60 * i, 100.0 + i) for i in range(10)]
    ms[9]["us_cash"] = False  # the second bucket's last minute out of session
    starts, closes = df.bucket_closes(ms[:2] + ms[3:], 300, False, "us_cash")
    assert starts == [T0, T0 + 300]
    assert closes == [104.0, None]
    _, gap = df.bucket_closes(ms[:4] + ms[5:], 300, False, "fx_hours")
    assert gap[0] is None  # the bucket's last minute missing: its close is missing
    _, inv = df.bucket_closes(ms, 300, True, "fx_hours")
    assert inv[0] == 1 / 104.0


def test_slots_from_closes_rising_is_stacked_up_and_missing_closes_have_no_state() -> None:
    starts = [T0 + 300 * i for i in range(30)]
    closes: list[float | None] = [100.0 + i for i in range(30)]
    closes[25] = None
    s = df.slots_of_closes(starts, closes, 300, "x")
    assert s.stacked[10] == -1  # SMA 20 not formed yet
    assert s.stacked[24] == 2 and s.ema_up[24] == 1
    assert s.stacked[25] == -1
    down = df.slots_of_closes(starts, [200.0 - i for i in range(30)], 300, "x")
    assert down.stacked[29] == 0 and down.ema_up[29] == 0


# --- A: the trend ------------------------------------------------------------------------------


def test_trend_labels() -> None:
    assert df.trend_label("strict", 10, 5, 3, 2) == df.UP
    assert df.trend_label("strict", -10, -5, -3, 2) == df.DOWN
    assert df.trend_label("strict", 10, 1, 3, 2) == "unclear"  # a flat slope
    assert df.trend_label("strict", 10, 5, -3, 2) == "unclear"  # mixed averages
    assert df.trend_label("strict", None, 5, 3, 2) is None
    assert df.trend_label("fast", None, None, -1, 2) == df.DOWN
    assert df.trend_label("slow", 4, None, None, 2) == df.UP


def test_the_hour_frame_reads_closed_bars_only() -> None:
    rows = [(100.0 + i // 120, 101.0 + i // 120, 99.0 + i // 120, 100.0 + i // 120, 1.0)
            for i in range(120 * 230)]  # fmt: skip
    fr = df.Frame.of(bars(rows), df.HOUR, 10)
    side, slope, gap = fr.at(T0 + 215 * 3600, 300.0)
    assert side is not None and slope is not None and gap is not None
    assert slope > 0 and gap > 0
    assert fr.at(T0 + 200 * 3600, 300.0)[0] is not None
    assert fr.at(T0 + 200 * 3600 - 1, 300.0)[0] is None  # the 200th hour has not closed yet


# --- B3: sigma ---------------------------------------------------------------------------------


def chain_row(t: datetime, strike: float, kind: str, iv: float, **kw: Any) -> dict[str, Any]:
    base = {"time": t, "expiry": t + timedelta(hours=32), "strike": strike, "iv": iv,
            "underlying_price": 100.4, "option_type": kind}  # fmt: skip
    base.update(kw)
    return base


def test_the_atm_iv_is_the_nearest_strike_s_mean_of_positive_ivs() -> None:
    m = START + timedelta(seconds=28)
    later = m + timedelta(hours=56)
    rows = [
        chain_row(m, 100.0, "call", 0.40),
        chain_row(m, 100.0, "put", 0.44),
        chain_row(m, 100.0, "put", 0.0),  # Deribit's 0: no mark, left out
        chain_row(m, 101.0, "call", 0.90),
        chain_row(m, 100.0, "call", 0.99, expiry=later),  # not the nearest expiry
    ]
    assert abs((df.chain_sigma_iv(rows, START) or 0) - 0.42) < 1e-12
    later = [chain_row(START + timedelta(minutes=10), 100.0, "call", 0.4)]
    assert df.chain_sigma_iv(later, START) is None  # not the 00:00 snapshot: no sigma


def test_the_sigma_distance_is_zero_inside_the_range_and_in_widths_outside() -> None:
    s = df.SigmaDay(100.0, 2.0, "atm-iv")  # levels 96, 98, 102, 104
    assert df.sigma_place(s, 101.5, 102.5, 102.0) == (1, 0.0, 0.0)
    k, w, b = df.sigma_place(s, 99.0, 100.0, 99.5)
    assert k == -1 and w == 1.0 and b is not None and abs(b - 1.5 / 99.5 * 1e4) < 1e-9
    assert df.sigma_place(None, 1, 2, 1.5) == (None, None, None)


def test_the_day_open_is_the_first_bar_at_midnight_only() -> None:
    b = bars([(100.0, 100, 100, 100, 1.0)] * 4, start=START + timedelta(minutes=2))
    assert df.day_open(b, START.date()) is None
    assert df.day_open(bars(flat(100.0, 4)), START.date()) == 100.0


# --- B5: the value area and Wyckoff --------------------------------------------------------------


def test_the_value_area_matches_the_bot_s_volume_profile() -> None:
    vol = np.array([1.0, 5.0, 2.0, 9.0, 4.0, 4.0, 1.0])
    w = 1.0
    bins = tuple(vp.Bin(i * w, (i + 1) * w, v, 0.0) for i, v in enumerate(vol))
    p = vp.Profile(START, START, w, bins)
    lo, hi, poc = df.value_area(vol) or (0, 0, 0)
    assert (bins[lo].low, bins[hi].high) == vp.value_area(p)
    assert bins[poc].mid == vp.poc(p)


def day_rows() -> list[tuple[float, float, float, float, float]]:
    """A 30 s day: a fall into a range (2 h), a long range, a spring under it, a range again."""
    rows = []
    for i in range(240):  # 2 h down 100 -> 90
        p = 100 - i / 24
        rows.append((p, p + 0.05, p - 0.05, p, 1.0))
    for i in range(1500):  # the range 89.5-90.5, heavy volume
        p = 90 + 0.4 * np.sin(i / 7)
        rows.append((p, p + 0.05, p - 0.05, p, 5.0))
    rows += [(89.6, 89.6, 88.0, 88.4, 1.0)] * 4 + [(89.9, 90.0, 89.8, 89.9, 5.0)] * 1136
    return rows


def test_wyckoff_labels_a_after_the_fall_b_in_the_range_and_a_spring() -> None:
    b = bars(day_rows())
    fives = df.Fives.of(b)
    states, breaks = df.wyckoff(b, fives)
    phases = [states[int(e)].phase for e in fives.end]
    assert phases[:12] == ["none"] * 11 + [phases[11]]
    assert "A" in phases and "B" in phases
    first_a, first_b = phases.index("A"), phases.index("B")
    assert first_a < first_b
    events = [states[int(e)].event for e in fives.end]
    assert "spring" in events
    assert phases[events.index("spring")] == "C"
    assert all(p in ("A", "B") for p, _ in breaks)


def test_a_phase_is_read_from_closed_candles_only() -> None:
    b = bars(day_rows())
    fives = df.Fives.of(b)
    full, _ = df.wyckoff(b, fives)
    cut = 120  # the first 10 h only
    short = bars(day_rows()[: cut * 10])
    part, _ = df.wyckoff(short, df.Fives.of(short))
    for e in df.Fives.of(short).end:
        assert part[int(e)].phase == full[int(e)].phase


# --- memories ----------------------------------------------------------------------------------


def test_prior_rejections_count_only_earlier_ones_near_the_close_the_same_day() -> None:
    a = row(time="2026-11-01T01:00:00+00:00", rule="rejection", direction="buy", close=100.0)
    b = row(time="2026-11-01T02:00:00+00:00", close=100.5)
    c = row(time="2026-11-01T00:30:00+00:00", close=100.2)  # before the rejection
    d = row(time="2026-11-01T03:00:00+00:00", close=103.0)  # too far
    e = row(time="2026-11-02T03:00:00+00:00", day="2026-11-02", close=100.0)  # another day
    got = df.prior_rejections([a, b, c, d, e])
    assert got[id(b)] == (1, 0)
    assert got[id(c)] == (0, 0) and got[id(d)] == (0, 0) and got[id(e)] == (0, 0)


def test_refills_are_the_shadow_s_dom_refill_signs() -> None:
    day = {"signals": [
        {"time": "2026-12-22T00:27:30.000Z", "level": 45022.0, "kind": "resistance",
         "signs": [{"name": "dom refill"}]},
        {"time": "2026-12-22T01:00:00.000Z", "level": 45000.0, "kind": "support",
         "signs": [{"name": "absorption"}]},
    ]}  # fmt: skip
    got = df.refills_of([day])
    assert len(got) == 1 and got[0].price == 45022.0 and not got[0].support


# --- the variants and the statistics -------------------------------------------------------------


def frow(first: str, **kw: Any) -> df.Row:
    return df.Row(row(first_60=first, hit_60=di.hit_of(first, kw.get("direction", "sell")), **kw))


def test_a_flip_reads_the_opposite_s_barrier_and_playbook() -> None:
    r = frow(di.UP, pb_bp=-5.0, pb_opp_bp=7.0)
    assert df.outcome(r, "sell") == (di.WRONG, -5.0)
    assert df.outcome(r, "buy") == (di.RIGHT, 7.0)
    none = df.Row(row(kind=di.NONE, direction=None, first_60=di.DOWN))
    assert df.outcome(none, "sell") == (di.RIGHT, None)


def test_evaluate_against_the_plain_rule() -> None:
    rows = [frow(di.UP if i % 3 == 0 else di.DOWN, day=f"2026-11-{1 + i % 7:02d}")
            for i in range(60)]  # fmt: skip
    plain = rows
    s = df.evaluate("all", rows, lambda r: r.d.direction, plain)
    assert s.p == 40 / 60 and s.diff == 0 and s.kept == 60 and s.share == 1.0
    flip = df.evaluate("flip", rows, lambda r: "buy", plain)
    assert flip.p == 20 / 60 and flip.diff is not None and flip.diff < 0
    assert flip.diff_ci is not None and flip.diff_ci[0] <= flip.diff <= flip.diff_ci[1]
    aside = df.evaluate("none", rows, lambda r: None, plain)
    assert aside.kept == 0 and aside.p is None and aside.diff is None


def test_the_range_universe_keeps_one_row_per_close_the_decision_first() -> None:
    t = "2026-11-01T00:05:00+00:00"
    rows = [df.Row(row(kind=di.NONE, direction=None, time=t)), df.Row(row(time=t)),
            df.Row(row(kind=di.BLOCKED, direction="buy", time=t)),
            df.Row(row(kind=di.NONE, direction=None, where="between ranges",
                       time="2026-11-01T00:10:00+00:00"))]  # fmt: skip
    got = df.universe(rows, "range")
    assert len(got) == 1 and got[0].d.kind == di.DECISION
    assert len(df.universe(rows, "wall")) == 2


def test_the_candidate_needs_the_held_out_interval_above_zero_and_the_in_sample_sign() -> None:
    def st(diff: float, ci: tuple[float, float] | None, n: int = 40) -> df.Stat:
        return df.Stat("x", n, n, n // 2, n - n // 2, 0, 0.5, None, None, None, 0, None, None,
                       0.45, diff, ci)  # fmt: skip

    assert df.judge(st(0.02, None), st(0.06, (0.01, 0.1))) == "candidate"
    assert df.judge(st(-0.02, None), st(0.06, (0.01, 0.1))) == "watch"
    assert df.judge(st(0.02, None), st(0.06, (0.01, 0.1), n=20)) == "watch"
    assert df.judge(st(-0.02, None), st(-0.01, (-0.05, 0.02))) == "no"


def test_the_defence_and_the_candle() -> None:
    assert df.defence(df.Row(row(wall_side="put"))) == "buy"
    assert df.defence(df.Row(row(kind=di.BLOCKED, wall_side=None))) == "buy"
    r = df.Row(row(width=1.0), df.Features(c5_open=100.0, c5_close=100.6, c5_high=100.7,
                                           c5_low=99.9))  # fmt: skip
    assert df.candle_dir(r) == "buy" and df.big(r, False) and df.big(r, True)
    small = df.Row(row(width=2.0), r.f)
    assert df.big(small, False) is False and df.big(small, True) is False
    assert df.big(df.Row(row()), False) is None  # no candle: missing, not small


def test_aggression_needs_the_gate_s_margin_and_the_aggressor_side() -> None:
    def a(b: float | None, s: float | None) -> str | None:
        return df.aggression(df.Row(row(), df.Features(c5_buy=b, c5_sell=s)))

    assert a(12.0, 10.0) == "buy" and a(11.0, 10.0) is None and a(10.0, 12.5) == "sell"
    assert a(None, None) is None


def test_the_chop_score_counts_the_quiet_flags_and_missing_parts_give_none() -> None:
    cuts = df.Cuts(1, 1, d200_5m=10, d200_30s=5, vol_ratio=0.8, atr_ratio=0.9)
    f = df.Features(d200_5m_bp=3, d200_30s_bp=2, x_ema_sma_12=3, vol_ratio=0.5, atr_ratio=0.7)
    assert df.chop_score(df.Row(row(), f), cuts) == 5
    f2 = df.Features(d200_5m_bp=30, d200_30s_bp=2, x_ema_sma_12=0, vol_ratio=2, atr_ratio=0.7)
    assert df.chop_score(df.Row(row(), f2), cuts) == 2
    assert df.chop_score(df.Row(row(), df.Features()), cuts) is None


def test_every_variant_runs_on_rows_without_features() -> None:
    cuts = df.Cuts(1, 1, 1, 1, 1, 1)
    rows = [frow(di.UP, oos=i % 2 == 0, day=f"2026-11-{1 + i % 9:02d}") for i in range(40)]
    results = df.run_variants(rows, df.variants(cuts))
    assert len(results) == len({x.variant.id for x in results})
    by = {x.variant.id: x for x in results}
    # a missing trend keeps every decision unchanged (a drop filter never invents a signal)
    assert by["A-1h-strict-no-against"].stats["in sample"].kept == 20
    assert by["A-1h-strict-with-only"].stats["in sample"].kept == 0
    combos = df.combinations(df.variants(cuts), {x.variant.id: x.stats["in sample"]
                                                 for x in results})  # fmt: skip
    assert combos and combos[0].id == "COMBO-filters"


def test_rows_round_trip(tmp_path: Path) -> None:
    rows = [df.Row(row(), df.Features(wy_phase="B", wy_event=None, sigma_k=-2, dxy_ema_up=1))]
    p = tmp_path / "rows.parquet"
    df.save(rows, p)
    back = df.load(p)
    assert back[0].d == rows[0].d and back[0].f == rows[0].f


def test_the_fives_read_the_candle_closing_at_the_decision() -> None:
    b = bars([*flat(100.0, 10), *[(100.0, 102.0, 99.0, 101.0, 2.0)] * 10])
    f = df.Fives.of(b)
    k = f.index(T0 + 600)
    assert k == 1 and f.c[k] == 101.0 and f.h[k] == 102.0
    assert f.index(T0 + 599) == -1


def test_the_cli_knows_the_command() -> None:
    args = cli._parser().parse_args(["direction-filters", "--report-only", "--no-live"])
    assert args.report_only and args.no_live and args.command == "direction-filters"


def test_the_aggressor_columns_stay_missing_on_bars_without_them() -> None:
    # the 5-minute arrays come from the 30 s bars: the aggressor columns stay NaN on spot days
    b = bars(flat(100.0, 20))
    f = df.Fives.of(b)
    assert np.all(np.isnan(f.buy))


# --- B7: the VIX ---------------------------------------------------------------------------------


def test_the_vix_format_packs_three_closes_per_field_oldest_first_and_0_is_missing() -> None:
    p0 = 1650 * 10**8 + 1662 * 10**4 + 0  # 16.50, 16.62, no bar
    row = {"t": T0, "p0": p0, **{f"p{k}": 1700 * 10**8 + 1701 * 10**4 + 1702 for k in range(1, 8)}}
    starts, closes = df.decode_vix([row])
    assert starts[:4] == [T0, T0 + 300, T0 + 600, T0 + 900]
    assert closes[:5] == [16.50, 16.62, None, 17.00, 17.01]
    assert len(starts) == 24 and starts[-1] == T0 + 23 * 300 and closes[-1] == 17.02


def test_a_field_beyond_three_closes_is_refused() -> None:
    row = {"t": T0, **{f"p{k}": 0 for k in range(8)}}
    row["p3"] = 10**12
    try:
        df.decode_vix([row])
    except ValueError:
        return
    raise AssertionError("a field over 12 digits must be refused")


def test_vix_pivots_are_confirmed_two_bars_later_and_sized_from_the_last_opposite_one() -> None:
    xs = [20.0, 20.2, 20.6, 21.0, 20.5, 20.1, 19.8, 20.3, 20.4, 20.5]
    starts = [T0 + 300 * i for i in range(len(xs))]
    piv = df.vix_pivots(starts, list(xs))
    assert [(p.kind, p.at) for p in piv] == [("peak", T0 + 4 * 300), ("trough", T0 + 7 * 300)]
    assert piv[0].confirmed == piv[0].at + 600 and piv[0].size_pct is None
    assert piv[1].size_pct is not None and abs(piv[1].size_pct - 1.2 / 21.0 * 100) < 1e-9
    gap: list[float | None] = list(xs)
    gap[4] = None
    assert all(p.kind != "peak" or p.at != T0 + 4 * 300 for p in df.vix_pivots(starts, gap))


def test_a_vix_peak_followed_by_a_btc_low_counts_after_confirmation_and_before_counts_late() -> (
    None
):
    peak = df.Pivot("peak", T0 + 3000, T0 + 3600, 1.0, False)
    lows = np.array([T0 + 3900], dtype=np.int64)
    highs = np.array([], dtype=np.int64)
    ac, ap, bf, med = df.turn_shares([peak], highs, lows)
    assert ac == 1.0 and ap == 1.0 and bf == 0.0 and med == 15.0
    early = np.array([T0 + 2700], dtype=np.int64)
    ac, ap, bf, med = df.turn_shares([peak], highs, early)
    assert ac == 0.0 and bf == 1.0 and med == -5.0


def test_lead_lag_finds_the_vix_leading_by_two_bars() -> None:
    rng = np.random.default_rng(3)
    n = 600
    rv = rng.normal(0, 0.002, n)
    vix = 20.0 * np.exp(np.cumsum(rv))
    rb = np.r_[np.zeros(2), -rv[:-2]] * 5 + rng.normal(0, 0.0002, n)
    btc = 45_000 * np.exp(np.cumsum(rb))
    rows = []
    for i in range(n):  # 30 s bars: ten per 5-minute candle, the close at the last
        for _ in range(10):
            rows.append((btc[i], btc[i], btc[i], btc[i], 1.0))
    f = df.Fives.of(bars(rows))
    starts = [T0 + 300 * i for i in range(n)]
    out = df.lead_lag(starts, [float(v) for v in vix], f, None)
    assert out["all"]["peak_lag_min"] == 10 and out["all"]["peak_corr"] < -0.9


def test_the_vix_filter_reads_only_a_major_pivot() -> None:
    r = df.Row(row(direction="sell"), df.Features(vix_kind="peak", vix_major=True))
    assert df.vix_dir(r) == "buy"
    assert df.vix_dir(df.Row(row(), df.Features(vix_kind="peak", vix_major=False))) is None
    p = df.Pivot("trough", T0, T0 + 600, 2.0, True)
    assert df.vix_at([p], T0 + 600) is p and df.vix_at([p], T0 + 600 + 900) is None
    assert df.vix_at([p], T0 + 599) is None  # not yet confirmed
