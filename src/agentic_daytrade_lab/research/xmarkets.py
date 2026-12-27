"""Cross-asset intraday bars for studies (#328): a loader on a regular time grid, the synthetic
DXY, and BTC's rolling in-session correlation and beta with each market, on 30 s and 5 min bars.

The bars are what the `xmarkets` recorder writes under the data root (`data/xmarkets.py`); BTC is
the bot's perpetual from the candle store (30 s and 5 min). Read only; nothing in the bot, the
shadow or `trading/` reads this.

- **The grid.** Every bar start in [start, end) at the interval; a bar the store lacks is NaN,
  never filled. 5-minute bars of a market come from its 1-minute bars: the close of the bucket's
  last minute (missing when that minute is), its session flag with it.
- **Price.** The index price by default: the TradFi perpetuals trade thin outside the session,
  and the FX legs are thin always (#328); `price="last"` takes the traded price.
- **Returns.** Log returns between consecutive grid points, NaN across any missing point (no
  return spans a gap). The synthetic DXY is already a log level: its returns are differences.
- **In session.** A return counts only when both its bars are in the underlying's session
  (`in_session`). Outside, the perpetuals move on crypto flow alone and would inflate the
  correlation with BTC.
- **Rolling.** `cross_asset.rolling` (Pearson; BTC's beta to the market, cov / var), over
  `window` returns, at least 80 % of them present. By default 5 minutes on 30 s bars (10) and an
  hour on 5-minute bars (12).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import numpy as np
import numpy.typing as npt

from agentic_daytrade_lab.data.candles import bucket_start
from agentic_daytrade_lab.data.store import CandleStore
from agentic_daytrade_lab.data.xmarkets import (
    DXY_SYMBOL,
    DXY_WEIGHTS,
    ONE_MINUTE,
    THIRTY_S,
    XBar,
    XmarketStore,
    synthetic_dxy,
)
from agentic_daytrade_lab.research.cross_asset import rolling

Interval = Literal["30s", "5m"]
Price = Literal["index", "last"]
FIVE_MIN = timedelta(minutes=5)
STEP: dict[Interval, timedelta] = {"30s": THIRTY_S, "5m": FIVE_MIN}
DEFAULT_WINDOW: dict[Interval, int] = {"30s": 10, "5m": 12}
BTC = "BTC-PERPETUAL"

Floats = npt.NDArray[np.float64]
Bools = npt.NDArray[np.bool_]
Closing = tuple[float | None, bool]
"""A bar's close (None: missing) and its session flag."""


@dataclass(frozen=True)
class Series:
    """One market on a regular grid: `t` the bar starts (UTC epoch seconds), `value` the close
    (NaN: missing), `in_session` per bar, `log_level` true when `value` is already a log level
    (the synthetic DXY)."""

    t: npt.NDArray[np.int64]
    value: Floats
    in_session: Bools
    log_level: bool = False


@dataclass(frozen=True)
class Rolling:
    """BTC against one market: per grid point (a return's end), the rolling correlation and
    BTC's beta to the market (NaN while the window is short), and the returns used."""

    symbol: str
    interval: Interval
    window: int
    t: npt.NDArray[np.int64]
    btc_returns: Floats
    returns: Floats
    corr: Floats
    beta: Floats

    def last(self) -> tuple[float | None, float | None]:
        """The latest finite correlation and beta (None: none yet)."""
        return _last_finite(self.corr), _last_finite(self.beta)


