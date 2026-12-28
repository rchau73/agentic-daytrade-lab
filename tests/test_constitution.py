"""The constitution (PRD §9 E3): every rule allows and refuses, exits always pass."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    Allowed,
    ConstitutionConfig,
    Intent,
    Limits,
    MacroEvent,
    Order,
    Refused,
    b_in_btc,
    check_order,
    close_all_due,
    day_limits,
    slice_amount,
)

CFG = ConstitutionConfig()
NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FRESH = {
    "candles_30s": timedelta(seconds=5),
    "walls": timedelta(seconds=30),
    "flow": timedelta(milliseconds=300),
}

# 2026-12-19's book (#168): B = 73,755 USD at the index 45,700, so B_btc = 1.61389497 BTC; a
# slice 14,750 USD; in BTC the daily target +0.01613895, the daily drawdown -0.00807 (-0.00806947),
# the weekly goal +0.04841685 and the weekly drawdown -0.02420842.
B = 73_755.0
INDEX = 45_700.0
B_BTC = b_in_btc(B, INDEX)
SLICE = 14_750.0
TARGET = 0.01613895
DRAWDOWN = -0.00806947
WEEKLY_DRAWDOWN = -0.02420842
SAT = 1e-8  # one satoshi
STATE = AccountState(
    b=B,
    b_btc=B_BTC,
    day_pnl_btc=0.0,
    week_pnl_btc=0.0,
    open_slices=0,
    data_age=FRESH,
)
ENTRY = Order(Intent.ENTRY, slices=1, amount=SLICE)
REENTRY = Order(Intent.REENTRY, slices=1, amount=SLICE)
EXIT = Order(Intent.EXIT, slices=1)
NFP = MacroEvent("NFP", datetime(2026, 12, 18, 13, 30, tzinfo=UTC), high_impact=True)


def rule(decision: Allowed | Refused) -> str:
    return "allowed" if isinstance(decision, Allowed) else decision.rule


def check(state: AccountState = STATE, order: Order = ENTRY, now: datetime = NOON) -> str:
    return rule(check_order(state, order, now, CFG))


def test_a_slice_is_b_over_5_rounded_down_to_the_contract():
    assert slice_amount(B, CFG) == SLICE
    assert slice_amount(74_366.0, CFG) == 14_870.0
    assert slice_amount(203.0, CFG) == 40.0
    assert slice_amount(40.0, CFG) == 0.0  # B / 5 = 8 USD: below one contract
    assert slice_amount(0.0, CFG) == 0.0


def test_a_normal_entry_is_allowed():
    assert check() == "allowed"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (replace(STATE, b=0.0), "C1"),  # no book, or a book from before #152
        (replace(STATE, b=-1.0), "C1"),
        (replace(STATE, b_btc=0.0), "C1"),  # no index to fix B in BTC (#168)
    ],
)
def test_c1_no_b_no_entry(state, expected):
    assert check(state) == expected


@pytest.mark.parametrize(
    ("open_slices", "order", "expected"),
    [
        (4, ENTRY, "allowed"),  # the 5th slice
        (5, ENTRY, "C2"),  # a 6th slice
        (5, REENTRY, "C2"),  # a re-entry may not exceed 5 open slices
        (4, REENTRY, "allowed"),  # a re-entry replaces a slice realised by exit 1
        (0, Order(Intent.ENTRY, slices=1, amount=14_890.0), "allowed"),  # within 1 % rounding
        (0, Order(Intent.ENTRY, slices=1, amount=14_900.0), "C2"),  # bigger than B/5
        (0, Order(Intent.ENTRY, slices=2, amount=29_500.0), "allowed"),
    ],
)
def test_c2_five_slices_of_b_over_5(open_slices, order, expected):
    assert check(replace(STATE, open_slices=open_slices), order) == expected


@pytest.mark.parametrize(
    ("day_pnl", "expected"),
    [(DRAWDOWN + SAT, "allowed"), (DRAWDOWN, "C3"), (-0.01, "C3")],
)
def test_c3_daily_drawdown(day_pnl, expected):
    assert check(replace(STATE, day_pnl_btc=day_pnl)) == expected


def test_c4_target_met_no_new_trade_or_reentry_but_exits_continue():
    target_met = replace(STATE, day_pnl_btc=TARGET, open_slices=2)
    assert check(target_met, ENTRY) == "C4"  # a trade already past its build
    assert check(target_met, REENTRY) == "C4"
    assert check(target_met, EXIT) == "allowed"  # the exit steps and the runner finish
    assert check(replace(STATE, day_pnl_btc=TARGET - SAT)) == "allowed"


def test_c4_target_met_while_building_the_trade_finishes_it():
    # 3 of 5 slices in, the open profit takes the day to +0.0164 BTC: slices 4 and 5 may still
    # go in, because the 5 slices are one trade. A new trade or a re-entry may not.
    building = replace(STATE, day_pnl_btc=0.0164, open_slices=3, building_trade=True)
    assert check(building, ENTRY) == "allowed"
    assert check(building, REENTRY) == "C4"
    assert check(replace(building, open_slices=0), ENTRY) == "C4"  # a new trade
    assert check(replace(building, open_slices=5), ENTRY) == "C2"  # 5 is still the cap


@pytest.mark.parametrize(
    ("week_pnl", "expected"),
    [(WEEKLY_DRAWDOWN + SAT, "allowed"), (WEEKLY_DRAWDOWN, "C5"), (-0.05, "C5")],
)
def test_c5_weekly_drawdown(week_pnl, expected):
    assert check(replace(STATE, week_pnl_btc=week_pnl)) == expected


def test_c6_no_limit_on_the_number_of_trades():
    # Nothing in the state counts trades: only the budget limits them.
    assert "trades" not in {f for f in AccountState.__dataclass_fields__}


def test_c7_every_slice_has_an_exchange_stop():
    assert check(order=Order(Intent.ENTRY, amount=SLICE, has_stop=False)) == "C7"
    assert check(order=Order(Intent.ENTRY, amount=SLICE, has_stop=True)) == "allowed"


@pytest.mark.parametrize("hhmm", [(23, 30), (23, 59), (0, 0), (0, 1)])
def test_c8_the_day_boundary_is_for_the_books_not_for_trading(hhmm):
    # A 24/7 market: entries continue through 00:00 UTC and nothing is closed for it.
    now = NOON.replace(hour=hhmm[0], minute=hhmm[1])
    assert check(now=now) == "allowed"
    assert close_all_due(replace(STATE, open_slices=3), now, CFG) is None


def test_c8_a_carried_trade_counts_in_the_new_day():
    # After 00:00 the day P&L restarts from the marked balance: yesterday's loss of the
    # carried trade no longer blocks, a loss of 0.5 % of B since midnight does.
    carried = replace(STATE, open_slices=3, day_pnl_btc=0.0, week_pnl_btc=-0.0066)
    assert check(carried) == "allowed"
    assert check(replace(carried, day_pnl_btc=DRAWDOWN)) == "C3"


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
        ({"data_age": FRESH | {"flow": timedelta(milliseconds=1500)}}, "allowed"),
        ({"data_age": FRESH | {"flow": timedelta(milliseconds=1600)}}, "C10"),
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
        replace(STATE, day_pnl_btc=-0.011, week_pnl_btc=-0.026),
        replace(STATE, connection_ok=False, data_age={}),
        replace(STATE, b=0.0),
    ],
)
def test_exits_are_never_refused(state):
    assert check(state, EXIT, NOON.replace(hour=23, minute=58)) == "allowed"


def test_refusals_name_the_numbers():
    decision = check_order(replace(STATE, day_pnl_btc=DRAWDOWN), ENTRY, NOON, CFG)
    assert isinstance(decision, Refused)
    assert decision.detail == (
        "daily drawdown -0.00806947 reached -0.00806947 BTC (-0.5% of B 1.61389497 BTC): "
        "no entries until 00:00 UTC"
    )


def test_now_must_be_timezone_aware():
    with pytest.raises(ValueError, match="timezone-aware"):
        check_order(STATE, ENTRY, NOON.replace(tzinfo=None), CFG)


@pytest.mark.parametrize(
    ("state", "now", "reason"),
    [
        (STATE, NOON, None),
        (replace(STATE, kill_switch=True), NOON, "C11"),
        (replace(STATE, day_pnl_btc=DRAWDOWN), NOON, "C3"),
        (STATE, NOON.replace(hour=23, minute=59), None),  # C8: no close at day end
        (replace(STATE, events=(NFP,)), NOON.replace(hour=13, minute=15), "C9"),
        (replace(STATE, events=(NFP,)), NOON.replace(hour=13, minute=31), None),  # already flat
    ],
)
def test_close_all_due(state, now, reason):
    due = close_all_due(state, now, CFG)
    assert (due.split(":")[0] if due else None) == reason


# --- the limits come from the book -------------------------------------------------------------


def test_the_books_limits_are_the_ones_checked():
    """A book's limits (written at 00:00 UTC) stand for the day, whatever the config says now."""
    book = Limits(daily_target=0.01, daily_drawdown=-0.002, weekly_goal=0.03,
                  weekly_drawdown=-0.006)  # fmt: skip
    state = replace(STATE, limits=book)
    assert check(replace(state, day_pnl_btc=-0.002)) == "C3"
    assert check(replace(state, day_pnl_btc=-0.0019)) == "allowed"
    assert check(replace(state, day_pnl_btc=0.01)) == "C4"
    assert check(replace(state, week_pnl_btc=-0.006)) == "C5"
    assert close_all_due(replace(state, day_pnl_btc=-0.002), NOON, CFG) == "C3: daily drawdown"


def test_the_weekly_goal_is_plus_3_percent_of_b_and_only_reported() -> None:
    assert CFG.weekly_goal_pct == 0.03 and CFG.weekly_drawdown_pct == 0.015
    assert day_limits(B_BTC, CFG).weekly_goal == 0.04841685
    assert check(replace(STATE, week_pnl_btc=0.06)) == "allowed"  # a goal, not a limit


def test_the_bands_stay_within_c1() -> None:
    with pytest.raises(ValueError, match="max_margin_band"):
        ConstitutionConfig(margin_band_high=0.2)
    with pytest.raises(ValueError, match="rise"):
        ConstitutionConfig(margin_band_mid=0.04)
    with pytest.raises(ValueError, match="dvol_mid_above"):
        ConstitutionConfig(dvol_mid_above=90.0)
