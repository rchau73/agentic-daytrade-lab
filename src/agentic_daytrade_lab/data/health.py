"""Health checks for the recorders (#35): how old is what each one last wrote to disk.

Docker runs these every 30 s inside each recorder's container. They read the files the recorders
already write, so no server is needed, and this module imports only the standard library and
pyarrow: the recorders' CLI also loads DuckDB, httpx and pydantic, and on a busy machine took
6-19 s to start, longer than a health check should.

The paths follow the layouts in `store.py`; tests/test_deploy.py writes with the stores and reads
back here, so the two cannot drift apart unnoticed.

    python -m agentic_daytrade_lab.data.health candles BTC-PERPETUAL   # last closed 30 s candle
    python -m agentic_daytrade_lab.data.health walls BTC               # last wall row
    python -m agentic_daytrade_lab.data.health flow BTC-PERPETUAL      # flow confirmed (C10: 1.5 s)
    python -m agentic_daytrade_lab.data.health bot BTC --root /app/bot  # order client connected
    python -m agentic_daytrade_lab.data.health xmarkets QQQUSDT    # newest live 1 min bar (#328)
    python -m agentic_daytrade_lab.data.health xmarkets all        # every cross-asset symbol

The cross-asset check reads the newest bar closed from the live stream, not the newest bar on
disk: after each reconnect the recorder backfills from REST, which would keep the files fresh
while the live stream writes nothing (27/12/2026, #328).

The bot (#242) writes no market data: it stamps `<journal root>/health/<ASSET>.json` with the
last time its order client was connected (`connected_at`), at most every few seconds, and only
while connected. A lost connection, or a hung process, leaves the stamp to age.
"""

import argparse
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.data import atomic

