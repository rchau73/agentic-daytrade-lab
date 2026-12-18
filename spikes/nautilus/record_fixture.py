"""Record the spike's fixture: real walls minute by minute, then the trades of the same minutes.

The walls are snapshotted live, once a minute, because a wall row describes what was knowable at
that minute; rebuilding past minutes from today's chain would leak the future into the backtest.
When the walls are done, the trades of the same window are fetched from Deribit's public history.
Public endpoints only, no key. Run once by hand; tests read the files it writes:

    .venv/bin/python -m spikes.nautilus.record_fixture --minutes 15
"""

import argparse
import csv
import gzip
import json
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.deribit import DeribitPublic
from agentic_daytrade_lab.data.walls import WallRow, snapshot
from agentic_daytrade_lab.data.zero_dte import http_get

FIXTURES = Path(__file__).parent / "fixtures"
INSTRUMENT = "BTC-PERPETUAL"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=15)
    args = parser.parse_args(argv)

    rows: list[WallRow] = []
    start = _next_minute(datetime.now(UTC))
    time.sleep((start - datetime.now(UTC)).total_seconds())
    for i in range(args.minutes):
        now = start + timedelta(minutes=i)
        time.sleep(max(0.0, (now - datetime.now(UTC)).total_seconds()))
        rows.append(snapshot("BTC", now, http_get))
        print(f"{now:%H:%M} walls: put {rows[-1].put_wall} call {rows[-1].call_wall}")
    end = start + timedelta(minutes=args.minutes)
    time.sleep(max(0.0, (end - datetime.now(UTC)).total_seconds() + 5))

    trades = list(DeribitPublic().trades(INSTRUMENT, start, end))
    stamp = f"{start:%Y-%m-%dT%H%M}"
    with gzip.open(FIXTURES / f"trades_{stamp}.csv.gz", "wt", newline="") as f:
        out = csv.writer(f)
        out.writerow(["time", "price", "amount", "side", "trade_id", "off_book", "seq"])
        for t in trades:
            row = (t.time.isoformat(), t.price, t.amount, t.side.value, t.trade_id)
            out.writerow([*row, int(t.off_book), t.seq])
    (FIXTURES / f"walls_{stamp}.json").write_text(
        json.dumps([asdict(r) for r in rows], default=str, indent=1)
    )
    print(f"{len(trades)} trades, {len(rows)} wall rows, {start} to {end}")
    return 0


def _next_minute(now: datetime) -> datetime:
    return now.replace(second=0, microsecond=0) + timedelta(minutes=1)


if __name__ == "__main__":
    raise SystemExit(main())
