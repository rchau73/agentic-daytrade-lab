"""5-minute macro bars from TradingView alerts (ADR 0010): the US 2, 5 and 10-year yields, VIX
and the real DXY, for the Overview's macro panes (the owner, 2026-12-28).

TradingView has no data API for a personal account, and the unofficial clients need the
account's login (against TradingView's terms): neither is used. Instead the owner's TradingView
plan sends one **webhook alert** per symbol at each 5-minute close, from the Pine script in
`docs/operations/tradingview-webhook.md`, and `data/tvhook.py` receives it. This module is the
pure part: what an alert must hold, and where its bar is stored.

**An alert** is a JSON object (TradingView sends no custom header, so the shared secret is in
the body): `{"token", "symbol" ("TVC:US10Y"), "interval" ("5"), "t" (the bar's open, Unix ms),
"o", "h", "l", "c", "v" (the volume in shares; null for an index)}`. It is accepted only when
the token matches (constant-time), the symbol is one of `SYMBOLS` (an ETF's with its volume),
the interval is 5 minutes, the prices are finite, positive and consistent (low <= open,
close <= high) and the bar's open is on a 5-minute boundary, not in the future and at most
`MAX_LAG` old. Anything else is refused with a reason and stores nothing.

**Missing stays missing** (AGENTS.md rule 11): an alert TradingView did not send (the market
closed, a delivery failure) is a missing bar, never a copy of the previous one. Alerts are sent
on the bar's close, so a bar is final: a second alert for the same bar (a retry) replaces it.

**The data's licence:** the bars are served under the owner's TradingView plan. They stay in the
data volume on this machine; they are never committed (the repository is public) or sent on.

**Store** (`<root>/tv/`, atomic writes as the other stores, #176):

    tv/US10Y/date=2026-12-28.parquet   the 5-minute bars of a UTC day, by the bar's open
    tv/latest.json                     each symbol's newest bar open and when it was received
"""

import hmac
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa

from agentic_daytrade_lab.data import atomic

SYMBOLS: Mapping[str, str] = {
    "TVC:US02Y": "US02Y",
    "TVC:US05Y": "US05Y",
    "TVC:US10Y": "US10Y",
    "TVC:VIX": "VIX",
    "TVC:DXY": "DXY",
    # The two largest US spot BTC ETFs (the owner, 2026-12-28): their 5-minute volume, in US
    # hours, as an intraday proxy for TradFi's activity (the flows themselves are daily, #352).
    "NASDAQ:IBIT": "IBIT",
    "CBOE:FBTC": "FBTC",
    "BATS:FBTC": "FBTC",  # Cboe BZX's other names on TradingView
    "AMEX:FBTC": "FBTC",
    # The Nasdaq 100 futures, front month (the owner, 2026-12-30): the Nasdaq's 5-minute trend
    # for the direction study (#424's follow-up, insight 6.2). Nearly 24 h on weekdays.
    "CME_MINI:NQ1!": "NQ1",
    # The same contract on a plan without CME real-time data: TradingView names the delayed feed
    # (10 minutes behind) CME_MINI_DL. Its bars are the same bars, sent late (2026-12-30).
    "CME_MINI_DL:NQ1!": "NQ1",
}
"""The TradingView symbol an alert names -> the name it is stored under."""
NEEDS_VOLUME = frozenset({"IBIT", "FBTC"})
"""The symbols whose alert must carry the bar's volume (the indexes have none: theirs is null)."""
FIVE_MINUTES = timedelta(minutes=5)
MAX_LAG = timedelta(days=3)
"""How old a bar may be when it arrives (TradingView retries for minutes, not days)."""
MAX_LEAD = timedelta(seconds=30)
"""How far past `now` a bar's open may be (clock skew), at most."""
MIN_TOKEN = 32
"""The shared secret's minimum length: the receiver refuses to start with a shorter one."""

