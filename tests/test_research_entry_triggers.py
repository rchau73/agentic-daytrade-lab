"""Study 4 (the owner, 2026-12-30): arm deeper in the range, then trigger each slice on a 30 s
hammer, a blended hammer or an inner breakout of the 3:2 swings. The patterns, the arming, the
slices, the trade they build, the timing of live slices, the sigma match and the verdict.

Every tape here is made up: no network, no research store."""

import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from agentic_daytrade_lab.research import entry_triggers as et
from tests.test_research_entry_places import FLAT, T0, decision, tape

GO = lambda j: True  # noqa: E731
NO_TARGET = lambda *a: None  # noqa: E731


# --------------------------------------------------------------------------- patterns


def test_a_hammer_has_a_long_lower_wick_and_closes_in_the_upper_third() -> None:
    assert et.hammer((100.0, 101.0, 90.0, 100.5), 1)  # wick 10 of 11, body 0.5
    assert et.hammer((100.0, 104.0, 90.0, 104.0), 1)  # wick 10 >= 2 x body 4, 71 % of 14
    assert not et.hammer((95.0, 104.0, 90.0, 104.0), 1)  # wick 5 < 2 x body 9
    assert not et.hammer((100.0, 110.0, 95.0, 102.0), 1)  # wick 5 under 60 % of 15
    assert not et.hammer((100.0, 101.0, 90.0, 92.0), 1)  # closes low: not a hammer
    assert et.hammer((100.0, 110.0, 99.0, 99.5), -1)  # a shooting star for a sell
    assert not et.hammer((100.0, 100.0, 100.0, 100.0), 1)  # no range


def test_two_candles_blend_into_a_hammer() -> None:
    a, b = (100.0, 100.5, 90.0, 91.0), (91.0, 100.5, 90.5, 100.0)
    assert not et.hammer(a, 1) and not et.hammer(b, 1)
    assert et.merge([a, b]) == (100.0, 100.5, 90.0, 100.0)
    assert et.hammer(et.merge([a, b]), 1)
    t = tape([FLAT, a, b])
    got = et.t2(t, decision(), 2)
    assert got is not None and (got.high, got.low) == (100.5, 90.0)


def test_the_3_2_swing_needs_strictly_lower_highs_and_is_known_after_its_second_right_bar() -> None:
    h = [5.0, 6.0, 7.0, 10.0, 9.0, 8.0]
    assert et.is_swing_high(h, 3, 3, 2)
    assert not et.is_swing_high(h, 3, 3, 2, known=4)  # the 2nd right-hand bar not closed yet
    assert not et.is_swing_high([5.0, 6.0, 10.0, 10.0, 9.0, 8.0], 3, 3, 2)  # an equal high left
    assert not et.is_swing_high([5.0, 6.0, 7.0, 10.0, 10.0, 8.0], 3, 3, 2)  # an equal high right
    lo = [9.0, 8.0, 7.0, 5.0, 6.0, 6.5]
    assert et.is_swing_low(lo, 3, 3, 2)


def _breakout_bars() -> list[tuple[float, float, float, float]]:
    """A swing high at bar 3 (40,080), a swing low at bar 7 (40,010, in the range), then a close
    above 40,080 at bar 10."""

    def b(h: float, lo: float, c: float | None = None) -> tuple[float, float, float, float]:
        mid = (h + lo) / 2
        return (mid, h, lo, mid if c is None else c)

    return [b(40_060, 40_050), b(40_065, 40_055), b(40_070, 40_060), b(40_080, 40_070),
            b(40_075, 40_050), b(40_060, 40_030), b(40_050, 40_020), b(40_040, 40_010),
            b(40_050, 40_020), b(40_070, 40_025), b(40_090, 40_060, 40_085),
            b(40_095, 40_080)]  # fmt: skip


def test_the_inner_breakout_fires_on_the_first_close_above_the_last_swing_high() -> None:
    t = tape(_breakout_bars())
    d = decision(close=40_055.0, stop=39_850.0)
    assert et.t3(t, d, 9, 3, 2, "T3a") is None  # not yet above 40,080
    got = et.t3(t, d, 10, 3, 2, "T3a")
    assert got is not None and got.high == 40_090.0
    assert et.t3(t, d, 11, 3, 2, "T3a") is None  # the close before was already above: not fresh


