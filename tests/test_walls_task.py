"""Integration tests for minute task and asset isolation."""

from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.gex import OptionContract
from agentic_daytrade_lab.data.walls_task import compute_and_record_walls


def test_scenario_no_0dte_chain_no_walls(tmp_path: Path) -> None:
    """Scenario: no 0DTE chain, no walls.

    Given the bot's asset has no options expiring today
    Then there are no walls today and the reason is recorded.
    """
    settings = Settings(asset="BTC")
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

    chains: dict[str, list[OptionContract]] = {"BTC": []}
    spots = {"BTC": 40000.0}

    result = compute_and_record_walls(chains, spots, settings, now=now, root=tmp_path)

    assert result.walls_present is False
    assert result.put_wall is None
    assert result.call_wall is None
    assert result.reason is not None
    assert "No 0DTE chain for BTC" in result.reason
    assert not (tmp_path / "BTC").exists()


def test_scenario_one_asset_only(tmp_path: Path) -> None:
    """Scenario: one asset only.

    Given the bot is set to BTC
    Then only BTC's walls are computed and recorded, never ETH's.
    """
    settings = Settings(asset="BTC", wall_half_width_pct=1.25)
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

    btc_contracts = [
        OptionContract(strike=39000.0, is_call=False, open_interest=100.0, mark_iv=0.5),
        OptionContract(strike=41000.0, is_call=True, open_interest=120.0, mark_iv=0.5),
    ]
    eth_contracts = [
        OptionContract(strike=2200.0, is_call=False, open_interest=500.0, mark_iv=0.6),
        OptionContract(strike=2400.0, is_call=True, open_interest=600.0, mark_iv=0.6),
    ]

    chains = {"BTC": btc_contracts, "ETH": eth_contracts}
    spots = {"BTC": 40000.0, "ETH": 2300.0}

    result = compute_and_record_walls(chains, spots, settings, now=now, root=tmp_path)

    assert result.walls_present is True
    assert result.put_wall == 39000.0
    assert result.call_wall == 41000.0

    # BTC file exists
    btc_file = tmp_path / "BTC" / "2026-12-17.parquet"
    assert btc_file.exists()

    # ETH file was never created
    eth_dir = tmp_path / "ETH"
    assert not eth_dir.exists()

    # Verify Parquet content
    table = pq.read_table(btc_file)
    assert table.num_rows == 1
    assert table["asset"][0].as_py() == "BTC"
    assert table["put_range_low"][0].as_py() == 39000.0 * (1 - 0.0125)
