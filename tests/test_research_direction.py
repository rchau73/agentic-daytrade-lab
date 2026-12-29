"""The direction study (2026-12-29): were look-to-buy and look-to-sell right? No network: hand-made
bars, the replay's own fixtures and a fake journal."""

from dataclasses import asdict, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import direction as di
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import HourlyWalls, Replay
from tests.research_bars import START, bars, flat
from tests.test_research_owner_variants import dip
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

T0 = int(START.timestamp())


def prices(rows: list[tuple[float, float, float, float, float]]) -> di.Prices:
    return di.Prices.of(bars(rows))


# --- outcome 1: the barriers -----------------------------------------------------------------


def test_the_barrier_reached_first_wins_and_the_rest_is_neither() -> None:
    rows = [*flat(100.0, 10), (100.0, 101.5, 99.5, 101.0, 1.0), *flat(101.0, 300)]
    p = prices(rows)
    assert di.barrier(p, T0, 100.0, 1.0, 60) == di.UP
    assert di.barrier(p, T0, 100.0, 3.0, 60) == di.NEITHER
    down = [*flat(100.0, 3), (100.0, 100.2, 98.0, 98.5, 1.0), (98.5, 102.0, 98.5, 101.0, 1.0)]
    assert di.barrier(prices([*down, *flat(101.0, 300)]), T0, 100.0, 1.0, 60) == di.DOWN


def test_one_bar_through_both_barriers_is_both_not_a_guess() -> None:
    rows = [*flat(100.0, 2), (100.0, 102.0, 98.0, 100.0, 1.0), *flat(100.0, 300)]
    assert di.barrier(prices(rows), T0, 100.0, 1.0, 60) == di.BOTH


def test_filler_bars_are_missing_and_a_window_without_its_bars_has_no_outcome() -> None:
    rows = [*flat(100.0, 60), *[(100.0, 100.0, 100.0, 100.0, 0.0)] * 60]  # half of 60 min filler
    p = prices(rows)
    assert di.barrier(p, T0, 100.0, 1.0, 60) is None
    assert di.excursions(p, T0, 100.0, 60) is None
    assert di.barrier(p, T0, 100.0, 1.0, 30) == di.NEITHER  # the first 30 min are whole


def test_the_hit_follows_the_decided_direction_and_the_opposite_is_its_complement() -> None:
    assert di.hit_of(di.UP, "buy") == di.RIGHT and di.hit_of(di.UP, "sell") == di.WRONG
    assert di.hit_of(di.DOWN, "sell") == di.RIGHT and di.hit_of(di.NEITHER, "buy") == di.NEITHER
    assert di.hit_of(None, "buy") is None and di.hit_of(di.UP, None) is None
    assert di.flipped(di.RIGHT) == di.WRONG and di.flipped(di.BOTH) == di.BOTH


def test_excursions_are_bp_of_the_entry() -> None:
    rows = [(100.0, 101.0, 99.5, 100.0, 1.0), *flat(100.0, 300)]
    up, down = di.excursions(prices(rows), T0, 100.0, 30) or (0.0, 0.0)
    assert up == pytest.approx(100.0) and down == pytest.approx(50.0)


# --- outcome 2: the playbook's ---------------------------------------------------------------


def test_the_stop_is_checked_first_in_a_bar_and_pays_two_taker_fees() -> None:
    rows = [(100.0, 103.0, 98.0, 100.0, 1.0), *flat(100.0, 300)]
    got = di.playbook_outcome(prices(rows), T0, "buy", 100.0, 99.0, 102.0, tick=0.5)
    assert got is not None and got[0] == di.STOP_HIT
    assert got[1] == pytest.approx(-100.0 - 2 * di.TAKER_BP)


def test_x1_needs_a_tick_through_and_pays_the_entry_fee_only() -> None:
    at = [(100.0, 102.0, 99.5, 101.0, 1.0), *flat(101.0, 300)]
    got = di.playbook_outcome(prices(at), T0, "buy", 100.0, 99.0, 102.0, tick=0.5)
    assert got is not None and got[0] == di.NEITHER  # touched, not traded through
    through = [(100.0, 102.5, 99.5, 101.0, 1.0), *flat(101.0, 300)]
    got = di.playbook_outcome(prices(through), T0, "buy", 100.0, 99.0, 102.0, tick=0.5)
    assert got == (di.X1_HIT, pytest.approx(200.0 - di.TAKER_BP))
    short = [(100.0, 100.5, 97.5, 98.0, 1.0), *flat(98.0, 300)]
    got = di.playbook_outcome(prices(short), T0, "sell", 100.0, 101.0, 98.0, tick=0.5)
    assert got is not None and got[0] == di.X1_HIT