def grid(start: datetime, end: datetime, step: timedelta) -> list[datetime]:
    first = bucket_start(start.astimezone(UTC), step)
    if first < start:
        first += step
    count = max(0, -(-(end - first) // step))
    return [first + k * step for k in range(count)]


def load(
    data_root: Path,
    symbol: str,
    interval: Interval,
    start: datetime,
    end: datetime,
    price: Price = "index",
) -> Series:
    """A market's closes on the grid; `symbol` DXY: the synthetic dollar index (index prices)."""
    step = STEP[interval]
    starts = grid(start, end, step)
    store = XmarketStore(data_root)
    fine = ONE_MINUTE if interval == "5m" else THIRTY_S
    if symbol == DXY_SYMBOL:
        legs = [store.read(leg, fine, start, end) for leg in DXY_WEIGHTS]
        dxy: dict[datetime, Closing] = {
            b.start: (b.close, b.in_session) for b in synthetic_dxy(*legs)
        }
        return _on_grid(starts, _coarse(dxy, step, fine), log_level=True)
    bars = store.read(symbol, fine, start, end)
    closes: dict[datetime, Closing] = {b.start: (_price(b, price), b.in_session) for b in bars}
    return _on_grid(starts, _coarse(closes, step, fine))


def load_btc(
    data_root: Path, interval: Interval, start: datetime, end: datetime, instrument: str = BTC
) -> Series:
    """BTC's closes on the grid from the candle store; BTC trades 24/7, so always in session."""
    step = STEP[interval]
    candles = CandleStore(data_root).read(instrument, step, start, end)
    closes: dict[datetime, Closing] = {c.start: (c.close, True) for c in candles}
    return _on_grid(grid(start, end, step), closes)


def log_returns(series: Series) -> Floats:
    """Per grid point, the log return from the previous point; NaN at the first and across any
    missing point."""
    v = series.value
    level = v if series.log_level else np.log(np.where(v > 0, v, np.nan))
    out = np.full(len(v), np.nan)
    if len(v) > 1:
        out[1:] = level[1:] - level[:-1]
    return out


def in_session_returns(series: Series) -> Floats:
    """`log_returns` where both bars of the return are in session; NaN elsewhere."""
    r = log_returns(series)
    both = np.zeros(len(r), dtype=bool)
    both[1:] = series.in_session[1:] & series.in_session[:-1]
    return np.where(both, r, np.nan)


def btc_rolling(
    btc: Series, market: Series, symbol: str, interval: Interval, window: int | None = None
) -> Rolling:
    """Pure: BTC's rolling in-session correlation and beta with `market` (the same grid)."""
    if not np.array_equal(btc.t, market.t):
        raise ValueError("BTC and the market must be on the same grid")
    size = window or DEFAULT_WINDOW[interval]
    x = log_returns(btc)
    y = in_session_returns(market)
    x = np.where(np.isfinite(y), x, np.nan)
    return Rolling(
        symbol=symbol,
        interval=interval,
        window=size,
        t=btc.t,
        btc_returns=x,
        returns=y,
        corr=rolling(x, y, size, "corr"),
        beta=rolling(x, y, size, "beta"),
    )


def study(
    data_root: Path,
    symbol: str,
    interval: Interval,
    start: datetime,
    end: datetime,
    window: int | None = None,
    price: Price = "index",
) -> Rolling:
    """Load BTC and one market from the data root, then `btc_rolling`."""
    btc = load_btc(data_root, interval, start, end)
    market = load(data_root, symbol, interval, start, end, price)
    return btc_rolling(btc, market, symbol, interval, window)


def _price(bar: XBar, price: Price) -> float | None:
    return bar.index_close if price == "index" else bar.last_close


def _coarse(
    closes: Mapping[datetime, Closing], step: timedelta, fine: timedelta
) -> Mapping[datetime, Closing]:
    """The close of each `step` bucket: its last `fine` bar's; missing when that bar is."""
    if step == fine:
        return closes
    out: dict[datetime, Closing] = {}
    for start, value in closes.items():
        bucket = bucket_start(start, step)
        if start == bucket + step - fine:
            out[bucket] = value
    return out


def _on_grid(
    starts: list[datetime],
    closes: Mapping[datetime, Closing],
    log_level: bool = False,
) -> Series:
    value = np.full(len(starts), np.nan)
    session = np.zeros(len(starts), dtype=bool)
    for k, start in enumerate(starts):
        close, flag = closes.get(start, (None, False))
        if close is not None:
            value[k] = close
            session[k] = flag
    t = np.array([int(s.timestamp()) for s in starts], dtype=np.int64)
    return Series(t, value, session, log_level)


def _last_finite(values: Floats) -> float | None:
    finite = values[np.isfinite(values)]
    return float(finite[-1]) if len(finite) else None
