"""The 0DTE option chain from Deribit mainnet (public, no API key).

"0DTE" here means the nearest expiry strictly after `now`. Deribit options expire at 08:00 UTC,
so in the evening the chain that matters is the one expiring the next morning. The parser is
pure (it takes `now`); only `zero_dte_chain` touches the network, and tests pass a fake `get`.

"1DTE" (`dte=1`, PRD v3.50, the 1DTE walls in shadow) is the expiry exactly one day after the
0DTE one, as the study `research/dte1_walls.py` defined it. It comes from the same response: the
request is for every option of the currency.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from agentic_daytrade_lab.data.deribit import MAINNET

EXPIRY_HOUR_UTC = 8
_NAME = re.compile(r"^[A-Z]+-(\d{1,2}[A-Z]{3}\d{2})-(\d+(?:\.\d+)?)-([CP])$")

# Fetches a URL and returns the decoded JSON body. Replaced by a fake in tests.
Get = Callable[[str], Mapping[str, Any]]


@dataclass(frozen=True)
class ChainRow:
    """One option of the chain. Same fields as the `OptionRow` of the GEX story (#50)."""

    instrument: str
    expiry: datetime
    strike: float
    is_call: bool
    open_interest: float
    mark_iv: float  # fractional: 1.5049 means 150.49 %
    spot: float


def _parse_name(name: str) -> tuple[datetime, float, bool]:
    """`BTC-18DEC26-60000-C` -> (expiry 2026-12-18 08:00 UTC, 60000.0, True)."""
    match = _NAME.match(name)
    if match is None:
        raise ValueError(f"unexpected instrument name: {name!r}")
    day, strike, kind = match.groups()
    expiry = datetime.strptime(day, "%d%b%y").replace(hour=EXPIRY_HOUR_UTC, tzinfo=UTC)
    return expiry, float(strike), kind == "C"


def parse_book_summary(
    payload: Mapping[str, Any], now: datetime, dte: int = 0
) -> tuple[datetime, float, list[ChainRow]]:
    """(expiry, spot, rows) of the nearest expiry after `now` (`dte=1`: the one a day after it).

    A missing 1DTE expiry is a ValueError, as a missing 0DTE one is: no chain, never another one.

    Deribit gives `mark_iv` in percent; it is divided by 100 here so every IV in the lab is a
    fraction. The spot is the `underlying_price` of the kept rows (the last one wins).
    """
    parsed = []
    for raw in payload["result"]:
        expiry, strike, is_call = _parse_name(raw["instrument_name"])
        if expiry > now:
            parsed.append((expiry, strike, is_call, raw))
    if dte not in (0, 1):
        raise ValueError(f"dte must be 0 or 1, not {dte}")
    if not parsed:
        raise ValueError("no option expires after now")
    nearest = min(item[0] for item in parsed) + timedelta(days=dte)
    kept = [item for item in parsed if item[0] == nearest]
    if not kept:
        raise ValueError(f"no option expires at {nearest.isoformat()} (the {dte}DTE)")
    spot = float(kept[-1][3]["underlying_price"])
    rows = [
        ChainRow(
            instrument=raw["instrument_name"],
            expiry=expiry,
            strike=strike,
            is_call=is_call,
            open_interest=float(raw["open_interest"]),
            mark_iv=float(raw["mark_iv"]) / 100,
            spot=float(raw["underlying_price"]),
        )
        for expiry, strike, is_call, raw in kept
    ]
    return nearest, spot, rows


def http_get(url: str) -> Mapping[str, Any]:
    response = httpx.get(url, timeout=15)
    response.raise_for_status()
    body: Mapping[str, Any] = response.json()
    return body


def zero_dte_chain(
    asset: str, now: datetime, get: Get = http_get, dte: int = 0
) -> tuple[datetime, float, list[ChainRow]]:
    """The asset's 0DTE chain (`dte=1`: the 1DTE) from mainnet. Only that currency is requested."""
    url = f"{MAINNET}/public/get_book_summary_by_currency?currency={asset}&kind=option"
    payload = get(url)
    if "error" in payload:
        raise RuntimeError(f"get_book_summary_by_currency: {payload['error']}")
    return parse_book_summary(payload, now, dte)
