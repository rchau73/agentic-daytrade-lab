"""The owner's entry conditions of 2026-12-24 as pure features (shared by the replay and the bot's
shadow line): the trend, the pullback, the 30 s RSI 14 and the flow gate's net USD.

The replay (`research/entry_features.py`, `research/playbook_replay.py`) reads them as series; the
bot (`bot/trader.py`) reads them at each 5-minute close from what it already has (the 5-minute
indicators, the 30 s candles of the volume profile, the recent flow rows) and journals one
`entry filter` line: **recorded only, no rule reads it** (`docs/research/entry-filter.md`: 23
replay trades in 10 weeks were too few to judge, so the bot gathers live samples).

- **trend** (`trend_bp`): (5 m close - session VWAP) / VWAP in bp, signed for the side (positive in
  the trade's favour). Undefined (NaN) for a 5-minute candle that starts in the first hour after
  the 00:00 UTC VWAP reset (starts 00:00-00:55, closes 00:05-01:00). NaN is never a pass.
- **pullback** (`pullback`): the 5 m close on the far side of the EMA 9 (or the SMA 20) from the
  trend: below it for a buy, above it for a sell.
- **30 s RSI 14**: `indicators.rsi` over the 30 s closes (Wilder).
- **net USD**: the flow gate's decayed net in the side's direction, in the bot's meter scale
  (`live_net` turns the replay's one-row-per-bar net into it; the bot's gate is already in it).

**The variants** (`VARIANTS`): a decision is kept when its trend is at least `trend_min_bp`, the
pullback below/above the EMA 9 holds and the net USD is at least `min_net_usd`, checked in that
order; the first condition that fails is the reason (`check`), as the replay's tallies.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from agentic_daytrade_lab.trading.entries import DEFAULT_SETTINGS, Direction

EVENT = "entry filter"
"""The bot's journal event (`bot/journal.py`)."""

VWAP_SKIP = timedelta(hours=1)
"""The 5-minute candles that start this soon after 00:00 UTC have no trend (the VWAP reset)."""

ARM_TREND_BP = 50.0
"""The trend the owner's setup needs to be `armed` at a close with no bot decision."""

TREND_FAILS = "trend too weak"
RESET_HOUR = "the VWAP-reset hour (00:00-00:55 UTC): no trend"
NO_PULLBACK = "no pullback (the close is not beyond the EMA 9 against the trend)"
FLOW_FAILS = "flow too weak (or unknown)"


def _live_factor(half_life: float, seconds: int = 30) -> float:
    """The mean weight of one-second rows spread over a bar of `seconds`, relative to the weight
    of one row at the bar's end: (1 / n) x sum_{j<n} 2^(-j / h)."""
    step = 2 ** (-1 / half_life)
    return float((1 - step**seconds) / (seconds * (1 - step)))


LIVE_FLOW_FACTOR = _live_factor(DEFAULT_SETTINGS.gate_half_life.total_seconds())
"""The bot's meter / the replay's gate for the same 30 s volumes (0.553 at a 15 s half-life)."""


def live_net(replay_net: float) -> float:
    """The replay's gate net (one row per 30 s bar) in the bot's meter scale (one per second)."""
    return replay_net * LIVE_FLOW_FACTOR


def sign(direction: Direction) -> int:
    return 1 if direction == "buy" else -1


def in_vwap_reset(start: datetime) -> bool:
    """The candle starts in the first hour after the 00:00 UTC VWAP reset."""
    t = start.astimezone(UTC)
    midnight = datetime(t.year, t.month, t.day, tzinfo=UTC)
    return t - midnight < VWAP_SKIP


def trend_bp(close: float, vwap: float | None, start: datetime) -> float:
    """(close - VWAP) / VWAP x 1e4, unsigned (positive above the VWAP); NaN in the VWAP-reset
    hour or without a VWAP."""
    if in_vwap_reset(start) or vwap is None or not math.isfinite(vwap) or vwap == 0:
        return math.nan
    return (close - vwap) / vwap * 1e4