def test_t3b_is_taken_only_with_a_reward_of_one_and_a_half_times_the_risk() -> None:
    t = tape(_breakout_bars())
    d = decision(close=40_055.0, stop=39_990.0)

    def far(*a: object) -> float:
        return 40_400.0

    def near(*a: object) -> float:
        return 40_120.0

    # T3b uses 2/2 swings: the swing high at bar 3 and the swing low at bar 7 hold
    assert et.find_trigger(t, d, 10, "T3b", "swing", far) is not None
    assert et.find_trigger(t, d, 10, "T3b", "swing", near) is None  # 28 to win, 101 to lose
    assert et.find_trigger(t, d, 10, "T3b", "swing", NO_TARGET) is None


# --------------------------------------------------------------------------- arming, slices


def test_arming_waits_until_the_price_has_gone_d_into_the_range() -> None:
    bars = [
        FLAT,
        (40_050.0, 40_055.0, 40_020.0, 40_030.0),
        (40_030.0, 40_035.0, 39_995.0, 40_000.0),
    ]
    t = tape(bars)
    d = decision()  # a buy: the range 39,900-40,100, the close at 25 %
    assert et.depth(d, 40_050.0) == 0.25 and et.depth(d, 39_900.0) == 1.0
    assert et.armed_at(t, d, 0.0, [1, 2]) == 0
    assert et.armed_at(t, d, 0.25, [1, 2]) == 0
    assert et.armed_at(t, d, 0.5, [1, 2]) == 2  # 50 % is 40,000: reached by bar 2's low
    assert et.armed_at(t, d, 0.75, [1, 2]) is None


HAMMER = (40_010.0, 40_012.0, 39_980.0, 40_011.0)  # wick 30 of 32, closes high


def test_a_hammer_places_a_buy_stop_a_tick_above_its_high_and_fills_one_slice() -> None:
    bars = [FLAT, HAMMER, (40_011.0, 40_020.0, 40_005.0, 40_018.0), FLAT]
    t = tape(bars)
    v = et.BY_ID["D25-T1"]
    fills, why = et.trigger_fills(t, decision(), v, GO, NO_TARGET)
    assert why == "" and len(fills) == 1  # one trigger, one slice
    f = fills[0]
    assert (f.k, f.trig_k, f.kind) == (2, 1, "T1")
    assert f.price == 40_013.0  # trigger 40,012.5, filled a tick past it
    assert f.stop == 39_850.0  # the PRD's stop
    tight, _ = et.trigger_fills(t, decision(), et.BY_ID["D25-T1-tight"], GO, NO_TARGET)
    assert tight[0].stop == 39_979.5  # a tick below the hammer's low


def test_the_tight_stop_is_never_farther_than_the_prd_stop() -> None:
    d = decision(stop=39_990.0)
    assert et.slice_stop(d, et.Trigger("T1", 40_012.0, 39_980.0), "tight") == 39_990.0
    assert et.slice_stop(d, et.Trigger("T1", 40_012.0, 39_995.0), "tight") == 39_994.5


def test_a_no_go_gate_cancels_and_blocks_the_trigger() -> None:
    bars = [FLAT, HAMMER, (40_011.0, 40_020.0, 40_005.0, 40_018.0)]
    fills, why = et.trigger_fills(tape(bars), decision(), et.BY_ID["D00-T1"], lambda j: False,
                                  NO_TARGET)  # fmt: skip
    assert fills == [] and why == "gate no-go"
    fills, why = et.trigger_fills(tape([FLAT] * 4), decision(), et.BY_ID["D00-T1"], GO, NO_TARGET)
    assert why == "no trigger in the decision's lifetime"


def test_today_sliced_takes_one_slice_per_fill_at_each_close() -> None:
    bars = [
        FLAT,
        (40_050.0, 40_051.0, 40_040.0, 40_045.0),
        (40_045.0, 40_046.0, 40_030.0, 40_035.0),
    ]
    fills = et.today_fills(tape(bars), decision(), GO)
    assert [(f.k, f.price) for f in fills] == [(1, 40_050.5), (2, 40_045.5)]


