"""The owner's takeovers beside the bot's own path (PRD E9, decision 2026-12-28, item 6).

Per takeover: the owner's path and the bot path's P&L (BTC net of fees, % of B), MAE, risk and
duration; grouped by reason and setup; a shadow hypothesis proposed when enough takeovers of one
reason and setup went the owner's way. A path not ended has no P&L, never a guess. End to end on
the shadow's own lines (`tests/test_takeover_path.py`'s trade), and on hand-written lines.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.analyst.case_study import MIN_CASES
from agentic_daytrade_lab.analyst.narrative import statistics_only
from agentic_daytrade_lab.analyst.report import build_report, markdown
from agentic_daytrade_lab.analyst.stats import statistics
from agentic_daytrade_lab.analyst.takeovers import compare, read_takeovers, summarise
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.shadow import takeover_path as tp
from tests.test_bot import DAY, run
from tests.test_takeover_path import PathWorld, owner_rides_it

T0 = datetime(2026, 12, 18, 12, tzinfo=UTC)


def at(minutes: float) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


def a_trade(number: int, reason: str = "stop too far", *, rule: str = "close inside",
            owner_exit: float = 43_700.0, bot_exit: float | None = 43_600.0,
            ended: bool = True) -> list[dict[str, Any]]:  # fmt: skip
    """A long of 400 USD at 43,500, taken over at 43,490: the owner sells it at `owner_exit`,
    the bot path at `bot_exit` (None: no bot path), its last exit `final` when `ended`."""
    fee = 0.0000001
    lines: list[dict[str, Any]] = [
        {"event": "trade", "trade": number, "direction": "buy", "rule": rule, "time": at(0),
         "decided_at": at(0)},
        {"event": "fill", "trade": number, "kind": "entry", "amount": 400.0, "price": 43_500.0,
         "label": f"{number}-1", "fee": fee, "fee_currency": "BTC", "time": at(1)},
        {"event": "takeover", "action": "taken over", "trade": number, "price": 43_490.0,
         "reason": reason, "note": "too far", "time": at(5)},
        {"event": "fill", "trade": number, "kind": "close", "amount": 400.0,
         "price": owner_exit, "label": f"{number}-c", "fee": fee, "fee_currency": "BTC",
         "time": at(20)},
        {"event": "trade closed", "trade": number, "reason": "flat", "time": at(20)},
    ]  # fmt: skip
    if bot_exit is not None:
        state = {"path": {"mae_pts": 15.0, "risk_btc": 0.0002, "owner_mae_pts": 40.0,
                          "owner_risk_btc": 0.0003, "reason": reason}}  # fmt: skip
        lines += [
            {"event": "shadow entry", "shadow": True, "setup": tp.SETUP, "trade": f"T-{number}",
             "live_trade": number, "time": at(5), "state": state},
            {"event": "shadow exit", "shadow": True, "setup": tp.SETUP, "trade": f"T-{number}",
             "live_trade": number, "price": bot_exit, "fee_btc": 0.0000002,
             "slices": [{"label": f"{number}-1", "size": 400.0}], "final": ended,
             "time": at(35), "state": state},
        ]  # fmt: skip
    return lines


def pnl(price: float, fee: float) -> float:
    return 400.0 * (1 / 43_500.0 - 1 / price) - fee


def test_each_path_is_measured_on_the_position_held_at_the_takeover() -> None:
    [c] = compare(a_trade(1), lambda d: 0.01)
    assert (c.trade_id, c.setup, c.side, c.reason, c.note) == (
        "1",
        "wall range",
        "buy",
        "stop too far",
        "too far",
    )
    assert c.owner_pnl_btc == pytest.approx(pnl(43_700.0, 0.0000001), abs=1e-8)
    assert c.bot_pnl_btc == pytest.approx(pnl(43_600.0, 0.0000002), abs=1e-8)
    assert c.difference_btc == pytest.approx(c.owner_pnl_btc - c.bot_pnl_btc, abs=1e-8)
    assert c.better == "owner"
    assert c.owner_pnl_b_pct == pytest.approx(c.owner_pnl_btc / 0.01 * 100, abs=1e-3)
    assert (c.owner_mae_pts, c.bot_mae_pts) == (40.0, 15.0)
    assert (c.owner_duration_s, c.bot_duration_s) == (15 * 60, 30 * 60)
    assert c.missing == []


def test_a_path_not_ended_or_not_journaled_has_no_result() -> None:
    [open_] = compare(a_trade(1, ended=False), lambda d: None)
    assert open_.bot_pnl_btc is None and open_.better is None and open_.difference_btc is None
    assert "the bot path has not ended" in open_.missing
    assert any("% of B unknown" in m for m in open_.missing)
    assert open_.owner_pnl_b_pct is None and open_.owner_pnl_btc is not None
    [blind] = compare(a_trade(2, bot_exit=None), lambda d: 0.01)
    assert blind.bot_pnl_btc is None and blind.bot_mae_pts is None
    assert any("no bot path journaled" in m for m in blind.missing)
    still = [x for x in a_trade(3) if x["event"] != "trade closed"]
    [running] = compare(still, lambda d: 0.01)
    assert running.owner_pnl_btc is None and "the owner's trade is still open" in running.missing


def test_a_trade_never_taken_over_or_a_test_trade_is_no_case() -> None:
    plain = [x for x in a_trade(1) if x["event"] != "takeover"]
    assert compare(plain, lambda d: 0.01) == []
    test = a_trade(2)
    test[0]["mode"] = "test"
    assert compare(test, lambda d: 0.01) == []


def test_grouped_by_reason_and_setup_and_a_hypothesis_from_enough_cases() -> None:
    lines: list[dict[str, Any]] = []
    for n in range(MIN_CASES):
        lines += a_trade(100 + n, "flow turned against", rule="continuation pullback")
    lines += a_trade(1, "news", owner_exit=43_550.0)  # the bot path did better
    t = summarise(compare(lines, lambda d: 0.01), [])
    reasons = {g.key: g for g in t.by_reason}
    assert reasons["news"].bot_better == 1 and reasons["news"].owner_better == 0
    flow = reasons["flow turned against"]
    assert (flow.count, flow.compared, flow.owner_better) == (MIN_CASES, MIN_CASES, MIN_CASES)
    assert flow.difference_btc > 0 and flow.difference_b_pct is not None
    assert {g.key for g in t.by_setup} == {"continuation", "wall range"}
    [proposal] = t.proposals
    assert proposal.startswith("Run 'flow turned against · continuation' as a shadow hypothesis")
    assert "needs the owner's approval" in proposal
    fewer = summarise(compare(lines[: len(a_trade(1)) * (MIN_CASES - 1)], lambda d: 0.01), [])
    assert fewer.proposals == []


def test_end_to_end_on_the_shadow_s_own_lines_and_in_the_nightly_report(tmp_path: Path) -> None:
    world = PathWorld.at_noon(tmp_path)
    run(lambda: owner_rides_it(world))
    found = read_takeovers(tmp_path, "BTC", DAY, DAY, BooksStore(tmp_path))
    assert found is not None
    [c] = found.cases
    assert c.reason == "stop too far" and c.takeover_price == 43_490.0
    assert c.owner_pnl_btc is not None and c.bot_pnl_btc is not None
    assert c.owner_pnl_b_pct is not None, "the World writes the day's book: B is known"
    # both took X2 first; the owner kept the stop at 43,100 and flattened at market near 43,600,
    # the bot moved it to the break-even that pays the fees (above 43,600) and was stopped there
    assert c.better == "bot" and c.difference_btc is not None and c.difference_btc < 0
    assert c.missing == []
    assert c.bot_mae_pts == 0.0 and c.owner_risk_btc is not None
    assert read_takeovers(tmp_path, "BTC", DAY + timedelta(days=1), DAY + timedelta(days=1)) is None

    stats = statistics("BTC", "day", DAY, tmp_path, BooksStore(tmp_path))
    report = build_report(stats, statistics_only("no model asked"), T0, takeovers=found)
    text = markdown(report)
    assert "## Takeovers: the owner's path and the bot's" in text
    brt = (c.taken_over_at - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")
    assert f"taken over {brt} BRT at 43,490.0: stop too far" in text
    assert "### By reason" in text and "### By setup" in text
    # a period with no takeover: no section, and the report reads as before
    plain = build_report(stats, statistics_only("no model asked"), T0)
    assert plain.takeovers is None and "## Takeovers" not in markdown(plain)
