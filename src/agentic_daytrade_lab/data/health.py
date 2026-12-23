"""Health checks for the recorders (#35): how old is what each one last wrote to disk.

Docker runs these every 30 s inside each recorder's container. They read the files the recorders
already write, so no server is needed, and this module imports only the standard library and
pyarrow: the recorders' CLI also loads DuckDB, httpx and pydantic, and on a busy machine took
6-19 s to start, longer than a health check should.

The paths follow the layouts in `store.py`; tests/test_deploy.py writes with the stores and reads
back here, so the two cannot drift apart unnoticed.

    python -m agentic_daytrade_lab.data.health candles BTC-PERPETUAL   # last closed 30 s candle
    python -m agentic_daytrade_lab.data.health walls BTC               # last wall row
    python -m agentic_daytrade_lab.data.health flow BTC-PERPETUAL      # last flow row (C10: 1 s)
    python -m agentic_daytrade_lab.data.health bot BTC --root /app/bot  # order client connected

The bot (#242) writes no market data: it stamps `<journal root>/health/<ASSET>.json` with the
last time its order client was connected (`connected_at`), at most every few seconds, and only
while connected. A lost connection, or a hung process, leaves the stamp to age.
"""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data import atomic

THIRTY_S = timedelta(seconds=30)
MAX_AGE_S = {
    # A 30 s candle is written when the next one's first trade arrives: under a minute when
    # healthy, two minutes leaves room for a quiet market (the card's threshold).
    "candles": 120.0,
    # A wall row is stamped with the minute it was fetched at: under two minutes when healthy,
    # three allows the one failed fetch the recorder skips on purpose.
    "walls": 180.0,
    # The flow's own limit, C10.
    "flow": 1.0,
    # The bot's order client (#242): not connected for five minutes is a failure to look at.
    "bot": 300.0,
}


def candles_last_end(root: Path, instrument: str, now: datetime) -> datetime | None:
    """When the newest 30 s candle closed (start + 30 s); today's file, else yesterday's."""
    base = root / "candles" / "interval=30s" / f"instrument={instrument}"
    for day in _today_and_yesterday(now):
        path = base / f"date={day}" / "part.parquet"
        if path.exists():
            starts = atomic.read_parquet(path, columns=["start"]).column("start").to_pylist()
            if starts:
                newest: datetime = max(starts)
                return newest.astimezone(UTC) + THIRTY_S
    return None


def walls_last_time(root: Path, asset: str, now: datetime) -> datetime | None:
    """The minute of the newest wall row; today's file, else yesterday's."""
    for day in _today_and_yesterday(now):
        path = root / "walls" / asset / f"{day}.parquet"
        if path.exists():
            times = atomic.read_parquet(path, columns=["time"]).column("time").to_pylist()
            if times:
                newest: datetime = max(times)
                return newest.astimezone(UTC)
    return None


def flow_last_end(root: Path, instrument: str) -> datetime | None:
    """The end of the last flow row, from the `latest.json` the flow recorder rewrites."""
    path = root / "flow" / "features" / f"instrument={instrument}" / "latest.json"
    if not path.exists():
        return None
    return datetime.fromisoformat(json.loads(path.read_text())["end"])


def bot_health_path(root: Path, asset: str) -> Path:
    """Where the bot stamps the last time its order client was connected (#242)."""
    return root / "health" / f"{asset}.json"


def write_bot_connected(root: Path, asset: str, at: datetime) -> None:
    """The bot's stamp: its order client was connected at `at`."""
    payload = {"connected_at": at.astimezone(UTC).isoformat()}
    atomic.write_text(bot_health_path(root, asset), json.dumps(payload))


def bot_connected_at(root: Path, asset: str) -> datetime | None:
    """The last time the bot's order client was connected, from its stamp."""
    path = bot_health_path(root, asset)
    if not path.exists():
        return None
    return datetime.fromisoformat(json.loads(path.read_text())["connected_at"])


def report(what: str, last: datetime | None, now: datetime, max_age_s: float) -> int:
    """Print the age; 0 when it is at most `max_age_s`, else 1 (the health-check convention)."""
    if last is None:
        print(f"{what}: never recorded")
        return 1
    age = now - last
    print(f"{what}: last at {last:%Y-%m-%d %H:%M:%S}Z, {age.total_seconds():.1f} s old")
    return 0 if age <= timedelta(seconds=max_age_s) else 1


def check(kind: str, root: Path, name: str, now: datetime, max_age_s: float | None = None) -> int:
    limit = MAX_AGE_S[kind] if max_age_s is None else max_age_s
    if kind == "candles":
        return report(f"{name} 30s candles", candles_last_end(root, name, now), now, limit)
    if kind == "walls":
        return report(f"{name} walls", walls_last_time(root, name, now), now, limit)
    if kind == "bot":
        return report(f"{name} bot connected", bot_connected_at(root, name), now, limit)
    return report(f"{name} flow", flow_last_end(root, name), now, limit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exit 0 when a recorder's data is fresh.")
    parser.add_argument("kind", choices=sorted(MAX_AGE_S))
    parser.add_argument("name", help="the instrument (candles, flow) or the asset (walls, bot)")
    parser.add_argument(
        "--root", default="data", help="where the Parquet files are (bot: the journal root)"
    )
    parser.add_argument("--max-age", type=float, help="seconds still healthy (default per kind)")
    args = parser.parse_args(argv)
    return check(args.kind, Path(args.root), args.name, datetime.now(UTC), args.max_age)


def _today_and_yesterday(now: datetime) -> tuple[str, str]:
    """Yesterday too, so the check stays right in the first minute after midnight UTC."""
    return now.date().isoformat(), (now.date() - timedelta(days=1)).isoformat()


if __name__ == "__main__":
    raise SystemExit(main())
