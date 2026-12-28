"""The anchored volume profile the 5-minute chart draws (#247): `GET /api/volume-profile`.

Read from the recorders' stores (the same `bot.stores.Stores` the bot reads, so never ahead of
`now`) and computed by the same pure module the bot journals it with
(`data/volume_profile.py`): the anchor (the 5/5 swing where the move started, else the UTC day's
open), the bins of the closed 30 s candles since it, the POC, the 70 % value area and the
high-volume node nearest the range the price is in. Recorded and drawn only: no rule reads it.

The page reads it on load and after each 30 s close while the "Volume profile" switch is on; a
request reads two days of 5-minute candles and the 30 s candles since the anchor, at most two days.

**The day's profile** (#390, `GET /api/volume-profile/day`): the same bins and the same 30 s
computation, anchored at 00:00 UTC (21:00 BRT), the same day as the books, VWAP and sigma. The DOM's
left column draws its buy minus sell per price over the anchored profile. It has no node (the DOM
reads no node; the walls are not read). A request reads the day's 30 s candles (at most 2,880) and
the 5-minute candles since an hour before 00:00 (the bin's width, from the last close). The result
is kept for its 30 s step once that step's candles are all in (its inputs cannot change after),
so many pages, or one page reading twice, compute it once per 30 s; one entry, never per bot tick.
#396: its POC and 70 % value area come from `summarize`, the same rule as the anchored profile's;
the 5 min and 30 s charts draw it too (Swing, Day or Both), and the trade playback reads it as of
the playback time (`at`, not cached: a past step never replaces the live one).
"""

from datetime import UTC, datetime, timedelta

from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data import volume_profile as vpvr
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, swings
from agentic_daytrade_lab.monitor.schema import VolumeBinData, VolumeProfileData


def _floor(now: datetime, step: timedelta) -> datetime:
    """`now` rounded down to a whole `step` of the UTC day (30 s, 5 min)."""
    midnight = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + ((now - midnight) // step) * step


class VolumeProfileReader:
    def __init__(self, stores: Stores, fractal: int = SWING_FRACTAL) -> None:
        self.stores = stores
        self.fractal = fractal
        self._day: tuple[datetime, VolumeProfileData] | None = None
        """#390: the day's profile of the last complete 30 s step, and that step's end."""
        self.day_computed = 0
        """How many times the day's profile was computed (not served from the cache): the
        tests read it."""

    def read_day(self, now: datetime, cache: bool = True) -> VolumeProfileData:
        """The volume profile since 00:00 UTC of `now`'s day (#390): bins, POC and value area
        (#396: `summarize`'s, the anchored profile's own rule), no node. Served from the cache
        while `now` is in the 30 s step it was computed for. `cache` false (#396: the trade
        playback's `at`, a past time) neither reads nor replaces the live entry."""
        step = _floor(now, THIRTY_S)
        cached = self._day
        if cache and cached is not None and cached[0] == step:
            return cached[1].model_copy(update={"as_of": now})
        midnight = _floor(now, timedelta(days=1))
        candles_5m = self.stores.closed(FIVE_MIN, midnight - timedelta(hours=1), now)
        if not candles_5m:
            return empty(self.stores.asset, now)
        thirty = self.stores.closed(THIRTY_S, midnight, now)
        at = vpvr.day_open(candles_5m, now)
        vp = vpvr.summarize(candles_5m, [], thirty, None, now, at=at)
        if vp is None:
            return empty(self.stores.asset, now)
        self.day_computed += 1
        out = data(self.stores.asset, now, vp, candles_5m[-1].close).model_copy(
            update={"node_low": None, "node_high": None, "position": None}
        )
        # the step's inputs are all in: its last 30 s and 5-minute candles closed and recorded
        complete = (
            bool(thirty) and thirty[-1].end == step and candles_5m[-1].end == _floor(now, FIVE_MIN)
        )
        if complete and cache:
            self._day = (step, out)
        return out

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