THIRTY_S = timedelta(seconds=30)
MAX_AGE_S = {
    # A 30 s candle is written when the next one's first trade arrives: under a minute when
    # healthy, two minutes leaves room for a quiet market (the card's threshold).
    "candles": 120.0,
    # A wall row is stamped with the minute it was fetched at: under two minutes when healthy,
    # three allows the one failed fetch the recorder skips on purpose.
    "walls": 180.0,
    # The flow's own limit, C10: `ConstitutionConfig.max_data_age["flow"]` (1.5 s since
    # 2026-12-28), repeated here because this module must not load pydantic; a test keeps them
    # equal.
    "flow": 1.5,
    # The bot's order client (#242): not connected for five minutes is a failure to look at.
    "bot": 300.0,
    # The cross-asset recorder (#328): a live 1-minute bar is written ~3 s after its minute
    # closes; two minutes allows one missed (`xmarkets.LIVE_MAX_AGE_S`). With 30 s checks and 2
    # retries the container is unhealthy within about 3 minutes of the last live bar.
    "xmarkets": 120.0,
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


GAP_WINDOW = timedelta(hours=24)
"""How far back the monitor looks for a hole in the 30 s candles (#294)."""


def candle_file_paths(root: Path, instrument: str, now: datetime) -> list[Path]:
    """Yesterday's and today's 30 s candle files, oldest first (missing ones too)."""
    base = root / "candles" / "interval=30s" / f"instrument={instrument}"
    return [base / f"date={day}" / "part.parquet" for day in reversed(_today_and_yesterday(now))]


def candle_holes(paths: list[Path]) -> list[tuple[datetime, datetime]]:
    """Every hole in the 30 s candles of `paths` (#294): [the end of a candle, the start of the
    next one) wherever the next one does not start where the last one ended. A hole is a time
    the recorder's feed was lost and the backfill did not fill: since #294 it is never covered
    with flat no-trade candles."""
    starts: list[datetime] = []
    for path in paths:
        if path.exists():
            column = atomic.read_parquet(path, columns=["start"]).column("start").to_pylist()
            starts.extend(s.astimezone(UTC) for s in column)
    starts.sort()
    return [(a + THIRTY_S, b) for a, b in pairwise(starts) if b - a > THIRTY_S]


def newest_candle_hole(
    holes: list[tuple[datetime, datetime]], now: datetime, window: timedelta = GAP_WINDOW
) -> tuple[datetime, datetime] | None:
    """The newest hole that ended within `window` of `now`, or None."""
    recent = [h for h in holes if h[1] > now - window]
    return recent[-1] if recent else None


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


def flow_confirmed(root: Path, instrument: str) -> datetime | None:
    """When the flow recorder last confirmed it was up to date with the exchange: C10's flow
    age counts from it (PRD v3.47). None when nothing was recorded or confirmed yet."""
    path = root / "flow" / "features" / f"instrument={instrument}" / "latest.json"
    if not path.exists():
        return None
    return latest_confirmed(json.loads(path.read_text()))


def latest_confirmed(latest: Mapping[str, Any]) -> datetime | None:
    """The time C10's flow age counts from, in a flow `latest.json` (PRD v3.47).

    `confirmed` when the file has it, None while the recorder has not confirmed (written as
    null, never read as the end). A file from before v3.47 has only `end`, the last row's end:
    the old measure, until the recorder is deployed again.
    """
    if "confirmed" not in latest:
        return datetime.fromisoformat(latest["end"])
    confirmed = latest["confirmed"]
    return None if confirmed is None else datetime.fromisoformat(confirmed)


def bot_health_path(root: Path, asset: str) -> Path:
    """Where the bot stamps the last time its order client was connected (#242)."""
    return root / "health" / f"{asset}.json"


def write_bot_connected(root: Path, asset: str, at: datetime) -> None:
    """The bot's stamp: its order client was connected at `at`."""
    payload = {"connected_at": at.astimezone(UTC).isoformat()}
    atomic.write_text(bot_health_path(root, asset), json.dumps(payload))


def orders_path(root: Path, asset: str) -> Path:
    """Where the bot says how many order requests it has in flight (#393): what a deploy waits
    for (`guard.py`), as it may restart with a trade open."""
    return root / "health" / f"{asset}-orders.json"


IN_FLIGHT_MAX_AGE_S = 30.0
"""#393: an in-flight flag older than this is from a bot that stopped mid-request (a request
times out in seconds): it no longer holds a deploy."""


def write_orders_in_flight(root: Path, asset: str, count: int, at: datetime) -> None:
    payload = {"in_flight": count, "at": at.astimezone(UTC).isoformat()}
    atomic.write_text(orders_path(root, asset), json.dumps(payload))


def orders_in_flight(root: Path, asset: str) -> tuple[int, datetime] | None:
    """(order requests in flight, when the bot said so), or None before its first word."""
    path = orders_path(root, asset)
    if not path.exists():
        return None
    body = json.loads(path.read_text())
    return int(body["in_flight"]), datetime.fromisoformat(body["at"])


def bot_connected_at(root: Path, asset: str) -> datetime | None:
    """The last time the bot's order client was connected, from its stamp."""
    path = bot_health_path(root, asset)
    if not path.exists():
        return None
    return datetime.fromisoformat(json.loads(path.read_text())["connected_at"])


def xmarkets_last_ends(root: Path) -> dict[str, datetime]:
    """Each cross-asset symbol's newest 1-minute bar end, from the `latest.json` the
    `xmarkets` recorder rewrites after each write (#328); empty before its first."""
    path = root / "xmarkets" / "latest.json"
    if not path.exists():
        return {}
    bars = json.loads(path.read_text()).get("bars", {})
    return {str(s): datetime.fromisoformat(str(e)) for s, e in bars.items()}


def xmarkets_live_ends(root: Path) -> dict[str, datetime]:
    """Each cross-asset symbol's newest 1-minute bar end closed from the live stream (#328):
    a REST backfill never moves it. Empty before the first live bar (or in a file written
    before the live ends were kept)."""
    path = root / "xmarkets" / "latest.json"
    if not path.exists():
        return {}
    live = json.loads(path.read_text()).get("live", {})
    return {str(s): datetime.fromisoformat(str(e)) for s, e in live.items()}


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
    if kind == "xmarkets":
        ends = xmarkets_live_ends(root)
        if name != "all":
            return report(f"{name} live 1m bars", ends.get(name), now, limit)
        if not ends:
            return report("xmarkets live 1m bars", None, now, limit)
        codes = [report(f"{s} live 1m bars", e, now, limit) for s, e in sorted(ends.items())]
        return max(codes)
    return report(f"{name} flow", flow_confirmed(root, name), now, limit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exit 0 when a recorder's data is fresh.")
    parser.add_argument("kind", choices=sorted(MAX_AGE_S))
    parser.add_argument(
        "name",
        help="the instrument (candles, flow), the asset (walls, bot), a symbol or 'all' (xmarkets)",
    )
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
