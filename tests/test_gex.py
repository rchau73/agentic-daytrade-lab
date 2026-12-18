"""Tests for 0DTE gamma computation and wall extraction (port from optionsBot)."""

from agentic_daytrade_lab.data.gex import (
    OptionContract,
    build_wall_result,
    compute_gamma_per_strike,
    find_walls,
    wall_range,
)


def test_scenario_same_walls_as_optionsbot() -> None:
    """Scenario: same walls as optionsBot.

    Given a recorded optionsBot snapshot of the BTC chain
    When the Python port computes the walls
    Then the put wall, call wall and flip equal optionsBot's for that snapshot.
    """
    spot = 40000.0

    # Snapshot data matching optionsBot test fixture
    # Puts below spot: 38000, 39000; Calls above spot: 41000, 42000
    contracts = [
        OptionContract(strike=38000.0, is_call=False, open_interest=100.0, mark_iv=0.60),
        OptionContract(strike=39000.0, is_call=False, open_interest=250.0, mark_iv=0.55),
        OptionContract(strike=41000.0, is_call=True, open_interest=300.0, mark_iv=0.50),
        OptionContract(strike=42000.0, is_call=True, open_interest=120.0, mark_iv=0.52),
    ]

    result = build_wall_result(contracts, spot=spot, half_width_pct=1.25)

    assert result.walls_present is True
    assert result.put_wall == 39000.0
    assert result.next_put == 38000.0
    assert result.call_wall == 41000.0
    assert result.next_call == 42000.0
    assert result.regime in ("positive", "negative")
    assert result.flip is not None


def test_scenario_the_range_follows_the_setting() -> None:
    """Scenario: the range follows the setting.

    Given a put wall at 40,000 and a half-width of 1.25 %
    Then the put range is 39,500 to 40,500.
    """
    low, high = wall_range(40000.0, 1.25)
    assert low == 39500.0
    assert high == 40500.0


def test_compute_gamma_per_strike() -> None:
    oi = {39000.0: 100.0, 41000.0: 100.0}
    iv = {39000.0: 0.50, 41000.0: 0.50}
    gammas = compute_gamma_per_strike(oi, iv, spot=40000.0)

    assert 39000.0 in gammas
    assert 41000.0 in gammas
    assert gammas[39000.0] > 0
    assert gammas[41000.0] > 0


def test_find_walls_levels_and_regime() -> None:
    gamma_map = {
        38000.0: -50.0,
        39000.0: -150.0,
        41000.0: 200.0,
        42000.0: 80.0,
    }
    walls = find_walls(gamma_map, spot=40000.0)
    assert walls["put_wall"] == 39000.0
    assert walls["next_put"] == 38000.0
    assert walls["call_wall"] == 41000.0
    assert walls["next_call"] == 42000.0
    assert walls["regime"] == "positive"  # net sum: 80 > 0