BAR_SCHEMA = pa.schema(
    [
        ("start", pa.timestamp("ms", tz="UTC")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("volume", pa.float64()),  # null for an index (no volume): missing, never 0
        ("received", pa.timestamp("ms", tz="UTC")),
    ]
)


@dataclass(frozen=True)
class TvBar:
    """One 5-minute bar of a symbol, as its alert sent it."""

    symbol: str  # the stored name, "US10Y"
    start: datetime
    open: float
    high: float
    low: float
    close: float
    received: datetime
    volume: float | None = None


@dataclass(frozen=True)
class Refused:
    """An alert not stored, and why (logged without the body: it holds the token)."""

    reason: str


def parse_alert(body: Any, token: str, now: datetime) -> TvBar | Refused:
    """The alert's bar, or why it is refused. Pure: `now` is the receiver's clock."""
    if not isinstance(body, Mapping):
        return Refused("not a JSON object")
    sent = body.get("token")
    if not isinstance(sent, str) or not hmac.compare_digest(sent.encode(), token.encode()):
        return Refused("bad token")
    name = SYMBOLS.get(str(body.get("symbol", "")))
    if name is None:
        return Refused(f"symbol not accepted: {str(body.get('symbol', ''))[:20]!r}")
    if str(body.get("interval")) != "5":
        return Refused(f"{name}: interval {str(body.get('interval'))[:8]!r}, not 5 minutes")
    prices = [_price(body.get(k)) for k in ("o", "h", "l", "c")]
    if any(p is None for p in prices):
        return Refused(f"{name}: a price is missing or not a positive number")
    o, h, low, c = (p for p in prices if p is not None)
    if not (low <= min(o, c) and max(o, c) <= h):
        return Refused(f"{name}: high/low do not hold the open and close")
    volume = body.get("v")
    if volume is not None:
        if isinstance(volume, bool) or not isinstance(volume, int | float | str):
            return Refused(f"{name}: the volume is not a number")
        try:
            volume = float(volume)
        except ValueError:
            return Refused(f"{name}: the volume is not a number")
        if not math.isfinite(volume) or volume < 0:
            return Refused(f"{name}: the volume is not a number >= 0")
    elif name in NEEDS_VOLUME:
        return Refused(f"{name}: no volume")
    t = body.get("t")
    if isinstance(t, bool) or not isinstance(t, int | float) or not math.isfinite(t):
        return Refused(f"{name}: no bar time")
    start = datetime.fromtimestamp(t / 1000, UTC)
    if start.timestamp() % FIVE_MINUTES.total_seconds() != 0:
        return Refused(f"{name}: {start:%H:%M:%S} is not a 5-minute bar open")
    if start > now + MAX_LEAD:
        return Refused(f"{name}: bar {start:%Y-%m-%d %H:%M} UTC is in the future")
    if start < now - MAX_LAG:
        return Refused(f"{name}: bar {start:%Y-%m-%d %H:%M} UTC is too old")
    return TvBar(name, start, o, h, low, c, now, volume)


def _price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        p = float(value)
    except ValueError:
        return None
    return p if math.isfinite(p) and p > 0 else None


class TvStore:
    """`<root>/tv/<SYMBOL>/date=<day>.parquet` and `<root>/tv/latest.json`."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.base = root / "tv"

    def path(self, symbol: str, day: date) -> Path:
        return self.base / symbol / f"date={day.isoformat()}.parquet"

    def read_day(self, symbol: str, day: date) -> list[TvBar]:
        path = self.path(symbol, day)
        if not path.exists():
            return []
        rows = atomic.read_parquet(path, use_threads=False).to_pylist()
        return [
            TvBar(
                symbol,
                r["start"],
                r["open"],
                r["high"],
                r["low"],
                r["close"],
                r["received"],
                r.get("volume"),
            )
            for r in rows
        ]

    def add(self, bar: TvBar) -> Path:
        """Store the bar, replacing one with the same open (an alert's retry); one day's file."""
        day = bar.start.date()
        bars = {b.start: b for b in self.read_day(bar.symbol, day)}
        bars[bar.start] = bar
        path = self.path(bar.symbol, day)
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [
            {
                "start": b.start,
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "received": b.received,
            }
            for b in sorted(bars.values(), key=lambda x: x.start)
        ]
        atomic.write_parquet(path, pa.Table.from_pylist(rows, schema=BAR_SCHEMA))
        self._latest(bar)
        return path

    def latest(self) -> dict[str, dict[str, str]]:
        path = self.base / "latest.json"
        if not path.exists():
            return {}
        data: dict[str, dict[str, str]] = json.loads(path.read_text(encoding="utf-8"))
        return data

    def _latest(self, bar: TvBar) -> None:
        latest = self.latest()
        old = latest.get(bar.symbol, {}).get("start")
        if old is None or datetime.fromisoformat(old) <= bar.start:
            latest[bar.symbol] = {
                "start": bar.start.isoformat(),
                "received": bar.received.isoformat(),
            }
            atomic.write_text(self.base / "latest.json", json.dumps(latest, sort_keys=True))