def pullback(close: float, average: float | None, direction: Direction) -> bool:
    """The close strictly on the far side of `average` (the EMA 9 or the SMA 20) from the trend:
    below it for a buy, above it for a sell. No average: no pullback."""
    if average is None or not math.isfinite(average):
        return False
    return sign(direction) * (close - average) < 0


def rsi_dipped(value: float, direction: Direction, rsi_max: float) -> bool:
    """The 30 s RSI dipped against the trend: <= `rsi_max` for a buy, >= 100 - it for a sell."""
    if not math.isfinite(value):
        return False
    return value <= rsi_max if direction == "buy" else value >= 100 - rsi_max


@dataclass(frozen=True)
class Variant:
    trend_min_bp: float
    min_net_usd: float

    @property
    def name(self) -> str:
        """ "trend50_net100k": the journal's key."""
        return f"trend{self.trend_min_bp:g}_net{self.min_net_usd / 1000:g}k"


VARIANTS = (
    Variant(50.0, 100_000.0),
    Variant(50.0, 150_000.0),
    Variant(80.0, 100_000.0),
    Variant(80.0, 150_000.0),
)
"""The owner's 24/12 conditions in the four combinations the replay ran."""


@dataclass(frozen=True)
class Features:
    """The features at one 5-minute close for one side (NaN: undefined or unknown)."""

    direction: Direction
    trend_bp: float
    """Signed for `direction`: positive in its favour."""
    pullback_ema9: bool
    pullback_sma20: bool
    rsi30: float
    net_usd: float
    """The flow gate's net in `direction` (ours - theirs), USD, the meter's scale."""

    @property
    def defined(self) -> bool:
        return math.isfinite(self.trend_bp)

    def armed(self, min_bp: float = ARM_TREND_BP) -> bool:
        """The owner's setup: the trend at least `min_bp` and the pullback below the EMA 9."""
        return self.defined and self.trend_bp >= min_bp and self.pullback_ema9

    def fields(self) -> dict[str, Any]:
        """The journal's features: NaN as null, rounded."""
        return {
            "trend_bp": _round(self.trend_bp, 1),
            "pullback_ema9": self.pullback_ema9,
            "pullback_sma20": self.pullback_sma20,
            "rsi30": _round(self.rsi30, 2),
            "net_usd": _round(self.net_usd, 0),
        }


def features(
    direction: Direction,
    *,
    start: datetime,
    close: float,
    vwap: float | None,
    ema9: float | None,
    sma20: float | None,
    rsi30: float | None,
    net_usd: float | None,
) -> Features:
    """The features of the 5-minute candle that started at `start` and closed at `close`."""
    return Features(
        direction=direction,
        trend_bp=sign(direction) * trend_bp(close, vwap, start),
        pullback_ema9=pullback(close, ema9, direction),
        pullback_sma20=pullback(close, sma20, direction),
        rsi30=math.nan if rsi30 is None else rsi30,
        net_usd=math.nan if net_usd is None else net_usd,
    )


def trend_side(close: float, vwap: float | None, start: datetime) -> Direction | None:
    """The side the trend favours (above the VWAP: buy); None when undefined or flat."""
    t = trend_bp(close, vwap, start)
    if not math.isfinite(t) or t == 0:
        return None
    return "buy" if t > 0 else "sell"


def check(f: Features, variant: Variant) -> str | None:
    """The first condition of `variant` that fails, None when the decision is kept."""
    if not f.defined:
        return RESET_HOUR
    if not f.trend_bp >= variant.trend_min_bp:
        return TREND_FAILS
    if not f.pullback_ema9:
        return NO_PULLBACK
    if not f.net_usd >= variant.min_net_usd:  # NaN (no flow) fails too
        return FLOW_FAILS
    return None


def verdicts(f: Features) -> dict[str, Any]:
    """`keep` and `reason` for each variant, keyed by its name."""
    reasons = {v.name: check(f, v) for v in VARIANTS}
    return {
        "keep": {name: why is None for name, why in reasons.items()},
        "reason": reasons,
    }


def _round(value: float, places: int) -> float | None:
    return round(value, places) if math.isfinite(value) else None
