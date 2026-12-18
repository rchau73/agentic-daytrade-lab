"""The constitution (PRD §9 E3): every rule allows and refuses, exits always pass."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    Allowed,
    ConstitutionConfig,
    Intent,
    MacroEvent,
    Order,
    Refused,
    check_order,
    close_all_due,
    confirmed_band,
    day_budget,
    dvol_band,
)

CFG = ConstitutionConfig()
NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FRESH = {
    "candles_30s": timedelta(seconds=5),
    "walls": timedelta(seconds=30),
    "flow": timedelta(milliseconds=300),
}

# Balance 1,000 USD at 20 % → B = 200 USD, a slice = 40 USD of margin.
STATE = AccountState(
    day_start_balance=1000.0,
    band_pct=0.20,
    day_pnl=0.0,
    week_pnl=0.0,
    open_slices=0,
    data_age=FRESH,
)
ENTRY = Order(Intent.ENTRY, slices=1, margin=40.0)
REENTRY = Order(Intent.REENTRY, slices=1, margin=40.0)
EXIT = Order(Intent.EXIT, slices=1)
NFP = MacroEvent("NFP", datetime(2026, 12, 18, 13, 30, tzinfo=UTC), high_impact=True)


def rule(decision: Allowed | Refused) -> str:
    return "allowed" if isinstance(decision, Allowed) else decision.rule


def check(state: AccountState = STATE, order: Order = ENTRY, now: datetime = NOON) -> str:
    return rule(check_order(state, order, now, CFG))


def test_day_budget_is_the_band_on_the_day_start_balance():
    assert day_budget(STATE, CFG) == 200.0
    assert day_budget(replace(STATE, band_pct=0.50), CFG) == 500.0


def test_a_normal_entry_is_allowed():
    assert check() == "allowed"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (replace(STATE, band_pct=0.50), "allowed"),  # high-DVOL band
        (replace(STATE, band_pct=0.60), "C1"),  # above the highest band
        (replace(STATE, band_pct=0.0), "C1"),
        (replace(STATE, day_start_balance=0.0), "C1"),
    ],
)
def test_c1_budget_band(state, expected):
    assert check(state) == expected


@pytest.mark.parametrize(
    ("open_slices", "order", "expected"),
    [
        (4, ENTRY, "allowed"),  # the 5th slice
        (5, ENTRY, "C2"),  # a 6th slice
        (5, REENTRY, "C2"),  # a re-entry may not exceed 5 open slices
        (4, REENTRY, "allowed"),  # a re-entry replaces a slice realised by exit 1
        (0, Order(Intent.ENTRY, slices=1, margin=40.4), "allowed"),  # within 1 % rounding
        (0, Order(Intent.ENTRY, slices=1, margin=41.0), "C2"),  # bigger than B/5
        (0, Order(Intent.ENTRY, slices=2, margin=80.0), "allowed"),
    ],
)
def test_c2_five_slices_of_b_over_5(open_slices, order, expected):
    assert check(replace(STATE, open_slices=open_slices), order) == expected


@pytest.mark.parametrize(
    ("day_pnl", "expected"), [(-199.0, "allowed"), (-200.0, "C3"), (-250.0, "C3")]
)
def test_c3_daily_loss_limit(day_pnl, expected):
    assert check(replace(STATE, day_pnl=day_pnl)) == expected


def test_c4_target_met_no_new_trade_or_reentry_but_exits_continue():
    target_met = replace(STATE, day_pnl=400.0, open_slices=2)
    assert check(target_met, ENTRY) == "C4"  # a trade already past its build
    assert check(target_met, REENTRY) == "C4"
    assert check(target_met, EXIT) == "allowed"  # the exit steps and the runner finish
    assert check(replace(STATE, day_pnl=399.0)) == "allowed"


def test_c4_target_met_while_building_the_trade_finishes_it():
    # 3 of 5 slices in, the open profit takes the day to +405: slices 4 and 5 may still go
    # in, because the 5 slices are one trade. A new trade or a re-entry may not.
    building = replace(STATE, day_pnl=405.0, open_slices=3, building_trade=True)
    assert check(building, ENTRY) == "allowed"
    assert check(building, REENTRY) == "C4"
    assert check(replace(building, open_slices=0), ENTRY) == "C4"  # a new trade
    assert check(replace(building, open_slices=5), ENTRY) == "C2"  # 5 is still the cap


@pytest.mark.parametrize(("week_pnl", "expected"), [(-599.0, "allowed"), (-600.0, "C5")])
def test_c5_weekly_loss_limit(week_pnl, expected):
    assert check(replace(STATE, week_pnl=week_pnl)) == expected


def test_c6_no_limit_on_the_number_of_trades():
    # Nothing in the state counts trades: only the budget limits them.
    assert "trades" not in {f for f in AccountState.__dataclass_fields__}


def test_c7_every_slice_has_an_exchange_stop():
    assert check(order=Order(Intent.ENTRY, margin=40.0, has_stop=False)) == "C7"
    assert check(order=Order(Intent.ENTRY, margin=40.0, has_stop=True)) == "allowed"


@pytest.mark.parametrize("hhmm", [(23, 30), (23, 59), (0, 0), (0, 1)])
def test_c8_the_day_boundary_is_for_the_books_not_for_trading(hhmm):
    # A 24/7 market: entries continue through 00:00 UTC and nothing is closed for it.
    now = NOON.replace(hour=hhmm[0], minute=hhmm[1])
    assert check(now=now) == "allowed"
    assert close_all_due(replace(STATE, open_slices=3), now, CFG) is None


def test_c8_a_carried_trade_counts_in_the_new_day():
    # After 00:00 the day P&L restarts from the marked balance: yesterday's loss of the
    # carried trade no longer blocks, a loss of 1 B since midnight does.
    carried = replace(STATE, open_slices=3, day_pnl=0.0, week_pnl=-150.0)
    assert check(carried) == "allowed"
    assert check(replace(carried, day_pnl=-200.0)) == "C3"


@pytest.mark.parametrize(
    ("hhmm", "expected"),
    [
        ((13, 14), "allowed"),
        ((13, 15), "C9"),
        ((13, 20), "C9"),
        ((13, 35), "C9"),
        ((13, 36), "allowed"),
    ],
)
def test_c9_release_blackout(hhmm, expected):
    state = replace(STATE, events=(NFP,))
    assert check(state, now=NOON.replace(hour=hhmm[0], minute=hhmm[1])) == expected


def test_c9_ignores_low_impact_events():
    minor = MacroEvent("Fed speaker (minor)", NFP.at, high_impact=False)
    assert check(replace(STATE, events=(minor,)), now=NFP.at) == "allowed"


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"connection_ok": False}, "C10"),
        ({"data_age": FRESH | {"walls": timedelta(minutes=3)}}, "C10"),
        ({"data_age": FRESH | {"flow": timedelta(seconds=1)}}, "allowed"),
        ({"data_age": FRESH | {"flow": timedelta(milliseconds=1100)}}, "C10"),
        ({"data_age": {k: v for k, v in FRESH.items() if k != "flow"}}, "C10"),  # missing feed
        ({}, "allowed"),
    ],
)
def test_c10_fresh_data_and_connection(change, expected):
    assert check(replace(STATE, **change)) == expected


def test_c11_kill_switch_allows_exits_only():
    killed = replace(STATE, kill_switch=True)
    assert check(killed, ENTRY) == "C11"
    assert check(killed, EXIT) == "allowed"


@pytest.mark.parametrize(
    "state",
    [
        replace(STATE, kill_switch=True),
        replace(STATE, day_pnl=-500.0, week_pnl=-900.0),
        replace(STATE, connection_ok=False, data_age={}),
        replace(STATE, band_pct=0.0),
    ],
)
def test_exits_are_never_refused(state):
    assert check(state, EXIT, NOON.replace(hour=23, minute=58)) == "allowed"


def test_refusals_name_the_numbers():
    decision = check_order(replace(STATE, day_pnl=-200.0), ENTRY, NOON, CFG)
    assert isinstance(decision, Refused)
    assert "-1 B (200.00)" in decision.detail


def test_now_must_be_timezone_aware():
    with pytest.raises(ValueError, match="timezone-aware"):
        check_order(STATE, ENTRY, NOON.replace(tzinfo=None), CFG)


@pytest.mark.parametrize(
    ("state", "now", "reason"),
    [
        (STATE, NOON, None),
        (replace(STATE, kill_switch=True), NOON, "C11"),
        (replace(STATE, day_pnl=-200.0), NOON, "C3"),
        (STATE, NOON.replace(hour=23, minute=59), None),  # C8: no close at day end
        (replace(STATE, events=(NFP,)), NOON.replace(hour=13, minute=15), "C9"),
        (replace(STATE, events=(NFP,)), NOON.replace(hour=13, minute=31), None),  # already flat
    ],
)
def test_close_all_due(state, now, reason):
    due = close_all_due(state, now, CFG)
    assert (due.split(":")[0] if due else None) == reason


# --- C1: the DVOL bands (#106; the thresholds are a proposal awaiting the owner) ----------------


@pytest.mark.parametrize(
    ("dvol", "band"), [(30.0, 0.20), (49.99, 0.20), (50.0, 0.35), (79.9, 0.35), (80.0, 0.50)]
)
def test_dvol_bands(dvol: float, band: float) -> None:
    assert dvol_band(dvol, CFG) == band


@pytest.mark.parametrize(
    ("closes", "band"),
    [
        ([], None),
        ([45.0], 0.20),
        ([45.0, 60.0], 0.20),  # one close in the new band: not confirmed
        ([45.0, 60.0, 61.0], 0.35),  # two in a row: confirmed
        ([45.0, 60.0, 45.0, 60.0], 0.20),  # interrupted: the count starts again
        ([45.0, 60.0, 90.0], 0.20),  # two closes, two different bands: neither confirmed
        ([45.0, 90.0, 85.0], 0.50),
        ([90.0, 85.0, 60.0, 40.0], 0.50),  # falling back also needs two closes in one band
        ([90.0, 60.0, 61.0, 40.0], 0.35),
    ],
)
def test_a_band_is_confirmed_after_2_daily_closes(closes: list[float], band: float | None) -> None:
    assert confirmed_band(closes, CFG) == band


def test_the_bands_stay_within_c1() -> None:
    with pytest.raises(ValueError, match="max_band_pct"):
        ConstitutionConfig(band_pct_high=0.6)
    with pytest.raises(ValueError, match="rise"):
        ConstitutionConfig(band_pct_mid=0.10)
    with pytest.raises(ValueError, match="dvol_mid_from"):
        ConstitutionConfig(dvol_mid_from=90.0)


def test_the_weekly_goal_is_plus_3_b() -> None:
    assert CFG.weekly_goal_b == 3.0 and CFG.weekly_loss_b == 3.0
