"""Public Deribit history for the research store: DVOL, and 30 s and 1 s perpetual candles from
trades.

Public endpoints only, no key. Everything is written under the research root, never the live
`data/`. The network calls take a `get` (method, params → result) or a `DeribitPublic`, so the
tests pass fakes. The 1 s bars can also be built from the live recorder's raw trades
(`live_day_trades`), read from a copy of its folder.
"""

import json
import logging
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import httpx
import pyarrow as pa

from agentic_daytrade_lab.data.candles import Candle, Trade, build_candles
from agentic_daytrade_lab.data.deribit import MAINNET, DeribitPublic, parse_trade, to_ms
from agentic_daytrade_lab.research.store import (
    DERIBIT_PERP,
    DERIBIT_PERP_1S,
    DERIBIT_PERP_1S_LIVE,
    ONE_S,
    SCHEMA,
    ResearchStore,
)

log = logging.getLogger(__name__)

Get = Callable[[str, Mapping[str, Any]], Any]
THIRTY_S = timedelta(seconds=30)
DVOL_RESOLUTION = 3600  # seconds: 1 hour
PERPETUAL = "BTC-PERPETUAL"


def http_get(base: str = MAINNET, timeout: float = 20) -> Get:
    client = httpx.Client(timeout=timeout)

    def get(method: str, params: Mapping[str, Any]) -> Any:
        response = client.get(f"{base}/{method}", params=dict(params))
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise RuntimeError(f"{method}: {body['error']}")
        return body["result"]

    return get


DvolRow = tuple[int, float, float, float, float]


def fetch_dvol(get: Get, currency: str, start: datetime, end: datetime) -> list[DvolRow]:
    """Hourly DVOL candles (ms, open, high, low, close) in [start, end), oldest first.

    Deribit answers the newest 1,000 points of the window and a `continuation`: the end of the
    next (older) page. Pages are followed until the window's start.
    """
    rows: dict[int, DvolRow] = {}
    lo, hi = to_ms(start), to_ms(end)
    while hi > lo:
        result = get(
            "public/get_volatility_index_data",
            {
                "currency": currency,
                "start_timestamp": lo,
                "end_timestamp": hi,
                "resolution": str(DVOL_RESOLUTION),
            },
        )
        page = result.get("data") or []
        for raw in page:
            ms = int(raw[0])
            if lo <= ms < to_ms(end):
                rows[ms] = (ms, float(raw[1]), float(raw[2]), float(raw[3]), float(raw[4]))
        nxt = result.get("continuation")
        if not page or nxt is None or int(nxt) >= hi:
            break
        hi = int(nxt)
    return [rows[k] for k in sorted(rows)]


def day_candles(trades: Iterable[Trade], day: date, interval: timedelta = THIRTY_S) -> list[Candle]:
    """The day's closed candles from its trades (the live candle builder): 30 s by default, or
    1 s (`day_seconds`)."""
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    end = start + timedelta(days=1)
    return [c for c in build_candles(trades, interval, now=end) if start <= c.start < end]


def day_seconds(trades: Iterable[Trade], day: date) -> list[Candle]:
    """The day's 1 s bars: OHLC of the book's trades, buy and sell aggressor volume, the trade
    count; a second without a trade (after the day's first) is a flat bar at the last close.
    Block trades and combo legs set no price, as in the 30 s candles."""
    return day_candles(trades, day, ONE_S)


def candles_table(candles: list[Candle]) -> pa.Table:
    return pa.Table.from_pylist(
        [
            {
                "start": c.start,
                "open": c.open,
                "high": c.high,
                "low": c.low,
                "close": c.close,
                "volume": c.volume,
                "buy_volume": c.buy_volume,
                "sell_volume": c.sell_volume,
                "trades": c.trades,
            }
            for c in candles
        ],
        schema=SCHEMA,
    )


def days_to_fetch(store: ResearchStore, newest: date, days: int) -> list[date]:
    """Newest first, the `days` days ending at `newest`, without those already on disk."""
    have = set(store.days(DERIBIT_PERP, THIRTY_S))
    wanted = [newest - timedelta(days=k) for k in range(days)]
    return [d for d in wanted if d not in have]


def rebuild_trades(
    store: ResearchStore,
    client: DeribitPublic,
    newest: date,
    days: int,
    instrument: str = PERPETUAL,
    sleep: Callable[[float], None] = time.sleep,
    retries: int = 5,
) -> int:
    """Download each missing day's trades, newest first, and write its 30 s candles with buy and
    sell (aggressor) volume. Resumable: a day on disk is skipped, a day is written whole or not at
    all. Returns the number of days written."""
    written = 0
    for day in days_to_fetch(store, newest, days):
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        for attempt in range(retries):
            try:
                t0 = time.monotonic()
                candles = day_candles(
                    client.trades(instrument, start, start + timedelta(days=1)), day
                )
                break
            except (httpx.HTTPError, RuntimeError) as error:
                wait = min(60.0, 5.0 * 2**attempt)
                log.warning("%s: %s; retrying in %.0f s", day, error, wait)
                sleep(wait)
        else:
            log.error("%s: gave up after %d attempts", day, retries)
            continue
        if not candles:
            log.warning("%s: no trades", day)
            continue
        store.write_table(DERIBIT_PERP, THIRTY_S, candles_table(candles))
        written += 1
        log.info("%s: %d candles, %.0f s", day, len(candles), time.monotonic() - t0)
    return written


