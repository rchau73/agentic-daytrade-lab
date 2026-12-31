"""One minute's 0DTE walls: the chain in, a `WallRow` out.

Chain (#52) -> per-strike GEX (#50) -> call/put walls, flip, regime (#51) -> ranges around the
walls (#53), as wide as the day's type says (#99), plus the 2nd and 3rd wall a side with their
ranges (#84). The walls are ranked by gamma exposure on each side of the price (#104). The call
and the put ranges may have their own widths (#166); the row records each side's. Every
step already exists on its own; this module only joins them, so the recorder and later the
strategy see exactly the numbers the tested parts give.

Beside today's walls the recorder writes the stable walls in shadow (#249, `stable_walls`): the
same shape, under `stable_strong_*` and `stable_safe_*`. Nothing the bot trades reads them, and
files written before #249 have none (they read as empty lists).
"""

import logging
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pyarrow as pa

from agentic_daytrade_lab.data.gex import OptionRow, StrikeGEX, strike_gex
from agentic_daytrade_lab.data.gexlevels import StrikeRow, Wall, levels, walls
from agentic_daytrade_lab.data.wall_range import (
    DEFAULT_RANGE_RULE,
    PerSide,
    RangeSettings,
    RangeSide,
    day_type,
    half_width_pct,
    side_rule,
    wall_range,
)
from agentic_daytrade_lab.data.zero_dte import ChainRow, Get, zero_dte_chain

if TYPE_CHECKING:  # stable_walls imports this module
    from agentic_daytrade_lab.data.stable_walls import StableShadow

NO_CHAIN = "no 0DTE chain"
NO_CHAIN_1DTE = "no 1DTE chain"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RankedWall:
    """One of the top walls of a side, with its range. Rank 1 is the row's call_wall/put_wall.

    `gex` (USD gamma exposure of the side) and `oi` (the side's open interest, BTC) are None in
    files written before #104, whose walls were ranked by open interest.
    """

    rank: int
    strike: float
    low: float
    high: float
    gex: float | None = None
    oi: float | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RankedWall":
        """A wall as read from Parquet; an old file's extra `dominance` (#84) is dropped."""
        known = {f.name for f in fields(cls)}
        return cls(**{key: value for key, value in raw.items() if key in known})


@dataclass(frozen=True)
class StableWalls:
    """One stable rule's walls of a minute (#249): ranked like today's, in shadow."""

    call: list[RankedWall]
    put: list[RankedWall]


STABLE_SETS = ("strong", "safe")
"""The stable rules recorded in shadow (#249); their columns are `stable_<set>_call_walls`..."""
RANKED_KEYS = (
    "call_walls",
    "put_walls",
    *(f"stable_{name}_{side}_walls" for name in STABLE_SETS for side in ("call", "put")),
)


