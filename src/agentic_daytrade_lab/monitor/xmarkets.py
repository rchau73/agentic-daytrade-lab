"""`GET /api/xmarkets` and the health line (#328): the cross-asset bars the `xmarkets` recorder
writes, read only. A window reads only its own day files (at most `MAX_WINDOW`), never a scan of
the history; the symbol must be one of the recorder's (or DXY), so no free string reaches a path.
"""

from datetime import datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data.xmarkets import (
    BY_SYMBOL,
    DXY_CAVEAT,
    DXY_SYMBOL,
    DXY_WEIGHTS,
    MAX_AGE_S,
    ONE_MINUTE,
    THIRTY_S,
    XBar,
    XmarketStore,
    synthetic_dxy,
)
from agentic_daytrade_lab.monitor.schema import (
    XmarketBarData,
    XmarketDxyBar,
    XmarketInterval,
    XmarketsData,
    XmarketsStatus,
)

DEFAULT_WINDOW = timedelta(days=1)
MAX_WINDOW = timedelta(days=7)
INTERVALS: dict[XmarketInterval, timedelta] = {"1m": ONE_MINUTE, "30s": THIRTY_S}
SYMBOLS = (*BY_SYMBOL, DXY_SYMBOL)


def known(symbol: str) -> bool:
    return symbol in SYMBOLS


class XmarketsReader:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.store = XmarketStore(root)

    def read(
        self, symbol: str, interval: XmarketInterval, start: datetime, end: datetime, now: datetime
    ) -> XmarketsData:
        """`symbol` must be `known`; the window at most `MAX_WINDOW` (the route checks both)."""
        step = INTERVALS[interval]
        if symbol == DXY_SYMBOL:
            legs = [self.store.read(leg, step, start, end) for leg in DXY_WEIGHTS]
            dxy = [
                XmarketDxyBar(start=b.start, open=b.open, close=b.close, in_session=b.in_session)
                for b in synthetic_dxy(*legs)
            ]
            return XmarketsData(
                symbol=symbol, market="Synthetic DXY (3 legs)", interval=interval,
                found=bool(dxy), bars=[], dxy=dxy, caveat=DXY_CAVEAT, as_of=now,
            )  # fmt: skip
        bars = [_bar(b) for b in self.store.read(symbol, step, start, end)]
        return XmarketsData(
            symbol=symbol, market=BY_SYMBOL[symbol].market, interval=interval,
            found=bool(bars), bars=bars, dxy=[], caveat=None, as_of=now,
        )  # fmt: skip

    def status(self, now: datetime) -> XmarketsStatus | None:
        """The health line: None before the recorder's first write."""
        ends = health.xmarkets_last_ends(self.root)
        if not ends:
            return None
        newest = max(ends.values())
        limit = timedelta(seconds=MAX_AGE_S)
        return XmarketsStatus(
            last_bar_end=newest,
            age_s=(now - newest).total_seconds(),
            stale=sorted(s for s, e in ends.items() if now - e > limit),
            stale_after_s=MAX_AGE_S,
        )


def _bar(b: XBar) -> XmarketBarData:
    return XmarketBarData(
        start=b.start, index_open=b.index_open, index_high=b.index_high,
        index_low=b.index_low, index_close=b.index_close, index_updates=b.index_updates,
        mark_close=b.mark_close, funding_rate=b.funding_rate, last_open=b.last_open,
        last_high=b.last_high, last_low=b.last_low, last_close=b.last_close, volume=b.volume,
        quote_volume=b.quote_volume, trades=b.trades, in_session=b.in_session,
        us_cash=b.us_cash, fx_hours=b.fx_hours, source=b.source,
    )  # fmt: skip