def test_a_stop_or_target_on_the_wrong_side_is_no_outcome() -> None:
    p = prices(flat(100.0, 300))
    assert di.playbook_outcome(p, T0, "buy", 100.0, 101.0, 102.0) is None
    assert di.playbook_outcome(p, T0, "sell", 100.0, 101.0, 102.0) is None
    assert di.playbook_outcome(p, T0, "buy", 100.0, None, 102.0) is None


# --- the context -----------------------------------------------------------------------------


def test_sma200_side_slope_and_crossings() -> None:
    close = np.r_[np.full(200, 100.0), np.tile([101.0, 99.0], 30)]
    s = di.Sma200.of(close, 60)
    avg, slope, cross = s.at(len(close) - 1)
    assert avg is not None and slope is not None and cross is not None
    assert abs(avg - 100.0) < 0.2 and cross >= 55  # a side market crosses at every bar
    assert di.Sma200.of(np.full(100, 1.0), 60).at(99) == (None, None, None)  # not warm
    rising = di.Sma200.of(np.arange(400, dtype=float) + 100.0, 60)
    _, up, none = rising.at(399)
    assert up is not None and up > 0 and none == 0


def test_the_live_reasons_name_their_rule_and_rank() -> None:
    assert di.live_rule("close inside Call 2 (47,000), positive gamma") == "close inside"
    assert di.live_rule("rejected at Put 1 (45,000), positive gamma") == "rejection"
    assert di.live_rule("continuation: gap -121 ≤ -body 37, RSI 33.8") == "trend continuation"
    assert di.live_rule("trend continuation pullback: high 1 ≥ VWAP") == "continuation pullback"
    assert di.live_rank("rejected at Call 3 (49,000), negative gamma") == 3
    assert di.live_rank("close inside the call range, positive gamma") == 1
    assert di.day_type_of_width(99.8, 100.2) == "normal"
    assert di.day_type_of_width(99.9, 100.1) == "quiet"
    assert di.day_type_of_width(99.7, 100.3) == "high"
    assert di.regime_name("NEGATIVE/ACCELERATION") == "negative"
    assert di.regime_name(None) == "unknown"


# --- the replay's decisions, captured ----------------------------------------------------------


def captured_run(b: Any) -> tuple[di.DecisionReplay, Any]:
    walls = HourlyWalls([walls_row(START)], timedelta(hours=6))
    rep = di.DecisionReplay(series_of(b), walls, DVOL_T, DVOL, di.backtest_config())
    return rep, rep.run()


def test_the_capture_changes_nothing_in_the_replay_and_keeps_every_close() -> None:
    b = dip(buy=0.7)
    rep, run = captured_run(b)
    walls = HourlyWalls([walls_row(START)], timedelta(hours=6))
    plain = Replay(series_of(b), walls, DVOL_T, DVOL, di.backtest_config()).run()
    assert [asdict(d) for d in run.decisions] == [asdict(d) for d in plain.decisions]
    assert [t.pnl_btc for t in run.trades] == [t.pnl_btc for t in plain.trades]
    decisions = [c for c in rep.captured if c.kind == di.DECISION]
    assert len(decisions) == len(run.decisions) and decisions
    first = decisions[0]
    assert first.direction == "buy" and first.rule == "close inside" and first.opened
    assert first.stop is not None and first.stop < first.close
    assert first.stop_opp is not None and first.stop_opp > first.close
    assert any(c.kind == di.NONE for c in rep.captured)


def test_the_rows_measure_each_decision_from_its_close() -> None:
    b = dip(buy=0.7)
    rep, run = captured_run(b)
    filled = {t.number for t in run.trades if t.entries}
    rows = di.backtest_rows(rep.captured, di.Context.of(series_of(b).bars), filled)
    first = next(r for r in rows if r.kind == di.DECISION)
    assert first.direction == "buy" and first.episode_start and first.entered
    assert first.hit_60 == di.RIGHT  # the dip's rise is ~30 range widths
    assert first.width == pytest.approx(first.range_high - first.range_low)  # type: ignore[operator]
    assert first.oos and first.session.startswith("Asia")  # 2026-12-14: held out
    later = [r for r in rows if r.kind == di.DECISION][1:]
    assert later and not later[0].episode_start  # the next close decided the same side