@dataclass(frozen=True)
class WallRow:
    """What the walls looked like at one minute. Fields are None when there was no chain."""

    time: datetime  # UTC, the minute the row describes
    asset: str
    spot: float | None
    expiry: datetime | None
    call_wall: float | None
    put_wall: float | None
    call_low: float | None
    call_high: float | None
    put_low: float | None
    put_high: float | None
    flip: float | None  # None also when the profile never crosses zero
    regime: str | None
    score: float | None
    reason: str | None = None  # why there are no walls; None for a normal row
    # Ranked 1..3, strongest first; empty with no chain, and in files written before #84.
    call_walls: list[RankedWall] = field(default_factory=list)
    put_walls: list[RankedWall] = field(default_factory=list)
    # The UTC day's type and the half-width (percent) the ranges used (#99); None before #99.
    # Since #166 each side's is recorded too; `half_width_pct` is then the width both sides
    # used, or None when the call and put widths differ. None for both before #166.
    day_type: str | None = None
    half_width_pct: float | None = None
    call_half_width_pct: float | None = None
    put_half_width_pct: float | None = None
    # The stable walls in shadow (#249), ranked as above; empty in files written before #249,
    # with no chain, and when the recorder kept no stable rankers. Never traded.
    stable_strong_call_walls: list[RankedWall] = field(default_factory=list)
    stable_strong_put_walls: list[RankedWall] = field(default_factory=list)
    stable_safe_call_walls: list[RankedWall] = field(default_factory=list)
    stable_safe_put_walls: list[RankedWall] = field(default_factory=list)

    def stable(self, name: str) -> StableWalls:
        """One stable rule's walls (`strong` or `safe`); empty lists when not recorded."""
        if name not in STABLE_SETS:
            raise ValueError(f"no stable walls named {name!r}")
        return StableWalls(
            call=getattr(self, f"stable_{name}_call_walls"),
            put=getattr(self, f"stable_{name}_put_walls"),
        )

    def width_pct(self, side: RangeSide) -> float | None:
        """The half-width one side's ranges used: its own (#166), else the row's one width."""
        own = self.call_half_width_pct if side == "call" else self.put_half_width_pct
        return own if own is not None else self.half_width_pct

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "WallRow":
        """A row as read from Parquet: the ranked walls come back as dicts, or are missing (before
        #84 for today's, before #249 for the stable ones)."""
        ranked = {
            key: [RankedWall.from_dict(wall) for wall in raw.get(key) or []] for key in RANKED_KEYS
        }
        return cls(**{**raw, **ranked})


RANKED_WALL_TYPE = pa.list_(
    pa.struct(
        [
            ("rank", pa.int64()),
            ("strike", pa.float64()),
            ("low", pa.float64()),
            ("high", pa.float64()),
            ("gex", pa.float64()),
            ("oi", pa.float64()),
        ]
    )
)


WALL_SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("asset", pa.string()),
        ("spot", pa.float64()),
        ("expiry", pa.timestamp("ms", tz="UTC")),
        ("call_wall", pa.float64()),
        ("put_wall", pa.float64()),
        ("call_low", pa.float64()),
        ("call_high", pa.float64()),
        ("put_low", pa.float64()),
        ("put_high", pa.float64()),
        ("flip", pa.float64()),
        ("regime", pa.string()),
        ("score", pa.float64()),
        ("reason", pa.string()),
        ("call_walls", RANKED_WALL_TYPE),
        ("put_walls", RANKED_WALL_TYPE),
        ("day_type", pa.string()),
        ("half_width_pct", pa.float64()),
        ("call_half_width_pct", pa.float64()),
        ("put_half_width_pct", pa.float64()),
        ("stable_strong_call_walls", RANKED_WALL_TYPE),
        ("stable_strong_put_walls", RANKED_WALL_TYPE),
        ("stable_safe_call_walls", RANKED_WALL_TYPE),
        ("stable_safe_put_walls", RANKED_WALL_TYPE),
    ]
)


def to_option_rows(chain: list[ChainRow]) -> list[OptionRow]:
    """`ChainRow` (the fetcher's, with the instrument name) -> `OptionRow` (the GEX maths')."""
    return [
        OptionRow(
            strike=row.strike,
            expiry=row.expiry,
            is_call=row.is_call,
            open_interest=row.open_interest,
            mark_iv=row.mark_iv,
            spot=row.spot,
        )
        for row in chain
    ]


def to_strike_rows(strikes: list[StrikeGEX]) -> list[StrikeRow]:
    """`StrikeGEX` (the GEX maths' output) -> `StrikeRow` (the levels' input)."""
    return [
        StrikeRow(s.strike, s.call_oi, s.put_oi, s.gex_signed, s.gex_call, s.gex_put)
        for s in strikes
    ]


def with_ranges(ranked: list[Wall], width_pct: float) -> list[RankedWall]:
    """Each ranked wall with its range, the same half-width as its side's main wall."""
    return [
        RankedWall(w.rank, w.strike, *wall_range(w.strike, width_pct), gex=w.gex, oi=w.oi)
        for w in ranked
    ]


