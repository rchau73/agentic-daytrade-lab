"""The owner's entry context of 2026-12-24 as features for the replay (research, never the bot's
rules): the trend, the pullback, the 30 s RSI 14 and the flow gate's net USD.

The owner's winning manual entries (11:33-11:42 BRT, 14:33-14:42 UTC) had, at the last closed
5-minute candle, a close +86 to +116 bp above the session VWAP (the day's trend) and below the
EMA 9 (-14 to -42 bp, mostly below the SMA 20 too: the pullback); the 30 s RSI 14 had dipped to
30-38; the flow gate read +170 K to +250 K USD of net buying.

- **trend** (`Features5m.trend`): (5 m close - session VWAP) / VWAP in bp, signed for the side
  (positive in the trade's favour: above the VWAP for a buy, below it for a sell). Undefined
  (NaN) for the 5-minute candles that start in the first hour after the 00:00 UTC VWAP reset
  (closes 00:05-01:00): the VWAP of a few candles is the reset artefact the bot already knows,
  not a trend. NaN is never a pass.
- **pullback** (`Features5m.pullback`): the 5 m close on the far side of the EMA 9 from the trend
  (below it for a buy, above it for a sell), and of the SMA 20 too with `sma20=True`.
- **30 s RSI 14** (`rsi30`): `indicators.rsi` over the 30 s closes (Wilder, as the chart).
- **the flow gate's net USD** (`live_net`): the replay's gate reads each closed 30 s bar as one
  flow row ending at its close (`playbook_replay.flow_row`), so a bar's whole volume weighs
  2^(-age / 15 s) from its end; the bot's meter reads one row per second, so the same volume
  spread over the bar's 30 seconds weighs 2^(-age / h) x `LIVE_FLOW_FACTOR` (0.553 for h = 15 s).
  `live_net` turns the replay's net into the meter's scale, so a threshold in the owner's figures
  (150 K USD) means the same in the replay. Checked against the meter rebuilt from 2026-12-24's
  raw trades in `docs/research/entry-filter.md`.

**No look-ahead.** Every series is computed from closed candles only, causally (EMA, SMA, VWAP and
RSI at index i read candles 0..i), and the replay reads index i at candle i's close.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import EMA_PERIOD, RSI_PERIOD, SMA_PERIOD, ema, rsi, sma
from agentic_daytrade_lab.data.indicators import vwap as session_vwap
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.entry_filter import (  # the pure features, shared with the bot
    LIVE_FLOW_FACTOR,
    VWAP_SKIP,
    in_vwap_reset,
    live_net,
    pullback,
    rsi_dipped,
)

__all__ = [
    "LIVE_FLOW_FACTOR",
    "VWAP_SKIP",
    "Features5m",
    "in_vwap_reset",
    "live_net",
    "rsi30",
    "rsi_dipped",
]


def _floats(values: Sequence[float | None]) -> np.ndarray:
    return np.array([math.nan if v is None else v for v in values], dtype=np.float64)


def _sign(direction: Direction) -> int:
    return 1 if direction == "buy" else -1


@dataclass(frozen=True)
class Features5m:
    """The 5-minute features, aligned with the candles by index (NaN: undefined)."""

    close: np.ndarray
    vwap: np.ndarray
    ema9: np.ndarray
    sma20: np.ndarray
    trend_bp: np.ndarray
    """(close - VWAP) / VWAP x 1e4, unsigned; NaN in the VWAP-reset hour."""

    @staticmethod
    def of(candles: Sequence[Candle]) -> "Features5m":
        closes = [c.close for c in candles]
        center = np.array(session_vwap(candles), dtype=np.float64)
        close = np.array(closes, dtype=np.float64)
        reset = np.array([in_vwap_reset(c.start) for c in candles], dtype=bool)
        with np.errstate(divide="ignore", invalid="ignore"):
            trend = (close - center) / center * 1e4
        trend[reset] = math.nan
        return Features5m(
            close=close,
            vwap=center,
            ema9=_floats(ema(closes, EMA_PERIOD)),
            sma20=_floats(sma(closes, SMA_PERIOD)),
            trend_bp=trend,
        )

    def trend(self, i: int, direction: Direction) -> float:
        """The trend in bp, positive in `direction`'s favour; NaN when undefined."""
        return float(_sign(direction) * self.trend_bp[i])

    def pullback(self, i: int, direction: Direction, sma20: bool = False) -> bool:
        """The close on the far side of the EMA 9 from the trend (and of the SMA 20)."""
        close = float(self.close[i])
        if not pullback(close, float(self.ema9[i]), direction):
            return False
        return not sma20 or pullback(close, float(self.sma20[i]), direction)

    def trend_ok(self, i: int, direction: Direction, min_bp: float) -> bool:
        t = self.trend(i, direction)
        return math.isfinite(t) and t >= min_bp

    def setup(self, i: int, direction: Direction, min_bp: float, sma20: bool = False) -> bool:
        """The trend at least `min_bp` in `direction`'s favour and the pullback holds."""
        return self.trend_ok(i, direction, min_bp) and self.pullback(i, direction, sma20)

    def side(self, i: int, min_bp: float, sma20: bool = False) -> Direction | None:
        """The side whose setup holds at candle i, if any (both cannot: the trend has one sign
        once `min_bp` > 0)."""
        for direction in ("buy", "sell"):
            d: Direction = "buy" if direction == "buy" else "sell"
            if self.setup(i, d, min_bp, sma20):
                return d
        return None


def rsi30(closes: Sequence[float]) -> np.ndarray:
    """The 30 s RSI 14 over the closes (Wilder; NaN in the warm-up)."""
    return _floats(rsi(list(closes), RSI_PERIOD))
