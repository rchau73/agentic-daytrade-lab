"""The anchored volume profile the 5-minute chart draws (#247): `GET /api/volume-profile`.

Read from the recorders' stores (the same `bot.stores.Stores` the bot reads, so never ahead of
`now`) and computed by the same pure module the bot journals it with
(`data/volume_profile.py`): the anchor (the 5/5 swing where the move started, else the UTC day's
open), the bins of the closed 30 s candles since it, the POC, the 70 % value area and the
high-volume node nearest the range the price is in. Recorded and drawn only: no rule reads it.

The page reads it on load and after each 30 s close while the "Volume profile" switch is on; a
request reads two days of 5-minute candles and the 30 s candles since the anchor, at most two days.
"""

from datetime import datetime

from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data import volume_profile as vpvr
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, swings
from agentic_daytrade_lab.monitor.schema import VolumeBinData, VolumeProfileData


class VolumeProfileReader:
    def __init__(self, stores: Stores, fractal: int = SWING_FRACTAL) -> None:
        self.stores = stores
        self.fractal = fractal

    def read(self, now: datetime) -> VolumeProfileData:
        candles_5m = self.stores.closed(FIVE_MIN, now - vpvr.HISTORY, now)
        walls = self.stores.walls_at(now)
        found_swings = swings(candles_5m, self.fractal, self.fractal)
        if not candles_5m:
            return empty(self.stores.asset, now)
        at = vpvr.anchor(candles_5m, found_swings, walls, now)
        since = max(at.time, now - vpvr.HISTORY)
        thirty = self.stores.closed(THIRTY_S, since, now)
        vp = vpvr.summarize(candles_5m, found_swings, thirty, walls, now, at=at)
        if vp is None:
            return empty(self.stores.asset, now)
        return data(self.stores.asset, now, vp, candles_5m[-1].close)


def empty(asset: str, now: datetime) -> VolumeProfileData:
    """No closed 5-minute candle yet: nothing to draw."""
    return VolumeProfileData(
        asset=asset, as_of=now, found=False, anchor_time=None, anchor_price=None,
        anchor_kind=None, ranges_crossed=None, close=None, bin=None, poc=None, va_low=None,
        va_high=None, node_low=None, node_high=None, position=None, bins=[],
    )  # fmt: skip


def data(asset: str, now: datetime, vp: vpvr.VolumeProfile, close: float) -> VolumeProfileData:
    fields = vpvr.journal_fields(vp, close)
    return VolumeProfileData(
        asset=asset,
        as_of=now,
        found=True,
        anchor_time=vp.anchor.time,
        anchor_price=fields["vp_anchor_price"],
        anchor_kind=vp.anchor.kind,
        ranges_crossed=vp.anchor.ranges_crossed,
        close=close,
        bin=vp.profile.width,
        poc=fields["vp_poc"],
        va_low=fields["vp_va_low"],
        va_high=fields["vp_va_high"],
        node_low=fields["vp_node_low"],
        node_high=fields["vp_node_high"],
        position=fields["vp_position"],
        bins=[
            VolumeBinData(
                low=round(b.low, 2),
                high=round(b.high, 2),
                buy=round(b.buy, 2),
                sell=round(b.sell, 2),
                delta=round(b.delta, 2),
            )
            for b in vp.profile.bins
        ],
    )
