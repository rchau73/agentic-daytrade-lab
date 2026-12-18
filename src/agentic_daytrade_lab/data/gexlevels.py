"""Gamma flip, walls and regime from per-strike GEX, ported from optionsBot's `BuildSnapshot`.

It uses optionsBot's "nearest flip" method so the lab's walls match the bot that already trades on
them. Quirks are ported as they are (they are listed on `levels`). Pure: no clock, no I/O.
"""

import itertools
from dataclasses import dataclass

POSITIVE = "POSITIVE/PINNING"
NEGATIVE = "NEGATIVE/ACCELERATION"
NEUTRAL = "NEUTRAL"


@dataclass(frozen=True)
class StrikeRow:
    """One strike's open interest and signed gamma exposure."""

    strike: float
    call_oi: float
    put_oi: float
    gex_signed: float


@dataclass(frozen=True)
class Levels:
    """The key levels of one expiry's gamma profile."""

    call_wall: float
    put_wall: float
    flip: float | None  # None when there is no crossing; never invented
    regime: str  # POSITIVE | NEGATIVE | NEUTRAL
    score: float  # sum of gex_signed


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
    changes sign there, so it is skipped (optionsBot #660).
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

    Ported as-is, quirks included:
    - The walls are not filtered by spot: the call wall is the strike with the highest
      call_oi - put_oi, the put wall the one with the highest put_oi - call_oi (so with calls only,
      it is the strike with the least call OI). A tie goes to the lowest strike.
    - With a flip, the regime is spot vs flip (above is POSITIVE); without one, the sign of the sum.
    - With no strikes the walls are 0.0, as in the Go code.
    """
    rows = sorted(strikes, key=lambda row: row.strike)
    score = sum(row.gex_signed for row in rows)
    regime = regime_label(score)
    flip = _nearest_flip(rows, spot)
    if flip is not None:
        regime = POSITIVE if spot > flip else NEGATIVE

    call_wall = put_wall = 0.0
    best_call = best_put = float("-inf")
    for row in rows:
        dominance = row.call_oi - row.put_oi
        if dominance > best_call:
            best_call, call_wall = dominance, row.strike
        put_dominance = row.put_oi - row.call_oi
        if put_dominance > best_put:
            best_put, put_wall = put_dominance, row.strike
    return Levels(call_wall, put_wall, flip, regime, score)
