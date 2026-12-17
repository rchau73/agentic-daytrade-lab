"""The constitution: rules no order may break (PRD §9 E3, C1-C11).

Every order the bot wants to send goes through `check_order` first. The functions are
pure: the caller passes the account state and `now`, so a backtest replays them exactly.

- Entries and re-entries add risk: every rule applies to them.
- Exits reduce risk: they are always allowed (a stop, a target, the end of the day, the kill
  switch all close positions), so a rule can never trap the bot in a trade.

Values come from `ConstitutionConfig`, versioned. Only the owner changes them (PRD §2, tier 1).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Intent(StrEnum):
    ENTRY = "entry"  # a slice of a new trade, or a later slice of the trade being built
    REENTRY = "reentry"  # one slice bought back on a pullback after an intermediate exit
    EXIT = "exit"  # any order that reduces the position


class ConstitutionConfig(BaseModel, frozen=True):
    """Tier 1 values. Changed only by the owner, through a pull request (PRD §2)."""

    version: str = "2026-12-17"
    max_band_pct: float = Field(default=0.50, gt=0, le=1)  # C1: the highest DVOL band
    slices_per_trade: int = Field(default=5, ge=1)  # C2
    daily_loss_b: float = Field(default=1.0, gt=0)  # C3: -1 B
    daily_target_b: float = Field(default=2.0, gt=0)  # C4: +2 B
    weekly_loss_b: float = Field(default=3.0, gt=0)  # C5: -3 B
    last_entry: time = time(23, 30)  # C8: no entries from 23:30 UTC
    flatten_at: time = time(23, 55)  # C8: flat before 00:00 UTC
    blackout_before: timedelta = timedelta(minutes=15)  # C9
    blackout_after: timedelta = timedelta(minutes=5)  # C9
    max_data_age: dict[str, timedelta] = {  # C10
        "candles_30s": timedelta(seconds=45),
        "walls": timedelta(minutes=2),
        "flow": timedelta(seconds=45),
    }
    slice_tolerance: float = Field(default=0.01, ge=0)  # rounding to contract sizes


@dataclass(frozen=True)
class MacroEvent:
    name: str
    at: datetime  # UTC
    high_impact: bool


@dataclass(frozen=True)
class AccountState:
    """What the rules read. Money in USD; P&L net of fees."""

    day_start_balance: float  # margin balance at 00:00 UTC: B is fixed for the day
    band_pct: float  # the confirmed DVOL band's margin limit, e.g. 0.20 or 0.50
    day_pnl: float
    week_pnl: float
    open_slices: int  # slices open in the current trade
    data_age: dict[str, timedelta]  # age of each live feed
    connection_ok: bool = True
    kill_switch: bool = False
    events: tuple[MacroEvent, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Order:
    intent: Intent
    slices: int = 1
    margin: float = 0.0  # USD of initial margin the order uses
    has_stop: bool = True  # a stop is sent to the exchange with it


@dataclass(frozen=True)
class Allowed:
    allowed: Literal[True] = True


@dataclass(frozen=True)
class Refused:
    rule: str
    detail: str
    allowed: Literal[False] = False


Decision = Allowed | Refused


def day_budget(state: AccountState, config: ConstitutionConfig) -> float:
    """B: the day's margin budget, the band's limit on the balance at the start of the day."""
    return state.day_start_balance * state.band_pct


def _utc_time(now: datetime) -> time:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware (UTC)")
    return now.astimezone(UTC).time()


def _in_blackout(event: MacroEvent, now: datetime, config: ConstitutionConfig) -> bool:
    return event.at - config.blackout_before <= now <= event.at + config.blackout_after


def check_order(
    state: AccountState, order: Order, now: datetime, config: ConstitutionConfig
) -> Decision:
    """Allowed, or Refused by the first rule the order breaks."""
    if order.intent is Intent.EXIT:
        return Allowed()
    if state.kill_switch:
        return Refused("C11", "kill switch on: exits only")

    # C1: the budget comes from a valid band on a funded account.
    if state.day_start_balance <= 0:
        return Refused("C1", f"no margin balance ({state.day_start_balance:.2f})")
    if not 0 < state.band_pct <= config.max_band_pct:
        return Refused("C1", f"band {state.band_pct:.0%} outside 0-{config.max_band_pct:.0%}")
    b = day_budget(state, config)

    # C2: at most 5 slices of B/5 open; a re-entry only replaces a realised slice.
    if state.open_slices + order.slices > config.slices_per_trade:
        return Refused(
            "C2",
            f"{state.open_slices} slices open + {order.slices} > {config.slices_per_trade}",
        )
    slice_limit = b / config.slices_per_trade * order.slices * (1 + config.slice_tolerance)
    if order.margin > slice_limit:
        return Refused(
            "C2", f"margin {order.margin:.2f} > {slice_limit:.2f} for {order.slices} slice(s)"
        )

    # C3, C4, C5: the day's and the week's limits, in multiples of B.
    if state.day_pnl <= -config.daily_loss_b * b:
        return Refused(
            "C3", f"daily loss {state.day_pnl:.2f} reached -{config.daily_loss_b:g} B ({b:.2f})"
        )
    if state.day_pnl >= config.daily_target_b * b:
        return Refused(
            "C4",
            f"daily target {state.day_pnl:.2f} reached +{config.daily_target_b:g} B: "
            "no new trades or re-entries; open slices and the runner continue",
        )
    if state.week_pnl <= -config.weekly_loss_b * b:
        return Refused(
            "C5", f"weekly loss {state.week_pnl:.2f} reached -{config.weekly_loss_b:g} B"
        )

    # C7: every slice is protected on the exchange from the moment it fills.
    if not order.has_stop:
        return Refused("C7", "no exchange-side stop with the order")

    # C8: nothing new near the day boundary.
    if _utc_time(now) >= config.last_entry:
        return Refused("C8", f"no entries after {config.last_entry:%H:%M} UTC")

    # C9: out of the market around high-impact releases.
    for event in state.events:
        if event.high_impact and _in_blackout(event, now, config):
            return Refused("C9", f"{event.name} at {event.at:%H:%M} UTC: blackout")

    # C10: decisions only on fresh data and a healthy connection.
    if not state.connection_ok:
        return Refused("C10", "exchange connection degraded")
    for feed, limit in config.max_data_age.items():
        age = state.data_age.get(feed)
        if age is None or age > limit:
            shown = "missing" if age is None else f"{age.total_seconds():.0f}s old"
            return Refused("C10", f"{feed} {shown} (limit {limit.total_seconds():.0f}s)")

    return Allowed()


def close_all_due(state: AccountState, now: datetime, config: ConstitutionConfig) -> str | None:
    """Why every position must be closed now, or None. Called each cycle by the playbook."""
    if state.kill_switch:
        return "C11: kill switch"
    if state.day_start_balance > 0 and state.day_pnl <= -config.daily_loss_b * day_budget(
        state, config
    ):
        return "C3: daily loss limit"
    if _utc_time(now) >= config.flatten_at:
        return f"C8: flat before 00:00 UTC (from {config.flatten_at:%H:%M})"
    for event in state.events:
        if event.high_impact and event.at - config.blackout_before <= now < event.at:
            return f"C9: close before {event.name} at {event.at:%H:%M} UTC"
    return None