def test_a_negative_gamma_put_close_is_recorded_as_a_refused_buy() -> None:
    from agentic_daytrade_lab.data.gexlevels import NEGATIVE

    walls = HourlyWalls([walls_row(START, NEGATIVE)], timedelta(hours=6))
    rep = di.DecisionReplay(series_of(dip(buy=0.7)), walls, DVOL_T, DVOL, di.backtest_config())
    rep.run()
    blocked = [c for c in rep.captured if c.kind == di.BLOCKED]
    assert blocked and all(c.direction == "buy" and c.opened is None for c in blocked)
    assert not any(c.kind == di.DECISION and c.direction == "buy" for c in rep.captured)


# --- statistics and the decision rule ----------------------------------------------------------


def row(**kw: Any) -> di.DecisionRow:
    base: dict[str, Any] = {c: None for c in di.COLUMNS}
    base.update(
        source="backtest", kind=di.DECISION, time="2026-11-01T00:05:00+00:00",
        day="2026-11-01", oos=False, direction="sell", rule="rejection", reason="",
        episode_start=True, regime="positive", session="Asia 00-08", close=100.0, width=0.4,
        schema=di.ROWS_SCHEMA,
    )  # fmt: skip
    base.update(kw)
    return di.DecisionRow(**base)


def many(n_right: int, n_wrong: int, oos: bool, days: int = 10, **kw: Any) -> list[di.DecisionRow]:
    out = []
    for i in range(n_right + n_wrong):
        d = (date(2026, 12, 1) if oos else date(2026, 11, 1)) + timedelta(days=i % days)
        out.append(
            row(hit_60=di.RIGHT if i < n_right else di.WRONG, oos=oos, day=d.isoformat(), **kw)
        )
    return out


def test_wilson_by_day_and_the_neither_count() -> None:
    rows = [
        *many(20, 30, False, days=7),
        row(hit_60=di.NEITHER),
        row(hit_60=di.BOTH),
        row(hit_60=None),
    ]
    b = di.bucket("x", rows)
    assert (b.right, b.wrong, b.neither, b.n) == (20, 30, 2, 52)
    assert b.p == pytest.approx(0.4) and b.ci is not None and b.ci[0] < 0.4 < b.ci[1]
    assert b.day_ci is not None and b.day_ci[0] < 0.4 < b.day_ci[1]
    assert not b.thin and di.bucket("y", many(5, 5, False)).thin


def test_a_candidate_must_be_wrong_in_sample_and_in_the_held_out_days() -> None:
    wrong_in, wrong_out = di.bucket("a", many(30, 70, False)), di.bucket("a", many(10, 30, True))
    assert di.judge(wrong_in, wrong_out) == "candidate"
    fine_out = di.bucket("a", many(25, 15, True))
    assert di.judge(wrong_in, fine_out) == "watch"
    thin_out = di.bucket("a", many(3, 7, True))
    assert di.judge(wrong_in, thin_out) == "watch"
    assert di.judge(di.bucket("b", many(60, 40, False)), wrong_out) == "-"


def test_the_opposite_trade_beating_it_in_both_halves_is_a_candidate() -> None:
    kw = {"pb_bp": -10.0}
    ins = [replace(r, pb_opp_bp=5.0 + i % 3) for i, r in enumerate(many(50, 50, False, **kw))]
    out = [replace(r, pb_opp_bp=5.0 + i % 3) for i, r in enumerate(many(20, 20, True, **kw))]
    assert di.judge(di.bucket("c", ins), di.bucket("c", out)) == "candidate"


def test_the_splits_count_what_was_looked_at_and_rank_the_wrong_ones() -> None:
    back = [*many(30, 70, False), *many(10, 30, True), *many(60, 40, False, direction="buy")]
    vs, looked = di.verdicts(back, [])
    assert looked == len(vs) and looked >= 2  # sells and buys, one bucket a split each
    wrong = di.guess_wrong(vs)
    assert wrong and wrong[0].verdict == "candidate" and wrong[0].name.startswith("sell")
    assert all(v.ins.p is not None and v.ins.p < 0.5 for v in wrong)


