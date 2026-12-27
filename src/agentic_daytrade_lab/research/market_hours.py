"""The NYSE cash open in UTC (#313), from the exchange's own clock.

09:30 New York is 14:30 UTC (11:30 BRT) in the US winter and 13:30 UTC (10:30 BRT) in US daylight
time; Brazil has no daylight time. So the open comes from `zoneinfo`, never a fixed UTC hour.
A US trading day is a weekday that is not an NYSE holiday (`config.NYSE_HOLIDAYS`).
"""

from collections.abc import Collection
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from agentic_daytrade_lab.config import NYSE_HOLIDAYS

NEW_YORK = ZoneInfo("America/New_York")
BRT = ZoneInfo("America/Sao_Paulo")
NYSE_OPEN = time(9, 30)


def is_us_trading_day(day: date, holidays: Collection[date] = NYSE_HOLIDAYS) -> bool:
    """A weekday that is not an NYSE holiday (`day` is the New York date)."""
    return day.weekday() < 5 and day not in holidays


def nyse_open(day: date, holidays: Collection[date] = NYSE_HOLIDAYS) -> datetime | None:
    """The cash open of the New York date `day` as an aware UTC datetime; None when the NYSE
    does not trade that day."""
    if not is_us_trading_day(day, holidays):
        return None
    return datetime.combine(day, NYSE_OPEN, tzinfo=NEW_YORK).astimezone(UTC)


def minutes_after_open(t: datetime, holidays: Collection[date] = NYSE_HOLIDAYS) -> float | None:
    """Minutes from that New York day's cash open to `t` (negative before it); None on a day
    the NYSE does not trade."""
    opened = nyse_open(t.astimezone(NEW_YORK).date(), holidays)
    if opened is None:
        return None
    return (t - opened) / timedelta(minutes=1)


def in_open_window(t: datetime, minutes: float, holidays: Collection[date] = NYSE_HOLIDAYS) -> bool:
    """`t` is within [open, open + `minutes`) of a US trading day."""
    m = minutes_after_open(t, holidays)
    return m is not None and 0 <= m < minutes


def brt(t: datetime) -> str:
    """`t` as the owner reads it: HH:MM BRT."""
    return f"{t.astimezone(BRT):%H:%M} BRT"
