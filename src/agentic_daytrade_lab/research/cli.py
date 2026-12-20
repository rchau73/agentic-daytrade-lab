"""`adl-research`: fill the research store and run the history studies.

    adl-research import BTCUSDT_5m_24mo.csv --interval 5m      # an owner's Binance spot export
    adl-research dvol --days 730                               # Deribit DVOL, 1 h, public
    adl-research trades --days 90                              # Deribit perp 30 s from trades
    adl-research volatility --report docs/research/volatility-and-sigma.md
    adl-research defended-levels --report docs/research/defended-levels.md

Everything is written under `--root` (default `research-data/`, git-ignored), never `data/`.
Exports are only read.
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.deribit import DeribitPublic
from agentic_daytrade_lab.research import defended_levels, volatility
from agentic_daytrade_lab.research.downloads import fetch_dvol, http_get, rebuild_trades
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DEFAULT_ROOT,
    ResearchStore,
    parse_interval,
    read_export,
    validate,
)

log = logging.getLogger("adl-research")


def import_export(store: ResearchStore, path: Path, interval_label: str, source: str) -> int:
    interval = parse_interval(interval_label)
    table = read_export(path)
    check = validate(table, interval)
    print(f"{path.name}: {check.text()}")
    if not check.ok:
        print("refused: fix the export (duplicates, order or OHLC)", file=sys.stderr)
        return 1
    files = store.write_table(source, interval, table)
    print(f"wrote {len(files)} day files under {store.root}")
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="adl-research", description=__doc__.split("\n")[0])
    p.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="the research store")
    sub = p.add_subparsers(dest="command", required=True)

    imp = sub.add_parser("import", help="load an exported CSV into the store")
    imp.add_argument("csv", type=Path)
    imp.add_argument("--interval", required=True, help="30s, 5m, ...")
    imp.add_argument("--source", default=BINANCE_SPOT)

    dv = sub.add_parser("dvol", help="download Deribit's DVOL history (1 h)")
    dv.add_argument("--days", type=int, default=730)
    dv.add_argument("--currency", default="BTC")

    tr = sub.add_parser("trades", help="rebuild Deribit perpetual 30 s candles from trades")
    tr.add_argument("--days", type=int, default=90)
    tr.add_argument("--instrument", default="BTC-PERPETUAL")

    vol = sub.add_parser("volatility", help="Study B: DVOL sigma vs realised")
    vol.add_argument("--report", type=Path)

    dl = sub.add_parser("defended-levels", help="Study A: defended levels")
    dl.add_argument("--report", type=Path)
    dl.add_argument("--source", default=BINANCE_SPOT)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # not a line per request
    args = _parser().parse_args(argv)
    store = ResearchStore(args.root)
    now = datetime.now(UTC)
    if args.command == "import":
        return import_export(store, args.csv, args.interval, args.source)
    if args.command == "dvol":
        rows = fetch_dvol(http_get(), args.currency, now - timedelta(days=args.days), now)
        path = store.write_dvol(rows, args.currency)
        print(f"{len(rows)} hourly DVOL rows → {path}")
        return 0
    if args.command == "trades":
        yesterday = (now - timedelta(days=1)).date()
        n = rebuild_trades(store, DeribitPublic(), yesterday, args.days, args.instrument)
        print(f"{n} days written; {len(store.days('deribit-perp', timedelta(seconds=30)))} on disk")
        return 0
    if args.command == "volatility":
        return volatility.run(store, args.report)
    if args.command == "defended-levels":
        return defended_levels.run(store, args.report, args.source)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