def test_the_report_leads_with_the_verdict(tmp_path: Path) -> None:
    back = [*many(30, 70, False), *many(10, 30, True), row(kind=di.NONE, direction=None)]
    side: dict[str, Any] = {}
    text = di.render(back, many(5, 5, True, direction="buy"), ps.FIRST, ps.LAST, side)
    assert text.index("The verdict") < text.index("The rules that make us guess wrong")
    assert "Candidates to change" in text and side["buckets_looked_at"] > 0
    assert "look to sell was right **30** times and wrong **70**" not in text  # IS + OOS: 40/100
    assert "look to sell was right **40** times and wrong **100**" in text


# --- the rows on disk, live, the CLI ------------------------------------------------------------


def test_the_rows_round_trip_with_their_schema(tmp_path: Path) -> None:
    rows = [row(hit_60=di.RIGHT, rank=2, stop=101.0), row(kind=di.NONE, direction=None)]
    path = tmp_path / "rows.parquet"
    di.save_rows(rows, path)
    assert di.load_rows(path) == rows


def journal(when: datetime, side: str, close: float) -> dict[str, Any]:
    return {
        "trades": [{"trade_id": "1", "decided_at": when.isoformat(), "slices": 2}],
        "events": [
            {
                "time": when.isoformat().replace("+00:00", "Z"),
                "kind": "signal",
                "side": side,
                "price": close,
                "reason": "close inside Put 1 (45,550), positive gamma",
                "evidence": {
                    "close": close,
                    "range_low": 45_458.9,
                    "range_high": 45_641.1,
                    "range_side": "put",
                    "regime": "POSITIVE/PINNING",
                    "gate": True,
                    "ema9": 45_600.0,
                    "sma20": 45_650.0,
                    "rsi14": 35.0,
                },
            },
            {"time": when.isoformat(), "kind": "continuation", "side": None},
        ],
    }


def test_the_live_signals_become_rows_measured_on_the_monitors_candles() -> None:
    b = dip(buy=0.7)
    cs = [
        {
            "tf": "30s",
            "start": datetime.fromtimestamp(int(t), UTC).isoformat(),
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "volume": v,
            "buy_volume": v * 0.7,
            "sell_volume": v * 0.3,
            "closed": True,
        }
        for t, o, h, lo, c, v in zip(b.t, b.o, b.h, b.low, b.c, b.v, strict=True)
    ]
    bars_ = di.live_bars(cs)
    assert len(bars_) == len(b) and bars_.c[-1] == b.c[-1]
    when = START + timedelta(minutes=125)
    rows = di.live_rows([journal(when, "buy", float(b.c[249]))], bars_)
    assert len(rows) == 1
    r = rows[0]
    assert r.source == "live" and r.rule == "close inside" and r.rank == 1
    assert r.regime == "positive" and r.flow_go is True and r.entered is True
    assert r.hit_60 == di.RIGHT and r.day_type == "normal" and r.stop is not None


def test_the_cli_parses_and_needs_the_cache_for_report_only(tmp_path: Path) -> None:
    args = cli._parser().parse_args(["--root", str(tmp_path), "direction", "--no-live"])
    assert args.first == ps.FIRST and args.last == ps.LAST and args.no_live
    code = cli.main(
        ["--root", str(tmp_path), "direction", "--no-live", "--report-only", "--no-report"]
    )
    assert code == 1


def test_wrong_lately_is_found_on_the_held_out_days_and_is_never_a_candidate() -> None:
    back = [*many(60, 40, False), *many(10, 30, True)]  # fine in sample, wrong held out
    vs, _ = di.verdicts(back, [])
    lately = di.wrong_lately(vs)
    assert lately and all(v.verdict != "candidate" for v in lately)
    assert all(v.oos.ci is not None and v.oos.ci[1] < 0.5 for v in lately)


def test_the_month_table_has_a_row_per_month_and_side() -> None:
    rows = [*many(6, 4, False), *many(3, 7, True, direction="buy")]
    table = di.month_table(rows)
    assert len(table) == 2 + 2  # the head, 2026-11 sells, 2026-12 buys
    assert "| 2026-11 | look to sell | 6 | 4 |" in table[2]
