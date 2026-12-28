"""The NYSE cash open in UTC (#313), from the exchange's own clock.

09:30 New York is 14:30 UTC (11:30 BRT) in the US winter and 13:30 UTC (10:30 BRT) in US daylight
time; Brazil has no daylight time. So the open comes from `zoneinfo`, never a fixed UTC hour.
A US trading day is a weekday that is not an NYSE holiday (`config.NYSE_HOLIDAYS`).

#374 adds the Tokyo and Europe opens (`EXCHANGES`), each with its own small holiday table.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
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


# --------------------------------------------------------------------------- the three opens (#374)

TOKYO = ZoneInfo("Asia/Tokyo")
LONDON = ZoneInfo("Europe/London")

JPX_HOLIDAYS: tuple[date, ...] = (
    date(2026, 1, 1),  # New Year (the JPX is closed 31 Dec - 3 Jan)
    date(2026, 1, 2),
    date(2026, 1, 12),  # Coming of Age Day
    date(2026, 2, 11),  # National Foundation Day
    date(2026, 2, 23),  # The Emperor's Birthday
    date(2026, 3, 20),  # Vernal Equinox Day
    date(2026, 4, 29),  # Showa Day
    date(2026, 5, 4),  # Greenery Day
    date(2026, 5, 5),  # Children's Day
    date(2026, 5, 6),  # Constitution Day (3 May, a Sunday), observed
    date(2026, 7, 20),  # Marine Day
    date(2026, 8, 11),  # Mountain Day
    date(2026, 9, 21),  # Respect for the Aged Day
    date(2026, 9, 22),  # the national holiday between two holidays
    date(2026, 9, 23),  # Autumnal Equinox Day
    date(2026, 10, 12),  # Sports Day
    date(2026, 11, 3),  # Culture Day
    date(2026, 11, 23),  # Labour Thanksgiving Day
    date(2026, 12, 31),  # the year-end close
    date(2027, 1, 1),  # New Year (2 and 3 January 2027 are a weekend)
    date(2027, 1, 11),  # Coming of Age Day
)
"""The Tokyo Stock Exchange's weekday closes, 2026 to January 2027 (the JPX calendar: Japan's
national holidays and 31 Dec - 3 Jan). Extend it before a study reads later days."""

LSE_HOLIDAYS: tuple[date, ...] = (
    date(2026, 1, 1),  # New Year's Day
    date(2026, 4, 3),  # Good Friday
    date(2026, 4, 6),  # Easter Monday
    date(2026, 5, 4),  # Early May bank holiday
    date(2026, 5, 25),  # Spring bank holiday
    date(2026, 8, 31),  # Summer bank holiday
    date(2026, 12, 25),  # Christmas Day
    date(2026, 12, 28),  # Boxing Day (26 Dec, a Saturday), observed
    date(2027, 1, 1),  # New Year's Day
)
"""The London Stock Exchange's weekday closes, 2026 to January 2027 (England's bank holidays).
24 and 31 December are half days: the market opens at 08:00, so they count as open days.
Extend it before a study reads later days."""


@dataclass(frozen=True)
class Exchange:
    """A cash market's open on its own clock, and the local dates it does not trade."""

    key: str
    name: str
    zone: ZoneInfo
    opens: time
    holidays: frozenset[date]

    def trades(self, day: date) -> bool:
        """`day` (the exchange's local date) is a weekday and not one of its holidays."""
        return day.weekday() < 5 and day not in self.holidays

    def clock(self, day: date) -> datetime:
        """The open's local clock time on the local date `day`, as an aware UTC datetime, whether
        the exchange trades that day or not (a closed day's is the control's minute)."""
        return datetime.combine(day, self.opens, tzinfo=self.zone).astimezone(UTC)

    def open_at(self, day: date) -> datetime | None:
        """The open of the local date `day` in UTC; None when the exchange is closed."""
        return self.clock(day) if self.trades(day) else None

    def summer(self, day: date) -> bool:
        """The exchange's daylight-saving time is on that local date (never in Tokyo)."""
        dst = self.clock(day).astimezone(self.zone).dst()
        return dst is not None and dst > timedelta(0)


TSE = Exchange("tokyo", "Tokyo (09:00 Asia/Tokyo)", TOKYO, time(9, 0), frozenset(JPX_HOLIDAYS))
LSE = Exchange("europe", "Europe (08:00 Europe/London)", LONDON, time(8, 0),
               frozenset(LSE_HOLIDAYS))  # fmt: skip
NYSE = Exchange("us", "US (09:30 America/New_York)", NEW_YORK, NYSE_OPEN, frozenset(NYSE_HOLIDAYS))
EXCHANGES: tuple[Exchange, ...] = (TSE, LSE, NYSE)
"""The three opens of #374. Frankfurt's 09:00 Europe/Berlin is London's 08:00, the same instant."""


def near_an_open(
    t: datetime,
    before_minutes: float,
    after_minutes: float,
    exchanges: Sequence[Exchange] = EXCHANGES,
) -> bool:
    """`t` is in [open - `before_minutes`, open + `after_minutes`) of an exchange's open on one of
    its trading days."""
    for ex in exchanges:
        local = t.astimezone(ex.zone).date()
        for day in (local - timedelta(days=1), local, local + timedelta(days=1)):
            opened = ex.open_at(day)
            if opened is None:
                continue
            m = (t - opened) / timedelta(minutes=1)
            if -before_minutes <= m < after_minutes:
                return True
    return False