# --------------------------------------------------------------------------- the trade


def test_slices_share_the_stop_and_the_build_ends_when_it_fires() -> None:
    bars = [FLAT, FLAT, FLAT, (40_000.0, 40_001.0, 39_840.0, 39_845.0), FLAT]
    t = tape(bars)
    d = decision()
    fills = [
        et.SliceFill(1, 40_050.0, 39_850.0, 0, "T1"),
        et.SliceFill(2, 40_030.0, 39_850.0, 1, "T1"),
        et.SliceFill(4, 40_050.0, 39_850.0, 3, "T1"),
    ]
    o = et.follow_build(t, d, fills)
    assert o.slices == 2  # the third came after the stop fired: the build had ended
    assert o.ended == "exits and stops" and o.pnl_btc < 0
    avg = 2 / (1 / 40_050.0 + 1 / 40_030.0)
    assert math.isclose(o.fill_price, avg)
    assert math.isclose(o.depth_first, 0.25) and o.first_secs == 30.0
    assert o.notional_btc == 10_000.0 / 40_050.0 + 10_000.0 / 40_030.0
    # each slice: entry fee, the loss to 39,849.5, the stop's fee
    exp = sum(-0.0005 * 10_000 / p + 10_000 * (1 / p - 1 / 39_849.5) - 0.0005 * 10_000 / 39_849.5
              for p in (40_050.0, 40_030.0))  # fmt: skip
    assert math.isclose(o.pnl_btc, exp, rel_tol=1e-9)


def test_a_slice_whose_own_bar_reaches_its_stop_is_stopped_in_that_bar() -> None:
    bars = [FLAT, (40_040.0, 40_060.0, 39_840.0, 39_900.0), FLAT]
    o = et.follow_build(tape(bars), decision(), [et.SliceFill(1, 40_050.5, 39_850.0, 0, "TODAY")])
    assert o.slices == 1 and o.close_k == 1 and o.pnl_btc < 0


def test_simulate_reuses_the_trade_of_identical_slices() -> None:
    bars = [FLAT, HAMMER, (40_011.0, 40_020.0, 40_005.0, 40_018.0), FLAT]
    t = tape(bars)
    memo: dict = {}
    a = et.simulate(t, decision(), et.BY_ID["D00-T1"], GO, NO_TARGET, memo)
    b = et.simulate(t, decision(), et.BY_ID["D25-T1"], GO, NO_TARGET, memo)
    assert len(memo) == 1 and a.pnl_btc == b.pnl_btc and (a.pid, b.pid) == ("D00-T1", "D25-T1")


def test_the_variants_judged_leave_out_the_diagnostics() -> None:
    assert len(et.TESTED) == 24
    assert not any(v.trigger in ("T3b", "ANYb") for v in et.TESTED)
    assert et.BY_ID["D50-ANYb"].diagnostic and not et.BY_ID["D50-ANYa"].diagnostic


# --------------------------------------------------------------------------- part 1, sigma


def test_the_entry_into_the_range_is_the_first_bar_after_one_entirely_outside_it() -> None:
    t = np.arange(0, 300, 30)
    h = np.array([120, 118, 112, 105, 104, 103, 110, 104, 102, 101.0])
    lo = np.array([115, 111, 106, 100, 99, 98, 101, 98, 97, 96.0])
    assert et.entry_bar(t, h, lo, 9, 90.0, 105.0) == 3  # bar 2 (low 106) is the last above it
    assert et.entry_bar(t, h, lo, 1, 90.0, 105.0) is None  # bar 1 itself is outside it
    gap = t.copy()
    gap[5:] += 30
    assert et.entry_bar(gap, h, lo, 9, 90.0, 105.0) is None  # a gap: unknown, not guessed