# --------------------------------------------------------------------------- 1 s bars


def date_range(first: date, last: date) -> list[date]:
    return [first + timedelta(days=k) for k in range((last - first).days + 1)]


def rebuild_seconds(
    store: ResearchStore,
    client: DeribitPublic,
    first: date,
    last: date,
    instrument: str = PERPETUAL,
    sleep: Callable[[float], None] = time.sleep,
    retries: int = 5,
) -> int:
    """Download each day's trades from `first` to `last` (oldest first) and write its 1 s bars
    (`DERIBIT_PERP_1S`), and its 30 s candles too when that day has none: the same trades.
    Resumable: a day with 1 s bars on disk is skipped, a day is written whole or not at all.
    Returns the number of days written."""
    have = set(store.days(DERIBIT_PERP_1S, ONE_S))
    have_30s = set(store.days(DERIBIT_PERP, THIRTY_S))
    days = [d for d in date_range(first, last) if d not in have]
    skipped = len(date_range(first, last)) - len(days)
    log.info("%d days to fetch, %d already on disk", len(days), skipped)
    written = 0
    for day in days:
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        for attempt in range(retries):
            try:
                t0 = time.monotonic()
                trades = list(client.trades(instrument, start, start + timedelta(days=1)))
                break
            except (httpx.HTTPError, RuntimeError) as error:
                wait = min(60.0, 5.0 * 2**attempt)
                log.warning("%s: %s; retrying in %.0f s", day, error, wait)
                sleep(wait)
        else:
            log.error("%s: gave up after %d attempts", day, retries)
            continue
        seconds = day_seconds(trades, day)
        if not seconds:
            log.warning("%s: no trades", day)
            continue
        store.write_table(DERIBIT_PERP_1S, ONE_S, candles_table(seconds))
        if day not in have_30s:
            store.write_table(DERIBIT_PERP, THIRTY_S, candles_table(day_candles(trades, day)))
        written += 1
        log.info("%s: %d trades, %d 1 s bars, %.0f s", day, len(trades), len(seconds),
                 time.monotonic() - t0)  # fmt: skip
    return written


# --------------------------------------------------------------------------- the live recorder


@dataclass(frozen=True)
class LiveDay:
    day: date
    trades: int
    missing: int
    """Trades missing from the recorder's sequence (`trade_seq` gaps): 0 when the day is whole."""
    seconds: int


def live_day_trades(raw_root: Path, day: date, instrument: str = PERPETUAL) -> list[Trade]:
    """The day's trades from the live recorder's raw messages under a copy of its data folder
    (`<raw_root>/flow/raw/instrument=<instrument>/date=<day>/*.parquet`, `FlowStore`'s layout).

    Only the trades channel is read. A trade is filed under the day it was received, so the
    next day's first minute is read too; a trade the stream repeated (a reconnect) is kept once.
    """
    base = raw_root / "flow" / "raw" / f"instrument={instrument}"
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    end = start + timedelta(days=1)
    paths = [str(p) for d in (day, day + timedelta(days=1))
             for p in sorted((base / f"date={d.isoformat()}").glob("*.parquet"))]  # fmt: skip
    if not paths:
        return []
    with duckdb.connect() as db:
        rows = db.execute(
            "SELECT data FROM read_parquet($paths, hive_partitioning = false) "
            "WHERE channel LIKE 'trades.%' AND received_at >= $lo AND received_at < $hi",
            {"paths": paths, "lo": start, "hi": end + timedelta(minutes=1)},
        ).fetchall()
    seen: dict[str, Trade] = {}
    for (data,) in rows:
        raw = json.loads(data)
        for item in raw if isinstance(raw, list) else [raw]:
            trade = parse_trade(item)
            if start <= trade.time < end:
                seen.setdefault(trade.trade_id, trade)
    return sorted(seen.values(), key=lambda t: (t.time, t.seq))


def missing_trades(trades: list[Trade]) -> int:
    """Gaps in the instrument's trade sequence between the first and the last trade."""
    seqs = sorted({t.seq for t in trades if t.seq})
    if len(seqs) < 2:
        return 0
    return seqs[-1] - seqs[0] + 1 - len(seqs)


def live_seconds(
    store: ResearchStore,
    raw_root: Path,
    first: date,
    last: date,
    instrument: str = PERPETUAL,
    source: str = DERIBIT_PERP_1S_LIVE,
) -> list[LiveDay]:
    """The 1 s bars of the recorder's days from `first` to `last`, into `source` (each day
    replaced). A day with no raw trades is skipped; one with sequence gaps is written and its
    gap reported (the recorder was down or reconnecting)."""
    out = []
    for day in date_range(first, last):
        trades = live_day_trades(raw_root, day, instrument)
        if not trades:
            log.warning("%s: no raw trades under %s", day, raw_root)
            continue
        seconds = day_seconds(trades, day)
        store.write_table(source, ONE_S, candles_table(seconds))
        out.append(LiveDay(day, len(trades), missing_trades(trades), len(seconds)))
        log.info("%s: %d trades (%d missing), %d 1 s bars", day, len(trades),
                 out[-1].missing, len(seconds))  # fmt: skip
    return out
