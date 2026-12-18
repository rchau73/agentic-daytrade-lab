"""Copy recorded hourly option-chain snapshots, once, into the Day Trade system's own store.

Why a copy: rules research and backtests need months of option chains the system could not have
recorded itself. The owner allowed a one-time duplicate (PRD v3.13). The system owns the copy; it
never reads the source at run time, so the source directory is always an argument and nothing here
knows where it lives.

Source: one file per UTC day, `<dir>/YYYY-MM-DD.csv.gz`, one snapshot per hour (columns in
`COLUMNS`). Target: `<root>/options_chain/asset=<ASSET>/date=YYYY-MM-DD/part.parquet`.
"""

import argparse
import csv
import gzip
import io
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from agentic_daytrade_lab.config import Settings

EXPIRY_HOUR_UTC = 8  # Deribit options expire at 08:00 UTC; the source only gives the date

SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("instrument", pa.string()),
        ("underlying", pa.string()),
        ("underlying_price", pa.float64()),
        ("strike", pa.float64()),
        ("expiry", pa.timestamp("ms", tz="UTC")),
        ("option_type", pa.string()),
        ("bid", pa.float64()),
        ("ask", pa.float64()),
        ("mid", pa.float64()),
        ("mark", pa.float64()),
        ("delta", pa.float64()),
        ("gamma", pa.float64()),
        ("theta", pa.float64()),
        ("vega", pa.float64()),
        ("iv", pa.float64()),  # fractional: 1.6852 means 168.52 %
        ("open_interest", pa.float64()),
        ("dvol_index", pa.float64()),
    ]
)
_FLOATS = {
    "underlying_price", "strike", "bid", "ask", "mid", "mark", "delta", "gamma", "theta", "vega",
    "iv", "open_interest", "dvol_index",
}  # fmt: skip


@dataclass(frozen=True)
class ImportSummary:
    """What an import copied."""

    days: int
    rows: int
    first_day: date | None
    last_day: date | None

    def __str__(self) -> str:
        if not self.days:
            return "nothing copied: no day file with rows of this asset"
        return f"{self.days} days, {self.rows} rows, {self.first_day} to {self.last_day}"


def parse_day(text: str) -> list[dict[str, object]]:
    """The rows of one day file (decoded CSV text), typed for `SCHEMA`.

    An empty cell becomes None, so a missing greek is a null, not a made-up 0.
    """
    rows: list[dict[str, object]] = []
    for raw in csv.DictReader(io.StringIO(text)):
        row: dict[str, object] = {}
        for name in SCHEMA.names:
            if name == "time":
                row[name] = datetime.fromisoformat(raw["date"]).astimezone(UTC)
            elif name == "expiry":
                day = date.fromisoformat(raw["expiry"])
                row[name] = datetime(day.year, day.month, day.day, EXPIRY_HOUR_UTC, tzinfo=UTC)
            elif name in _FLOATS:
                row[name] = float(raw[name]) if raw[name] != "" else None
            else:
                row[name] = raw[name]
        rows.append(row)
    return rows


def import_history(source: Path, root: Path, asset: str) -> ImportSummary:
    """Copy every day file of `source` that has rows of `asset`; safe to run again.

    The source is only opened for reading. A day's Parquet file is replaced as a whole, so a
    re-run writes the same rows, never duplicates.
    """
    days: list[date] = []
    total = 0
    for path in sorted(source.glob("*.csv.gz")):
        try:
            day = date.fromisoformat(path.name.removesuffix(".csv.gz"))
        except ValueError:
            logging.warning("skipping %s: the name is not YYYY-MM-DD.csv.gz", path.name)
            continue
        with gzip.open(path, "rt", newline="") as handle:
            rows = [r for r in parse_day(handle.read()) if r["underlying"] == asset]
        if not rows:
            continue
        target = _target(root, asset, day)
        target.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), target)
        days.append(day)
        total += len(rows)
    return ImportSummary(len(days), total, days[0] if days else None, days[-1] if days else None)


def _target(root: Path, asset: str, day: date) -> Path:
    return root / "options_chain" / f"asset={asset}" / f"date={day.isoformat()}" / "part.parquet"


def main(argv: list[str] | None = None) -> int:
    """`adl-history import --from <dir> [--asset BTC]`; the asset defaults to `ADL_ASSET`."""
    parser = argparse.ArgumentParser(prog="adl-history", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("import", help="copy recorded option-chain day files, once")
    cmd.add_argument("--from", dest="source", required=True, help="directory of YYYY-MM-DD.csv.gz")
    cmd.add_argument("--asset", default=None, help="default: ADL_ASSET")
    cmd.add_argument("--root", default="data", help="where Parquet files go (gitignored)")
    args = parser.parse_args(argv)
    source = Path(args.source)
    if not source.is_dir():
        parser.error(f"--from {source} is not a directory")
    asset = args.asset or Settings().asset
    print(import_history(source, Path(args.root), asset))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
