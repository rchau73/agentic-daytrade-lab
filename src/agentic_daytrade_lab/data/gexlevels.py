"""Gamma flip, walls and regime from per-strike GEX: the Day Trade system's "nearest flip" method.

The golden fixture pins the flip, regime and score; their quirks are kept on purpose (listed on
`levels`). The walls are ranked by gamma exposure on each side of the price (#104), no longer by
open interest: the golden fixture's walls are the old rule's and are not checked any more.
Pure: no clock, no I/O.
"""

import itertools
from dataclasses import dataclass

POSITIVE = "POSITIVE/PINNING"
NEGATIVE = "NEGATIVE/ACCELERATION"
NEUTRAL = "NEUTRAL"

# Ranks 2 and 3 must have at least this share of the rank-1 gamma exposure on their side, so a
# strike with little gamma is not called a wall. A default for #84: the owner may change it.
MIN_NEXT_WALL_SHARE = 0.25


@dataclass(frozen=True)
class StrikeRow:
    """One strike's open interest (BTC) and gamma exposure (USD).

    `gex_call` and `gex_put` rank the walls; `gex_signed` (call - put) finds the flip. They
    default to 0 so a test of the flip alone can give only the signed exposure.
    """

    strike: float
    call_oi: float
    put_oi: float
    gex_signed: float
    gex_call: float = 0.0
    gex_put: float = 0.0


@dataclass(frozen=True)
class Levels:
    """The key levels of one expiry's gamma profile."""

    call_wall: float | None  # rank 1 of `walls`; None when that side has no wall
    put_wall: float | None
    flip: float | None  # None when there is no crossing; never invented
    regime: str  # POSITIVE | NEGATIVE | NEUTRAL
    score: float  # sum of gex_signed


@dataclass(frozen=True)
class Wall:
    """One ranked wall: rank 1 is the strike of its side with the most gamma exposure."""

    rank: int
    strike: float
    gex: float  # USD gamma exposure of the side: gex_call for a call wall, gex_put for a put wall
    oi: float  # open interest of the side, in BTC: call_oi for a call wall, put_oi for a put wall


@dataclass(frozen=True)
class Walls:
    """The ranked call and put walls of one expiry, strongest first."""

    call: list[Wall]
    put: list[Wall]


def regime_label(score: float) -> str:
    """The regime from the sign of the total signed GEX."""
    if score > 0:
        return POSITIVE
    if score < 0:
        return NEGATIVE
    return NEUTRAL


def _is_empty(row: StrikeRow) -> bool:
    return row.gex_signed == 0 and row.call_oi == 0 and row.put_oi == 0


def _crossings(rows: list[StrikeRow]) -> list[float]:
    """Strikes where the signed GEX crosses zero, interpolated between neighbours.

    An empty strike (no OI, no GEX) has GEX 0 because it is empty, not because the exposure
    changes sign there, so it is skipped.
    """
    live = [row for row in rows if not _is_empty(row)]
    out: list[float] = []
    for prev, curr in itertools.pairwise(live):
        if prev.gex_signed == 0:
            out.append(prev.strike)
        elif curr.gex_signed == 0:
            out.append(curr.strike)
        elif (prev.gex_signed < 0 < curr.gex_signed) or (prev.gex_signed > 0 > curr.gex_signed):
            ratio = abs(prev.gex_signed) / (abs(prev.gex_signed) + abs(curr.gex_signed))
            out.append(prev.strike + (curr.strike - prev.strike) * ratio)
    return out


def _nearest_flip(rows: list[StrikeRow], spot: float) -> float | None:
    """The crossing nearest spot; on a tie the first (lowest) one."""
    best: float | None = None
    for flip in _crossings(rows):
        if best is None or abs(flip - spot) < abs(best - spot):
            best = flip
    return best


def levels(strikes: list[StrikeRow], spot: float) -> Levels:
    """Call wall, put wall, gamma flip and regime of a per-strike profile.

    - The walls are rank 1 of `walls`: the call wall is the strike above spot with the most call
      gamma exposure, the put wall the strike below spot with the most put gamma exposure (#104).
      None when a side has none.
    - Ported as-is from the Go code: with a flip, the regime is spot vs flip (above is POSITIVE);
      without one, the sign of the sum.
    """
    rows = sorted(strikes, key=lambda row: row.strike)
    score = sum(row.gex_signed for row in rows)
    regime = regime_label(score)
    flip = _nearest_flip(rows, spot)
    if flip is not None:
        regime = POSITIVE if spot > flip else NEGATIVE
    ranked = walls(rows, spot, n=1)
    call_wall = ranked.call[0].strike if ranked.call else None
    put_wall = ranked.put[0].strike if ranked.put else None
    return Levels(call_wall, put_wall, flip, regime, score)


def _ranked(side: list[tuple[float, float, float]], n: int) -> list[Wall]:
    """The n strongest (strike, gex, oi) with gex > 0, ranked 1..n by gex.

    A tie goes to the lowest strike. Ranks after the first need at least `MIN_NEXT_WALL_SHARE`
    of the rank-1 exposure, so there can be fewer than n.
    """
    strong = sorted((item for item in side if item[1] > 0), key=lambda item: (-item[1], item[0]))
    if not strong:
        return []
    floor = strong[0][1] * MIN_NEXT_WALL_SHARE
    kept = [strong[0]] + [item for item in strong[1:] if item[1] >= floor]
    return [Wall(rank, strike, gex, oi) for rank, (strike, gex, oi) in enumerate(kept[:n], 1)]


def walls(strikes: list[StrikeRow], spot: float, n: int = 3) -> Walls:
    """The top n call walls above spot and put walls below it, by gamma exposure (#104).

    Call walls: the strikes above spot with the largest `gex_call`. Put walls: the strikes below
    spot with the largest `gex_put`. A strike exactly at spot is on neither side, and a strike with
    no exposure on its side is never a wall, so a side can have no walls.

    Open interest alone puts walls on far out-of-the-money 0DTE strikes, whose gamma is almost
    zero: dealers do not hedge there, so the price is not held there.
    """
    return Walls(
        call=_ranked([(r.strike, r.gex_call, r.call_oi) for r in strikes if r.strike > spot], n),
        put=_ranked([(r.strike, r.gex_put, r.put_oi) for r in strikes if r.strike < spot], n),
    )
