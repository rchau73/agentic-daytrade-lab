"""The walls and the day's sigma the chart draws (#28), read from the recorders' stores.

The walls recorder (`adl-walls record`) writes one `WallRow` a minute and the day's sigma at
00:00 UTC (or late, after a restart, #119); the monitor never fetches them from Deribit, so the
page shows exactly what the bot reads. `Levels` re-reads a file only when it changed on disk (a
`stat` each call, cheap), so the server can ask several times a second and send the new walls
within a second of the recorder writing them.
"""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.gexlevels import NEGATIVE, NEUTRAL, POSITIVE
from agentic_daytrade_lab.data.sigma import SigmaRow, open_pct_levels, pct_key
from agentic_daytrade_lab.data.store import SigmaStore, WallStore
from agentic_daytrade_lab.data.walls import RankedWall, StableWalls, WallRow
from agentic_daytrade_lab.monitor.schema import (
    RankedWallData,
    Regime,
    SigmaData,
    SigmaMessage,
    StableWallsData,
    WallsData,
    WallsMessage,
)

REGIMES: dict[str, Regime] = {POSITIVE: "positive", NEGATIVE: "negative", NEUTRAL: "neutral"}
LevelsMessage = WallsMessage | SigmaMessage


def walls_data(row: WallRow) -> WallsData:
    """A recorded row as the `walls` message's data. A row with no chain has no walls."""
    return WallsData(
        computed_at=row.time,
        expiry=row.expiry,
        regime=REGIMES.get(row.regime) if row.regime else None,
        flip=row.flip,
        put=[_ranked(w) for w in row.put_walls],
        call=[_ranked(w) for w in row.call_walls],
        stable_strong=_stable(row.stable("strong")),
        stable_safe=_stable(row.stable("safe")),
    )


def _stable(walls: StableWalls) -> StableWallsData | None:
    """A stable rule's walls (#249), or None when the row has none (before #249, no chain)."""
    if not walls.call and not walls.put:
        return None
    return StableWallsData(
        put=[_ranked(w) for w in walls.put], call=[_ranked(w) for w in walls.call]
    )


def no_walls(now: datetime) -> WallsData:
    """Nothing recorded yet: the page shows "No walls yet"."""
    return WallsData(computed_at=now, expiry=None, regime=None, flip=None, put=[], call=[])


def sigma_data(row: SigmaRow | None) -> SigmaData | None:
    if row is None:
        return None
    return SigmaData(
        day=row.day,
        open=row.open,
        iv=row.iv,
        sd=row.sd,
        levels={str(k): v for k, v in row.levels.items()},
        open_pct={pct_key(pct): price for pct, price in open_pct_levels(row.open).items()},
        late=row.late,
        iv_at=row.iv_at,
    )


def _ranked(wall: RankedWall) -> RankedWallData:
    return RankedWallData(
        rank=wall.rank, wall=wall.strike, low=wall.low, high=wall.high, oi=wall.oi, gex=wall.gex
    )


@dataclass(frozen=True)
class _Seen:
    """A file as last read: a change of path, modification time or size means read it again."""

    path: Path
    mtime_ns: int
    size: int


def _seen(path: Path) -> _Seen | None:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    return _Seen(path, st.st_mtime_ns, st.st_size)


class Levels:
    """The latest walls and today's sigma of one asset, and the walls history of a window."""

    def __init__(self, root: Path, asset: str) -> None:
        self.asset = asset
        self._walls_store = WallStore(root)
        self._sigma_store = SigmaStore(root)
        self._walls_seen: _Seen | None = None
        self._sigma_seen: _Seen | None = None
        self._sigma_day: date | None = None
        self.walls: WallsData | None = None
        self.sigma: SigmaData | None = None

    def snapshot(self, now: datetime) -> list[LevelsMessage]:
        """The current walls and sigma, for a page that just connected.

        It reads the files only the first time: a change found here would reach this page but
        not the others, so changes are left to `refresh`, which the publisher sends to all."""
        if self.walls is None:
            self.refresh(now)
        assert self.walls is not None  # set by refresh
        return [
            WallsMessage(asset=self.asset, ts=now, data=self.walls),
            SigmaMessage(asset=self.asset, ts=now, data=self.sigma),
        ]

    def refresh(self, now: datetime) -> list[LevelsMessage]:
        """Re-read what changed on disk; the messages for what is different from before."""
        out: list[LevelsMessage] = []
        walls = self._latest_walls(now)
        if walls is not None and walls != self.walls:
            self.walls = walls
            out.append(WallsMessage(asset=self.asset, ts=now, data=walls))
        if self.walls is None:  # nothing recorded today or yesterday
            self.walls = no_walls(now)
            out.append(WallsMessage(asset=self.asset, ts=now, data=self.walls))
        day = now.date()
        path = self._sigma_store.path(self.asset, day)
        seen = _seen(path)
        if day != self._sigma_day or seen != self._sigma_seen:
            first = self._sigma_day is None
            self._sigma_day, self._sigma_seen = day, seen
            sigma = sigma_data(self._sigma_store.read(self.asset, day)) if seen else None
            if first or sigma != self.sigma:
                self.sigma = sigma
                out.append(SigmaMessage(asset=self.asset, ts=now, data=sigma))
        return out

    def _latest_walls(self, now: datetime) -> WallsData | None:
        """Today's newest row, else yesterday's; None when the file did not change."""
        for day in (now.date(), now.date() - timedelta(days=1)):
            path = self._walls_store.path(self.asset, day)
            seen = _seen(path)
            if seen is None:
                continue
            if seen == self._walls_seen:
                return None
            self._walls_seen = seen
            rows = self._walls_store.read(self.asset, day)
            if rows:
                return walls_data(rows[-1])
        return None

    def history(self, start: datetime, end: datetime) -> list[WallsData]:
        """The rows computed in [start, end), oldest first (the 1-minute files)."""
        return [
            walls_data(row)
            for day in _days(start, end)
            for row in self._walls_store.read(self.asset, day)
            if start <= row.time < end
        ]


def _days(start: datetime, end: datetime) -> Iterator[date]:
    day = start.date()
    while day <= end.date():
        yield day
        day += timedelta(days=1)
