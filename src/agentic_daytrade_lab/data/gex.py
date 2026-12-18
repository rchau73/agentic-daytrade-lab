"""Per-strike gamma exposure (GEX), ported from optionsBot's `internal/gex/gex.go`.

The walls job must see the same numbers as the bot that already trades on them, so the maths here
copies `BSGamma` and `ComputeExpiryGEXAt` exactly. Everything is pure: no clock, no I/O.
"""

import math
from dataclasses import dataclass
from datetime import datetime

MIN_T_YEARS = 1e-9
"""Floor for time to expiry, so a row at or past expiry still gets a (huge) gamma, not an error."""


@dataclass(frozen=True)
class OptionRow:
    """One option of one expiry, as the exchange reports it."""

    strike: float
    expiry: datetime  # UTC
    is_call: bool
    open_interest: float
    mark_iv: float  # fractional: 0.48 means 48 %
    spot: float


@dataclass(frozen=True)
class StrikeGEX:
    """The open interest and gamma exposure of one strike."""

    strike: float
    call_oi: float
    put_oi: float
    gex_call: float
    gex_put: float
    gex_signed: float  # gex_call - gex_put


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def bs_gamma(spot: float, strike: float, t_years: float, vol: float) -> float:
    """Black-Scholes gamma of a European option; 0 for degenerate inputs (no vol, expired...)."""
    if spot <= 0 or strike <= 0 or t_years <= 0 or vol <= 0:
        return 0.0
    sigma_sqrt_t = vol * math.sqrt(t_years)
    d1 = (math.log(spot / strike) + 0.5 * vol * vol * t_years) / sigma_sqrt_t
    return _norm_pdf(d1) / (spot * sigma_sqrt_t)


def strike_gex(rows: list[OptionRow], now: datetime) -> list[StrikeGEX]:
    """Sum calls and puts per strike: OI and gamma x OI x spot^2, sorted by strike.

    Time to expiry is the real time left (hours / 24 / 365), never a fixed day: gamma near expiry
    is what makes a 0DTE wall.
    """
    # strike -> [call_oi, put_oi, gex_call, gex_put]
    totals: dict[float, list[float]] = {}
    for row in rows:
        hours_left = (row.expiry - now).total_seconds() / 3600
        t_years = max(hours_left / 24 / 365, MIN_T_YEARS)
        gamma = bs_gamma(row.spot, row.strike, t_years, row.mark_iv)
        gex = gamma * row.open_interest * row.spot * row.spot
        acc = totals.setdefault(row.strike, [0.0, 0.0, 0.0, 0.0])
        if row.is_call:
            acc[0] += row.open_interest
            acc[2] += gex
        else:
            acc[1] += row.open_interest
            acc[3] += gex
    return [
        StrikeGEX(
            strike=strike,
            call_oi=acc[0],
            put_oi=acc[1],
            gex_call=acc[2],
            gex_put=acc[3],
            gex_signed=acc[2] - acc[3],
        )
        for strike, acc in sorted(totals.items())
    ]
