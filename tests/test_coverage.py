"""Tests for optionsBot storage coverage reporting."""

from pathlib import Path

from agentic_daytrade_lab.data.gex import record_coverage


def test_record_coverage_counts_days(tmp_path: Path) -> None:
    btc_dir = tmp_path / "BTC"
    btc_dir.mkdir(parents=True)

    # 3 covered days, 1 empty day
    (btc_dir / "2026-12-15.parquet").write_bytes(b"data")
    (btc_dir / "2026-12-16.parquet").write_bytes(b"data")
    (btc_dir / "2026-12-17.parquet").write_bytes(b"data")
    (btc_dir / "2026-12-18.parquet").write_bytes(b"")

    coverage = record_coverage(tmp_path, "BTC")

    assert coverage["asset"] == "BTC"
    assert coverage["total_days"] == 4
    assert coverage["covered_days"] == 3
    assert coverage["coverage_pct"] == 75.0


def test_record_coverage_empty_dir(tmp_path: Path) -> None:
    coverage = record_coverage(tmp_path, "ETH")
    assert coverage["total_days"] == 0
    assert coverage["covered_days"] == 0
    assert coverage["coverage_pct"] == 0.0
