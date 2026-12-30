"""The day's implied range (#85): one sigma from the 0DTE at-the-money IV, fixed at 00:00 UTC.

sigma = open * IV / sqrt(365): the annual IV scaled to one day. The levels are the open and ±1 sigma
(about 68 % of days end inside) and ±2 sigma (about 95 %). A day whose chain has no IV at the
at-the-money strike has no sigma: nothing here ever makes one up.

A recorder that missed 00:00 (a restart during the day) records a *late* sigma instead (#119):
the open stays exact (the day's first 30 s candle, or Deribit's 1-minute candle at 00:00), the IV
is the one at the moment of recording, and the row says so (`late`, `iv_at`).

`day_sigma`, `atm_iv` and `candle_open` are pure; `sigma_at`, `late_sigma_at` and
`exchange_open` fetch, through the same `get` as the walls recorder, so tests pass a fake.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pyarrow as pa

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.deribit import MAINNET, to_ms
from agentic_daytrade_lab.data.zero_dte import ChainRow, Get, zero_dte_chain

DAYS_PER_YEAR = 365  # crypto trades every day, so the IV is annualised over 365 days
LEVELS = (-2, -1, 0, 1, 2)
SIGMA_GRACE = timedelta(minutes=5)
"""How long after 00:00 UTC a day's sigma may still be taken on time (a failed fetch at 00:00 is
retried). Later than that the price is no longer the open, so the sigma is recorded late (#119)."""
OPEN_WINDOW = timedelta(minutes=1)
"""The open is the first trade in [00:00, 00:01): the first 30 s candle there, or the 1-minute
candle at 00:00. A candle that starts later is not the open."""

OPEN_PCT = (2.0, 1.5, 1.0, 0.5, -0.5, -1.0, -1.5, -2.0)
"""The open-anchored % levels (#157), top to bottom: the day's open ±0.5, 1, 1.5 and 2 %."""
PRICE_STEP = Decimal("0.1")
"""What the chart's price scale shows (one decimal): the % levels are rounded to it, half up."""

NO_CHAIN = "no 0DTE chain"
NO_ATM_IV = "no mark IV at the ATM strike"
NO_OPEN = "no candle at 00:00 UTC, neither in the candle store nor on Deribit"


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


def open_pct_levels(open_price: float) -> dict[float, float]:
    """The open's ±0.5…2 % levels (#157), percent → price rounded to 0.1 USD, half up.

    Computed in decimals, so a half (45,709.5 x 1.01 = 46,166.595) always rounds up, never by a
    float's binary error. These are reference lines to study (E5), not a trading rule.
    """
    base = Decimal(str(open_price))
    return {
        pct: float((base * (1 + Decimal(str(pct)) / 100)).quantize(PRICE_STEP, ROUND_HALF_UP))
        for pct in OPEN_PCT
    }


def pct_key(pct: float) -> str:
    """The message's key of a % level: 1.0 → "+1.0", -0.5 → "-0.5"."""
    return f"{pct:+.1f}"


@dataclass(frozen=True)
class SigmaRow:
    """One day's sigma as recorded: what `GET /api/sigma?day=` will serve (#27)."""

    day: date
    time: datetime  # UTC: the open's minute (00:00, or a retry within SIGMA_GRACE)
    asset: str
    open: float  # the perpetual's price at `time`
    strike: float  # the ATM strike
    iv: float
    sd: float
    late: bool = False  # the recorder missed 00:00: the IV is from `iv_at`, not from the open
    iv_at: datetime | None = None  # UTC, when the IV was taken; None in rows before #119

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
        ("late", pa.bool_()),
        ("iv_at", pa.timestamp("ms", tz="UTC")),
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
    return SigmaRow(now.date(), now, asset, found.open, strike, found.iv, found.sd, iv_at=now), None


def midnight_of(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def candle_open(candles: Sequence[Candle], day: date) -> float | None:
    """The day's open from its 30 s candles: the first one starting in [00:00, 00:01). Pure."""
    start = midnight_of(day)
    found = [c for c in candles if start <= c.start < start + OPEN_WINDOW]
    return min(found, key=lambda c: c.start).open if found else None


def exchange_open(asset: str, day: date, get: Get) -> float | None:
    """The open of Deribit's 1-minute perpetual candle at 00:00 UTC (public, mainnet), or None."""
    start = to_ms(midnight_of(day))
    payload = get(
        f"{MAINNET}/public/get_tradingview_chart_data?instrument_name={asset}-PERPETUAL"
        f"&start_timestamp={start}&end_timestamp={start + 60_000}&resolution=1"
    )
    if "error" in payload:
        raise RuntimeError(f"get_tradingview_chart_data: {payload['error']}")
    result = payload["result"]
    for tick, price in zip(result.get("ticks", []), result.get("open", []), strict=False):
        if tick == start:
            return float(price)
    return None


def late_sigma_at(
    asset: str, day: date, open_price: float, now: datetime, get: Get
) -> tuple[SigmaRow | None, str | None]:
    """The day's late sigma (#119): the exact open, the ATM IV now. (row, None) or (None, why)."""
    try:
        _, spot, chain = zero_dte_chain(asset, now, get)
    except ValueError:
        return None, NO_CHAIN
    strike, iv = atm_iv(chain, spot)
    found = day_sigma(open_price, iv) if iv is not None else None
    if found is None or strike is None:
        return None, f"{NO_ATM_IV} ({strike})"
    row = SigmaRow(day, midnight_of(day), asset, found.open, strike, found.iv, found.sd, True, now)
    return row, None


# --- the distance from a wall range to the nearest level (PRD v3.48) ----------------------------

SIGMA_KS = (-2, -1, 1, 2)
"""The levels a wall range is measured to: ±1 and ±2 sigma (not the open)."""
NEAR_WIDTHS = 1.0
"""A wall range is near a level within one range width (decision 2026-12-30, shadow "sigma
defence")."""
HALF_WIDTH = 0.5


def sigma_name(k: int) -> str:
    """A level's name in the journal and on the page: 1 -> "+1\u03c3" (+1 sigma), -2 ->
    "-2\u03c3"."""
    return f"{k:+d}\u03c3"


@dataclass(frozen=True)
class SigmaDistance:
    """A wall range against the day's nearest sigma level (study 3, B3; PRD v3.48).

    `k` the level (-2, -1, 1, 2) and `level` its price; `widths` the range's distance to it in
    range widths (0 when the level lies inside the range); `bp` the range's middle's distance to
    it, in bp of the close."""

    k: int
    level: float
    widths: float
    bp: float

    @property
    def name(self) -> str:
        return sigma_name(self.k)

    @property
    def near(self) -> bool:
        """Within one range width of the level (the shadow "sigma defence")."""
        return self.widths < NEAR_WIDTHS

    @property
    def band(self) -> str | None:
        """The decision's split: "under 0.5 width", "0.5-1 width", or None beyond one width."""
        if self.widths < HALF_WIDTH:
            return "under 0.5 width"
        return "0.5-1 width" if self.widths < NEAR_WIDTHS else None


def sigma_distance(
    levels: Mapping[int, float] | None, low: float | None, high: float | None, close: float
) -> SigmaDistance | None:
    """The nearest of the ±1 and ±2 sigma levels to the range [low, high], by its middle (the
    first of -2, -1, 1, 2 on a tie). None without a sigma (`levels` None: no sigma for the day,
    never a zero) or without a range. Pure."""
    if levels is None or low is None or high is None or high <= low or close <= 0:
        return None
    found = [(k, levels[k]) for k in SIGMA_KS if k in levels]
    if not found:
        return None
    mid, width = (low + high) / 2, high - low
    k, level = min(found, key=lambda kv: abs(kv[1] - mid))
    distance = 0.0 if low <= level <= high else min(abs(level - low), abs(level - high))
    return SigmaDistance(k, level, distance / width, abs(mid - level) / close * 1e4)
