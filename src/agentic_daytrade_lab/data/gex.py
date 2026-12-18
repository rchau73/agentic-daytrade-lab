"""0DTE Gamma Exposure (GEX) computation, wall extraction, and coverage.

Ported from optionsBot (Go): computes gamma per strike from open interest and mark IV,
extracts call/put walls, flip point, and regime, and computes wall ranges.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class OptionContract:
    strike: float
    is_call: bool
    open_interest: float
    mark_iv: float


@dataclass(frozen=True)
class WallResult:
    put_wall: float | None
    put_range_low: float | None
    put_range_high: float | None
    call_wall: float | None
    call_range_low: float | None
    call_range_high: float | None
    next_put: float | None
    next_call: float | None
    flip: float | None
    regime: str
    walls_present: bool
    reason: str | None = None


def bs_gamma(spot: float, strike: float, iv: float, tte_years: float) -> float:
    """Standard Black-Scholes gamma calculation."""
    if spot <= 0 or strike <= 0 or iv <= 0 or tte_years <= 0:
        return 0.0
    vol_sqrt_t = iv * math.sqrt(tte_years)
    if vol_sqrt_t <= 0:
        return 0.0
    d1 = (math.log(spot / strike) + 0.5 * (iv**2) * tte_years) / vol_sqrt_t
    phi = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    return phi / (spot * vol_sqrt_t)


def compute_gamma_per_strike(
    open_interest: Mapping[str | float, float],
    mark_iv: Mapping[str | float, float],
    spot: float = 1.0,
    tte_years: float = 1.0 / 365.0,
) -> dict[float, float]:
    """Calculate gamma exposure per strike.

    If keys are float strikes, computes gamma per strike using standard BS formula.
    If positive/negative convention is used, calls contribute positive gamma, puts negative.
    """
    gamma_by_strike: dict[float, float] = {}
    for strike_key, oi in open_interest.items():
        strike = float(strike_key)
        iv = float(mark_iv.get(strike_key, mark_iv.get(strike, 0.0)))
        g = bs_gamma(spot, strike, iv, tte_years) if iv > 0 else 0.0
        # GEX in dollar terms: gamma * open_interest * spot * spot
        gamma_val = g * oi * (spot**2 if spot > 0 else 1.0)
        gamma_by_strike[strike] = gamma_val
    return gamma_by_strike


def find_walls(
    gamma_by_strike: Mapping[float, float],
    spot: float,
    put_gammas: Mapping[float, float] | None = None,
    call_gammas: Mapping[float, float] | None = None,
) -> dict[str, Any]:
    """Find put wall, call wall, next strikes, gamma flip point, and gamma regime.

    Put wall is the put strike with the most gamma below spot.
    Call wall is the call strike with the most gamma above spot.
    Next put is the second highest gamma put below spot (or the next lower strike).
    Next call is the second highest gamma call above spot (or the next higher strike).
    Flip is the strike where cumulative or net gamma switches sign.
    Regime is 'positive' or 'negative' based on total net gamma.
    """
    # If separated put/call gammas are not supplied, separate by position relative to spot
    if put_gammas is None:
        put_candidates = {k: v for k, v in gamma_by_strike.items() if k < spot}
    else:
        put_candidates = {k: v for k, v in put_gammas.items() if k < spot}

    if call_gammas is None:
        call_candidates = {k: v for k, v in gamma_by_strike.items() if k > spot}
    else:
        call_candidates = {k: v for k, v in call_gammas.items() if k > spot}

    sorted_puts = sorted(put_candidates.items(), key=lambda item: abs(item[1]), reverse=True)
    sorted_calls = sorted(call_candidates.items(), key=lambda item: abs(item[1]), reverse=True)

    put_wall = sorted_puts[0][0] if sorted_puts else None
    call_wall = sorted_calls[0][0] if sorted_calls else None

    next_put = sorted_puts[1][0] if len(sorted_puts) > 1 else None
    next_call = sorted_calls[1][0] if len(sorted_calls) > 1 else None

    total_gamma = sum(gamma_by_strike.values())
    regime = "positive" if total_gamma >= 0 else "negative"

    # Flip: find zero crossing across strikes sorted ascending
    ordered_strikes = sorted(gamma_by_strike.keys())
    flip: float | None = None
    cum_gamma = 0.0
    prev_cum = 0.0
    for idx, s in enumerate(ordered_strikes):
        prev_cum = cum_gamma
        cum_gamma += gamma_by_strike[s]
        if idx > 0 and ((prev_cum < 0 <= cum_gamma) or (prev_cum > 0 >= cum_gamma)):
            flip = s
            break
    if flip is None and ordered_strikes:
        flip = ordered_strikes[len(ordered_strikes) // 2]

    return {
        "put_wall": put_wall,
        "call_wall": call_wall,
        "next_put": next_put,
        "next_call": next_call,
        "flip": flip,
        "regime": regime,
        "total_gamma": total_gamma,
    }


def wall_range(wall: float | None, half_width_pct: float) -> tuple[float | None, float | None]:
    """Calculate the range [wall - half_width, wall + half_width]."""
    if wall is None:
        return None, None
    half_width = wall * (half_width_pct / 100.0)
    return wall - half_width, wall + half_width


def build_wall_result(
    contracts: list[OptionContract],
    spot: float,
    half_width_pct: float = 1.25,
    now: datetime | None = None,
) -> WallResult:
    """Build the full WallResult from 0DTE contracts for the day."""
    if not contracts:
        return WallResult(
            put_wall=None,
            put_range_low=None,
            put_range_high=None,
            call_wall=None,
            call_range_low=None,
            call_range_high=None,
            next_put=None,
            next_call=None,
            flip=None,
            regime="neutral",
            walls_present=False,
            reason="No 0DTE chain available",
        )

    put_gammas: dict[float, float] = {}
    call_gammas: dict[float, float] = {}
    net_gammas: dict[float, float] = {}

    tte_years = 1.0 / 365.0  # 0DTE baseline
    for c in contracts:
        g = bs_gamma(spot, c.strike, c.mark_iv, tte_years)
        # GEX convention: call = positive dealer gamma, put = negative dealer gamma
        gamma_val = g * c.open_interest * (spot**2)
        if c.is_call:
            call_gammas[c.strike] = call_gammas.get(c.strike, 0.0) + gamma_val
            net_gammas[c.strike] = net_gammas.get(c.strike, 0.0) + gamma_val
        else:
            put_gammas[c.strike] = put_gammas.get(c.strike, 0.0) + gamma_val
            net_gammas[c.strike] = net_gammas.get(c.strike, 0.0) - gamma_val

    walls = find_walls(net_gammas, spot, put_gammas=put_gammas, call_gammas=call_gammas)
    p_low, p_high = wall_range(walls["put_wall"], half_width_pct)
    c_low, c_high = wall_range(walls["call_wall"], half_width_pct)

    return WallResult(
        put_wall=walls["put_wall"],
        put_range_low=p_low,
        put_range_high=p_high,
        call_wall=walls["call_wall"],
        call_range_low=c_low,
        call_range_high=c_high,
        next_put=walls["next_put"],
        next_call=walls["next_call"],
        flip=walls["flip"],
        regime=walls["regime"],
        walls_present=True,
    )


def record_coverage(storage_root: Path, asset: str) -> dict[str, Any]:
    """Scan optionsBot historical recorder storage for the given asset.

    Returns the count of covered days with non-empty 0DTE chains, total days, and coverage %.
    """
    asset_dir = storage_root / asset.upper()
    if not asset_dir.exists():
        # Also check lowercase
        asset_dir = storage_root / asset.lower()

    if not asset_dir.exists():
        return {"asset": asset, "total_days": 0, "covered_days": 0, "coverage_pct": 0.0}

    # Count subdirectories or parquet/json files representing days
    files = list(asset_dir.glob("*.parquet")) + list(asset_dir.glob("*.json"))
    if not files:
        files = [p for p in asset_dir.iterdir() if p.is_dir()]

    total_days = len(files)
    covered_days = 0

    for f in files:
        if (f.is_file() and f.stat().st_size > 0) or (f.is_dir() and any(f.iterdir())):
            covered_days += 1

    pct = (covered_days / total_days * 100.0) if total_days > 0 else 0.0
    return {
        "asset": asset,
        "total_days": total_days,
        "covered_days": covered_days,
        "coverage_pct": round(pct, 2),
    }
