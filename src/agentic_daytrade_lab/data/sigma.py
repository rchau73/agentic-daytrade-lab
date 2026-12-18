"""The day's implied range (#85): one sigma from the 0DTE at-the-money IV, fixed at 00:00 UTC.

sigma = open * IV / sqrt(365): the annual IV scaled to one day. The levels are the open and ±1 sigma
(about 68 % of days end inside) and ±2 sigma (about 95 %). A day whose chain has no IV at the
at-the-money strike has no sigma: nothing here ever makes one up.

`day_sigma` and `atm_iv` are pure; only `sigma_at` fetches (the chain and the perpetual's price),
through the same `get` as the walls recorder, so tests pass a fake.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pyarrow as pa

from agentic_daytrade_lab.data.deribit import MAINNET
from agentic_daytrade_lab.data.zero_dte import ChainRow, Get, zero_dte_chain

DAYS_PER_YEAR = 365  # crypto trades every day, so the IV is annualised over 365 days
LEVELS = (-2, -1, 0, 1, 2)
SIGMA_GRACE = timedelta(minutes=5)
"""How long after 00:00 UTC a day's sigma may still be taken (a failed fetch at 00:00 is retried).
Later than that the price is no longer the open, so the day has no sigma."""

NO_CHAIN = "no 0DTE chain"
NO_ATM_IV = "no mark IV at the ATM strike"
MISSED_OPEN = "the recorder was not running at 00:00 UTC"


@dataclass(frozen=True)
class DaySigma:
    open: float
    iv: float  # fractional: 0.42 means 42 %
    sd: float

    @property
    def levels(self) -> dict[int, float]:
        """-2…2 → price; 0 is the open (the `sigma` message's `levels`, ADR 0008)."""
        return {k: self.open + k * self.sd for k in LEVELS}


def day_sigma(open_price: float, atm_iv: float | None) -> DaySigma | None:
    """The day's sigma, or None when there is no usable IV (missing, zero, negative or NaN)."""
    if atm_iv is None or not math.isfinite(atm_iv) or atm_iv <= 0:
        return None
    return DaySigma(open_price, atm_iv, open_price * atm_iv / math.sqrt(DAYS_PER_YEAR))


def atm_iv(chain: Sequence[ChainRow], spot: float) -> tuple[float | None, float | None]:
    """(the strike nearest spot, its mark IV); the IV is None when the strike has none.

    The IV is the mean of the call's and the put's mark IV at that strike, counting only those
    that are positive (Deribit sends 0 for an option it has no mark for). A tie between two
    strikes goes to the lower one, so the answer never depends on the chain's order.
    """
    if not chain:
        return None, None
    strike = min({row.strike for row in chain}, key=lambda s: (abs(s - spot), s))
    ivs = [
        row.mark_iv
        for row in chain
        if row.strike == strike and math.isfinite(row.mark_iv) and row.mark_iv > 0
    ]
    return strike, (sum(ivs) / len(ivs) if ivs else None)


@dataclass(frozen=True)
class SigmaRow:
    """One day's sigma as recorded: what `GET /api/sigma?day=` will serve (#27)."""

    day: date
    time: datetime  # UTC, the minute it was taken (00:00, or a retry within SIGMA_GRACE)
    asset: str
    open: float  # the perpetual's last price at `time`
    strike: float  # the ATM strike
    iv: float
    sd: float

    @property
    def levels(self) -> dict[int, float]:
        return DaySigma(self.open, self.iv, self.sd).levels


SIGMA_SCHEMA = pa.schema(
    [
        ("day", pa.date32()),
        ("time", pa.timestamp("ms", tz="UTC")),
        ("asset", pa.string()),
        ("open", pa.float64()),
        ("strike", pa.float64()),
        ("iv", pa.float64()),
        ("sd", pa.float64()),
    ]
)


def perpetual_price(asset: str, get: Get) -> float:
    """The asset's perpetual last traded price now (Deribit `public/ticker`)."""
    payload = get(f"{MAINNET}/public/ticker?instrument_name={asset}-PERPETUAL")
    if "error" in payload:
        raise RuntimeError(f"ticker: {payload['error']}")
    return float(payload["result"]["last_price"])


def sigma_at(asset: str, now: datetime, get: Get) -> tuple[SigmaRow | None, str | None]:
    """(the day's sigma row, None), or (None, why there is none). A failed fetch is raised."""
    try:
        _, spot, chain = zero_dte_chain(asset, now, get)
    except ValueError:
        return None, NO_CHAIN
    strike, iv = atm_iv(chain, spot)
    found = day_sigma(perpetual_price(asset, get), iv) if iv is not None else None
    if found is None or strike is None:
        return None, f"{NO_ATM_IV} ({strike})"
    return SigmaRow(now.date(), now, asset, found.open, strike, found.iv, found.sd), None
