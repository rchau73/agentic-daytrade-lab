"""Public Deribit history for the research store: DVOL, and 30 s perpetual candles from trades.

Public endpoints only, no key. Everything is written under the research root, never the live
`data/`. The network calls take a `get` (method, params → result) or a `DeribitPublic`, so the
tests pass fakes.
"""

import logging
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pyarrow as pa

from agentic_daytrade_lab.data.candles import Candle, Trade, build_candles
from agentic_daytrade_lab.data.deribit import MAINNET, DeribitPublic, to_ms
from agentic_daytrade_lab.research.store import DERIBIT_PERP, SCHEMA, ResearchStore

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


def day_candles(trades: Iterable[Trade], day: date) -> list[Candle]:
    """The day's closed 30 s candles from its trades (the live candle builder)."""
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    end = start + timedelta(days=1)
    return [c for c in build_candles(trades, THIRTY_S, now=end) if start <= c.start < end]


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