def test_live_slices_are_timed_from_the_decision_and_the_entry() -> None:
    start = int(T0.timestamp())
    t = np.array([start + 30 * i for i in range(6)])
    h = np.array([40_200, 40_150, 40_090, 40_080, 40_070, 40_075.0])
    lo = np.array([40_150, 40_120, 40_060, 40_050, 40_040, 40_045.0])

    def iso(s: int) -> str:
        return datetime.fromtimestamp(s, tz=UTC).isoformat().replace("+00:00", "Z")

    trade = {
        "trade_id": "7",
        "side": "buy",
        "range_low": 39_900.0,
        "range_high": 40_100.0,
        "decided_at": iso(start + 60),
        "events": [
            {"kind": "signal", "time": iso(start + 60)},
            {
                "kind": "entry",
                "label": "E1",
                "time": iso(start + 100),
                "price": 40_050.0,
                "evidence": {"candle_time": iso(start + 60)},
            },
        ],
    }
    rows = et.live_timing([{"trades": [trade]}], t, h, lo)
    assert len(rows) == 1
    r = rows[0]
    assert r.from_decision == 40 and r.from_governing == 40
    assert (r.from_entry_long, r.from_entry_short) == (40, 10)  # entered during bar 2
    assert r.depth == 0.25
    s = et.timing_summary(rows)["E1-E5"]
    assert s["n"] == 1 and s["entry_60_long"] == 1.0 and s["decision_90"] == 1.0


def test_sigma_defence_needs_the_wall_near_sigma_and_the_defence_direction(tmp_path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    when = T0.replace(tzinfo=None)
    pq.write_table(
        pa.table(
            {
                "kind": ["decision", "decision", "none"],
                "time": [when, when + timedelta(minutes=5), when],
                "direction": ["buy", "buy", "sell"],
                "f_sigma_widths": [0.4, 2.5, 0.1],
            }
        ),
        tmp_path / "rows.parquet",
    )
    ds = [decision(), decision(time=T0 + timedelta(minutes=5)),
          decision(wall_side="call"), decision(time=T0 + timedelta(minutes=10))]  # fmt: skip
    assert et.sigma_defence(tmp_path / "rows.parquet", ds) == [True, False, False, None]


def test_the_report_block_keeps_the_prose(tmp_path: Path) -> None:
    p = tmp_path / "r.md"
    p.write_text("# T\n\nprose\n\n<!-- k:start -->\nold\n<!-- k:end -->\n\nafter\n")
    et.write_block(p, "new", "k")
    assert p.read_text() == "# T\n\nprose\n\n<!-- k:start -->\nnew\n<!-- k:end -->\n\nafter\n"


def test_results_round_trip_and_the_verdict_labels_diagnostics(tmp_path: Path) -> None:
    bars = [FLAT, HAMMER, (40_011.0, 40_020.0, 40_005.0, 40_018.0)] + [FLAT] * 3
    t = tape(bars)
    ds = [decision(time=T0 + timedelta(days=i)) for i in range(2)]
    outs = {
        v.vid: [
            et.simulate(t, d, v, GO, NO_TARGET)
            if v.kind != "place"
            else et.TOutcome(v.vid, False, "x")
            for d in ds
        ]
        for v in et.VARIANTS
    }
    res = et.Results(ds, outs, [True, None], date(2026, 12, 18), date(2026, 12, 19))
    et.save(tmp_path / "r.json", res)
    back = et.load(tmp_path / "r.json")
    assert back.outcomes["D00-T1"][0].slices == res.outcomes["D00-T1"][0].slices
    assert len(back.pairs("TODAY", "out", "c")) == 1
    assert et.verdict("D00-ANYb", back).startswith("diagnostic, not the owner's rule")
    assert et.verdict("D00-T1", back).startswith("REJECT")  # 2 trades: under 30


def test_the_replays_build_slices_are_renumbered_in_fill_order() -> None:
    def row(label: str, fill: float) -> et.SliceTiming:
        return et.SliceTiming("replay", "9", label, "buy", fill, 1.0, 0.0, 2.0, 0.0, None, None,
                              None, "US 13-24")  # fmt: skip

    got = et.renumber([row("E4", 30.0), row("E1", 10.0), row("pullback", 20.0), row("E2", 15.0)])
    assert [r.label for r in got] == ["E1", "E2", "pullback", "E3"]
    assert got[0].from_governing == 10.0  # the replay: from the last 5-minute close