def snapshot(
    asset: str,
    now: datetime,
    get: Get,
    rule: RangeSettings | PerSide = DEFAULT_RANGE_RULE,
    stable: "StableShadow | None" = None,
    dte: int = 0,
) -> WallRow:
    """The asset's walls at `now` (`dte=1`: the 1DTE walls, PRD v3.50). Pure apart from `get`,
    which fetches the chain.

    The ranges' half-width comes from the type of `now`'s UTC day (`rule`: the settings, the
    defaults, or the runtime file's widths per side, #166), and the row records the day type and
    each side's width, so a backtest knows which width was used.

    A chain that cannot be built (nothing expires after `now`) is not an error: the row says so in
    `reason`, so the history shows the gap. A failed fetch (network, API error) is raised for the
    caller to retry, because that is a missing minute, not a market state.

    With `stable` (the recorder's, #249), its rankers see every strike of the chain and the row
    carries their walls in shadow; a minute with no chain does not move them. Without it the
    stable columns are empty. Today's walls are the same either way.
    """
    day = now.astimezone(UTC).date()
    call_rule, put_rule = side_rule(rule, "call"), side_rule(rule, "put")
    kind = day_type(day, call_rule.holidays)
    call_width, put_width = half_width_pct(day, call_rule), half_width_pct(day, put_rule)
    shared = call_width if call_width == put_width else None
    try:
        expiry, spot, chain = zero_dte_chain(asset, now, get, dte)
    except ValueError:
        return WallRow(
            time=now,
            asset=asset,
            spot=None,
            expiry=None,
            call_wall=None,
            put_wall=None,
            call_low=None,
            call_high=None,
            put_low=None,
            put_high=None,
            flip=None,
            regime=None,
            score=None,
            reason=NO_CHAIN if dte == 0 else NO_CHAIN_1DTE,
            day_type=kind,
            half_width_pct=shared,
            call_half_width_pct=call_width,
            put_half_width_pct=put_width,
        )
    strikes = to_strike_rows(strike_gex(to_option_rows(chain), now))
    found = levels(strikes, spot)
    ranked = walls(strikes, spot)
    call_low, call_high = _range(found.call_wall, call_width)
    put_low, put_high = _range(found.put_wall, put_width)
    call_walls, put_walls = with_ranges(ranked.call, call_width), with_ranges(ranked.put, put_width)
    sets: dict[str, StableWalls] = {}
    if stable is not None:
        try:
            sets = stable.update(
                now, expiry, spot, strikes, (call_walls, put_walls), (call_width, put_width)
            )
        except Exception:  # shadow only: today's walls are written whatever happens here
            log.exception("stable walls (shadow): not computed this minute")
            stable.reset()
            sets = {}
    none = StableWalls(call=[], put=[])
    strong, safe = sets.get("strong", none), sets.get("safe", none)
    return WallRow(
        time=now,
        asset=asset,
        spot=spot,
        expiry=expiry,
        call_wall=found.call_wall,
        put_wall=found.put_wall,
        call_low=call_low,
        call_high=call_high,
        put_low=put_low,
        put_high=put_high,
        flip=found.flip,
        regime=found.regime,
        score=found.score,
        call_walls=call_walls,
        put_walls=put_walls,
        day_type=kind,
        half_width_pct=shared,
        call_half_width_pct=call_width,
        put_half_width_pct=put_width,
        stable_strong_call_walls=strong.call,
        stable_strong_put_walls=strong.put,
        stable_safe_call_walls=safe.call,
        stable_safe_put_walls=safe.put,
    )


def _range(wall: float | None, width_pct: float) -> tuple[float | None, float | None]:
    """The wall's range, or (None, None) when its side has no wall."""
    return (None, None) if wall is None else wall_range(wall, width_pct)
