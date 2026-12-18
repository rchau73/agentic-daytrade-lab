"""Minute scheduled task to compute and record 0DTE walls and wall ranges to Parquet."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.data.gex import OptionContract, WallResult, build_wall_result

logger = logging.getLogger(__name__)


def compute_and_record_walls(
    chains: Mapping[str, list[OptionContract]],
    spot_prices: Mapping[str, float],
    settings: Settings,
    now: datetime,
    root: Path = Path("data/walls"),
) -> WallResult:
    """Compute walls for the single configured asset and record every minute to Parquet."""
    asset = settings.asset.upper()

    # Never compute or record for other assets
    contracts = chains.get(asset, [])
    spot = spot_prices.get(asset, 0.0)

    if not contracts:
        reason = f"No 0DTE chain for {asset} on {now.date()}"
        logger.warning(reason)
        return WallResult(
            put_wall=None,
            put_range_low=None,
            put_range_high=None,
            call_wall=None,
            call_range_low=None,
            call_range_high=None,
            next_put=None,
            next_call=None,
            flip=None,
            regime="neutral",
            walls_present=False,
            reason=reason,
        )

    result = build_wall_result(
        contracts=contracts,
        spot=spot,
        half_width_pct=settings.wall_half_width_pct,
        now=now,
    )

    if result.walls_present:
        record_wall_to_parquet(asset, spot, result, now, root)

    return result


def record_wall_to_parquet(
    asset: str,
    spot: float,
    result: WallResult,
    now: datetime,
    root: Path,
) -> Path:
    """Append or write wall record to data/walls/{asset}/YYYY-MM-DD.parquet."""
    asset_dir = root / asset.upper()
    asset_dir.mkdir(parents=True, exist_ok=True)
    file_path = asset_dir / f"{now.strftime('%Y-%m-%d')}.parquet"

    schema = pa.schema(
        [
            ("timestamp", pa.timestamp("ms", tz="UTC")),
            ("asset", pa.string()),
            ("spot", pa.float64()),
            ("put_wall", pa.float64()),
            ("put_range_low", pa.float64()),
            ("put_range_high", pa.float64()),
            ("call_wall", pa.float64()),
            ("call_range_low", pa.float64()),
            ("call_range_high", pa.float64()),
            ("next_put", pa.float64()),
            ("next_call", pa.float64()),
            ("flip", pa.float64()),
            ("regime", pa.string()),
            ("walls_present", pa.bool_()),
        ]
    )

    data: dict[str, list[Any]] = {
        "timestamp": [now.astimezone(UTC)],
        "asset": [asset],
        "spot": [spot],
        "put_wall": [result.put_wall],
        "put_range_low": [result.put_range_low],
        "put_range_high": [result.put_range_high],
        "call_wall": [result.call_wall],
        "call_range_low": [result.call_range_low],
        "call_range_high": [result.call_range_high],
        "next_put": [result.next_put],
        "next_call": [result.next_call],
        "flip": [result.flip],
        "regime": [result.regime],
        "walls_present": [result.walls_present],
    }

    new_table = pa.Table.from_pydict(data, schema=schema)

    if file_path.exists():
        existing_table = pq.read_table(file_path)
        combined_table = pa.concat_tables([existing_table, new_table])
        pq.write_table(combined_table, file_path)
    else:
        pq.write_table(new_table, file_path)

    return file_path
