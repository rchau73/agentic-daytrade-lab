"""The constitution: rules no order may break (PRD §9 E3, C1-C13).

Every order the bot wants to send goes through `check_order` first. The functions are
pure: the caller passes the account state and `now`, so a backtest replays them exactly.

- Entries and re-entries add risk: every rule applies to them.
- Exits reduce risk: they are always allowed (a stop, a target, a release, the kill switch
  all close positions), so a rule can never trap the bot in a trade.
- C8: the market never closes. 00:00 UTC closes the books (day P&L, limits, B), not the
  positions: an open trade carries over with its stops.

The budget (2026-12-19, `docs/product/decisions/2026-12-19-budget-from-margin-bands.md`, #152;
counted in BTC since #168, `docs/product/decisions/2026-12-19-targets-in-btc.md`):

- **B** (C1) is the full trade's notional whose initial margin is the DVOL band's share of the
  collateral: B = band x collateral / the exchange's initial-margin rate (`day_budget`). The
  books recorder computes it at 00:00 UTC and writes it, with the limits, in the day's book.
- **B in BTC** (#168): the goal is to accumulate BTC, so the books count in BTC. B is fixed in
  BTC at the book: B_btc = B / the index at the 00:00 book (`b_in_btc`). USD is a reference.
- **A slice** (C2) is B / 5 of notional, rounded down to the 10 USD contract (`slice_amount`).
  **On a quiet day** (#214, PRD v3.25: Saturday, Sunday, an NYSE holiday, 24 Dec - 1 Jan) it is
  B / 10: the day's book holds the size factor (`quiet_days.day_size`, `quiet_day_size` 0.5) and
  `AccountState.size_factor` carries it. C3-C5 and the drawdown cap stay on the full B.
- **The limits** (C3-C5, `day_limits`) are in % of that day's B_btc, in BTC: daily target
  +1 %, daily drawdown -0.5 %, weekly goal +3 % (reported only), weekly drawdown -1.5 %. The
  day's and the week's P&L they are compared with are in BTC too (`AccountState`): the equity
  in BTC, realized and open, less the day's (Monday's) start in BTC and the deposits. A rally
  with no BTC earned is not a profit; a fall with the bot flat is not a loss.
- **The drawdown cap** (C2, `cap_slice`): before a slice is placed or moved, the trade's loss
  in BTC if every filled slice and this one were stopped at its stop, fees and one tick
  included (the inverse contract's: amount x |1/entry - 1/stop|), must fit in the smaller of
  the day's and the week's drawdown left in BTC; else the slice shrinks to what fits, at least
  one contract, or is not placed.

**Test mode** (C12, #227, `docs/product/decisions/2026-12-20-test-mode.md`): a trade opened while
the owner's switch says `test` is a test trade until it closes. C3-C5 compare the **counted** P&L
only: the account's change less the test trades' net P&L, fees included (`AccountState.day_pnl_btc`
is already that). A test trade's orders (`AccountState.test`) are held instead to the test limits,
from the test trades' P&L only (`test_day_pnl_btc`, `test_week_pnl_btc`): -0.5 % of B a day, -1.5 %
of B a week (`test_limits`). Reached: no test entry until 00:00 UTC (Monday 00:00 UTC), and the
open test trade is closed at the daily one, as C3 closes a counted one. The drawdown cap of a test
trade is the test limits' room. Every other rule (C1, C2, C7, C9-C11, the quiet days) applies
unchanged.

**The manual book** (C13, #269,
`docs/product/decisions/2026-12-24-manual-trading-from-the-monitor.md`): the owner's trades from
the monitor run on the bot's sub-account, never at the same time as a bot trade. They are a book of
their own, as C12's test book: C3-C5 compare the counted P&L, which leaves the manual trades' net
P&L out (`AccountState.day_pnl_btc` is already that), and a manual trade's orders
(`AccountState.manual`) answer to the manual limits instead, from the manual trades' P&L only
(`manual_day_pnl_btc`, `manual_week_pnl_btc`): -0.5 % of B a day, -1.5 % of B a week
(`c13_limits`). Reached: no manual entry until 00:00 UTC (Monday 00:00 UTC), and the open manual
trade is closed at the daily one. At most 5 slices; C7 (an OCO bracket from the fill), C9, C10 and
C11 apply unchanged.

**The manual size** (C13, PRD v3.33, `docs/product/decisions/2026-12-24-manual-size-3x.md`): a
click is `manual_size_multiplier` (3) x the C2 slice (`manual_slice_amount`): 3 x B / 5 on a normal
day, 3 x B / 10 on a quiet day. The manual limits and the manual daily goal (+1 % of B,
`manual_daily_goal_pct`, shown, not a lock) are not scaled: they stay on B in BTC. The drawdown cap
holds every manual slice to the manual drawdown left (`drawdown_room` on a manual state).

Values come from `ConstitutionConfig`, versioned. Only the owner changes them (PRD §2, tier 1).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from agentic_daytrade_lab.trading.quiet_days import SizeReason

EPSILON = 1e-9
C3_DRAWDOWN = "C3: daily drawdown"
"""`close_all_due`'s reason when the day's drawdown is reached: flat until 00:00 UTC."""
TEST_DRAWDOWN = "C12: test daily drawdown"
"""`close_all_due`'s reason when a test trade is open and the test trades' day reached theirs."""
MANUAL_DRAWDOWN = "C13: manual daily drawdown"
"""`close_all_due`'s reason when a manual trade is open and the manual trades' day reached
theirs."""


class Intent(StrEnum):
    ENTRY = "entry"  # a slice of a new trade, or a later slice of the trade being built
    REENTRY = "reentry"  # one slice bought back on a pullback after an intermediate exit
    EXIT = "exit"  # any order that reduces the position


class ConstitutionConfig(BaseModel, frozen=True):
    """Tier 1 values. Changed only by the owner, through a pull request (PRD §2)."""

    version: str = "2026-12-24"
    # C1 (2026-12-19): B is the full trade's notional whose initial margin is the DVOL band's
    # share of the collateral: DVOL <= 45 -> 5 %, (45, 70] -> 10 %, > 70 -> 15 %.
    dvol_mid_above: float = Field(default=45.0, gt=0)  # a DVOL close above this: the mid band
    dvol_high_above: float = Field(default=70.0, gt=0)  # above this: the high band
    margin_band_low: float = Field(default=0.05, gt=0, le=1)
    margin_band_mid: float = Field(default=0.10, gt=0, le=1)
    margin_band_high: float = Field(default=0.15, gt=0, le=1)
    max_margin_band: float = Field(default=0.15, gt=0, le=1)  # C1: never above this
    im_reference_usd: float = Field(default=10_000.0, gt=0)
    """The amount `private/get_margins` is asked about to quote the initial-margin rate."""
    slices_per_trade: int = Field(default=5, ge=1)  # C2: slices of B / 5
    # C2 (2026-12-20, #214): on a quiet day (weekend, NYSE holiday, 24 Dec - 1 Jan) a slice is
    # this share of B / 5, i.e. B / 10. The limits C3-C5 stay on the full B.
    quiet_day_size: float = Field(default=0.5, gt=0, le=1)
    contract_usd: float = Field(default=10.0, gt=0)  # BTC-PERPETUAL's contract: the size step
    # C3-C5 (2026-12-19), in fractions of B, counted in BTC (#168): of B_btc.
    daily_target_pct: float = Field(default=0.01, gt=0)  # C4: +1 % of B
    daily_drawdown_pct: float = Field(default=0.005, gt=0)  # C3: -0.5 % of B
    weekly_goal_pct: float = Field(default=0.03, gt=0)  # C5: +3 % of B, a goal, not a limit
    weekly_drawdown_pct: float = Field(default=0.015, gt=0)  # C5: -1.5 % of B
    # C12 (2026-12-20, #227): the test trades' own drawdowns, of the same B_btc, test P&L only.
    test_daily_drawdown_pct: float = Field(default=0.005, gt=0)  # -0.5 % of B a day
    test_weekly_drawdown_pct: float = Field(default=0.015, gt=0)  # -1.5 % of B a week
    # C13 (2026-12-24, #269): the manual trades' own drawdowns, of the same B_btc, manual P&L only.
    manual_daily_drawdown_pct: float = Field(default=0.005, gt=0)  # -0.5 % of B a day
    manual_weekly_drawdown_pct: float = Field(default=0.015, gt=0)  # -1.5 % of B a week
    # C13 (2026-12-24, PRD v3.33): a manual click is this many C2 slices (3 x B / 5, 3 x B / 10 on
    # a quiet day). The manual limits above and the goal below are not scaled.
    manual_size_multiplier: float = Field(default=3.0, ge=1)
    manual_daily_goal_pct: float = Field(default=0.01, gt=0)  # +1 % of B, shown, not a lock
    # C2's drawdown cap: the costs of a stop.
    taker_fee: float = Field(default=0.0005, ge=0, lt=0.01)
    """The taker fee when the exchange's own quote was not read (BTC-PERPETUAL: 0.05 %)."""
    tick: float = Field(default=0.5, gt=0)  # one tick of slippage on the stop
    blackout_before: timedelta = timedelta(minutes=15)  # C9
    blackout_after: timedelta = timedelta(minutes=5)  # C9
    max_data_age: dict[str, timedelta] = {  # C10
        "candles_30s": timedelta(seconds=45),
        "walls": timedelta(minutes=2),
        # Flow = Times & Trades aggression + the DOM, read second by second. Its age is the
        # time since the recorder last confirmed it is up to date with the exchange, not since
        # the last trade (a quiet book is still a fresh reading). 1.5 s (the owner, 2026-12-28,
        # decisions/2026-12-28-c10-flow-age.md; was 1 s).
        "flow": timedelta(milliseconds=1500),
    }
    slice_tolerance: float = Field(default=0.01, ge=0)  # rounding to contract sizes

    @model_validator(mode="after")
    def _bands_in_order(self) -> Self:
        if not self.dvol_mid_above < self.dvol_high_above:
            raise ValueError("dvol_mid_above must be below dvol_high_above")
        if not self.margin_band_low <= self.margin_band_mid <= self.margin_band_high:
            raise ValueError("the margin bands must rise with DVOL")
        if self.margin_band_high > self.max_margin_band:
            raise ValueError("margin_band_high is above max_margin_band (C1)")
        return self


@dataclass(frozen=True)
class MacroEvent:
    name: str
    at: datetime  # UTC
    high_impact: bool


@dataclass(frozen=True)
class Limits:
    """The day's targets and drawdowns from that day's B (C3-C5), in BTC (#168) wherever the
    constitution reads them; a book also keeps them in USD as a reference. The drawdowns are
    negative: the day's P&L at or below `daily_drawdown` is C3."""

    daily_target: float
    daily_drawdown: float
    weekly_goal: float
    weekly_drawdown: float


@dataclass(frozen=True)
class AccountState:
    """What the rules read. B in USD notional (it sizes the slices, C1-C2) and in BTC; the P&L
    and the limits in BTC (#168), net of fees, realized plus open."""

    b: float  # the day's B (USD notional, C1) from the book; 0: no B, no entry
    b_btc: float  # B fixed in BTC at the book: B / the index at 00:00 (#168); 0: no B, no entry
    day_pnl_btc: float  # the equity in BTC since 00:00 UTC, carried positions included (C8)
    week_pnl_btc: float  # the same since Monday 00:00 UTC (C5)
    open_slices: int  # slices open in the current trade
    data_age: dict[str, timedelta]  # age of each live feed
    building_trade: bool = False  # the open trade is still being built: no exit step taken yet
    connection_ok: bool = True
    kill_switch: bool = False
    events: tuple[MacroEvent, ...] = field(default_factory=tuple)
    limits: Limits | None = None
    """The day's limits in BTC as the book recorded them; None: `day_limits(b_btc)` under the
    config."""
    size_factor: float = 1.0
    """The day's slice size factor from its book (#214): 1, or 0.5 on a quiet day (B / 10). It
    sizes the new slices only; the limits stay on the full B."""
    size_reason: SizeReason | None = None
    """Why the size factor is below 1 ("weekend", "holiday", "year-end"); journaled only."""
    test: bool = False
    """C12 (#227): the orders are a test trade's (the open trade's mode, else the switch's for a
    new trade): the test limits apply instead of C3-C5."""
    test_day_pnl_btc: float = 0.0
    """The test trades' net P&L since 00:00 UTC (fees in, the open test trade's included); it is
    NOT in `day_pnl_btc`, which is the counted P&L."""
    test_week_pnl_btc: float = 0.0
    """The same since Monday 00:00 UTC."""
    manual: bool = False
    """C13 (#269): the orders are a manual trade's (the owner's, from the monitor): the manual
    limits apply instead of C3-C5."""
    manual_day_pnl_btc: float = 0.0
    """The manual trades' net P&L since 00:00 UTC (fees in, the open manual trade's included); it
    is NOT in `day_pnl_btc`, which is the counted P&L."""
    manual_week_pnl_btc: float = 0.0
    """The same since Monday 00:00 UTC."""


@dataclass(frozen=True)
class Order:
    intent: Intent
    slices: int = 1
    amount: float = 0.0  # USD notional of BTC-PERPETUAL the order adds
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


# --- C1: B from the margin band ------------------------------------------------------------------


def margin_band(dvol: float, config: ConstitutionConfig) -> float:
    """The initial-margin share of the collateral one DVOL daily close gives (C1): <= 45 low,
    (45, 70] mid, > 70 high."""
    if dvol > config.dvol_high_above:
        return config.margin_band_high
    if dvol > config.dvol_mid_above:
        return config.margin_band_mid
    return config.margin_band_low


def im_rate(margin_coin: float, index_price: float, amount_usd: float) -> float:
    """The exchange's initial-margin rate from `private/get_margins`: the margin it asks (in the
    coin) for `amount_usd` of the perpetual, valued at the index, over that amount."""
    if amount_usd <= 0:
        raise ValueError("the reference amount must be positive")
    return margin_coin * index_price / amount_usd


def day_budget(band: float, collateral_usd: float, rate: float) -> float:
    """B (C1): the notional whose initial margin is `band` of the collateral, to the dollar.

    B = band x collateral / initial-margin rate. 0 with no collateral or no rate."""
    if collateral_usd <= 0 or rate <= 0 or band <= 0:
        return 0.0
    return float(round(band * collateral_usd / rate))


BTC_PLACES = 8  # one satoshi
USD_PLACES = 2  # one cent


def b_in_btc(b_usd: float, index: float) -> float:
    """B fixed in BTC at the book (#168): B / the index at 00:00, to the satoshi. 0 with no B or
    no index. 73,755 USD at 45,700 is 1.61389497 BTC."""
    if b_usd <= 0 or index <= 0:
        return 0.0
    return round(b_usd / index, BTC_PLACES)


def day_limits(b: float, config: ConstitutionConfig, places: int = BTC_PLACES) -> Limits:
    """C3-C5 from the day's B, in B's unit: from B_btc in BTC to the satoshi (what the rules
    compare, #168), or from B in USD to the cent with `places=USD_PLACES` (the reference)."""
    return Limits(
        daily_target=round(config.daily_target_pct * b, places),
        daily_drawdown=-round(config.daily_drawdown_pct * b, places),
        weekly_goal=round(config.weekly_goal_pct * b, places),
        weekly_drawdown=-round(config.weekly_drawdown_pct * b, places),
    )


def limits_of(state: AccountState, config: ConstitutionConfig) -> Limits:
    """The book's limits in BTC, or the config's on the state's B_btc."""
    return state.limits if state.limits is not None else day_limits(state.b_btc, config)


@dataclass(frozen=True)
class C12Limits:
    """C12 (#227): the test trades' drawdowns in BTC, negative, from the day's B_btc."""

    daily_drawdown: float
    weekly_drawdown: float


def c12_limits(b_btc: float, config: ConstitutionConfig) -> C12Limits:
    """The test drawdowns from B_btc, to the satoshi: -0.5 % and -1.5 % of B by default."""
    return C12Limits(
        daily_drawdown=-round(config.test_daily_drawdown_pct * b_btc, BTC_PLACES),
        weekly_drawdown=-round(config.test_weekly_drawdown_pct * b_btc, BTC_PLACES),
    )


@dataclass(frozen=True)
class C13Limits:
    """C13 (#269): the manual trades' drawdowns in BTC, negative, from the day's B_btc."""

    daily_drawdown: float
    weekly_drawdown: float


def c13_limits(b_btc: float, config: ConstitutionConfig) -> C13Limits:
    """The manual drawdowns from B_btc, to the satoshi: -0.5 % and -1.5 % of B by default."""
    return C13Limits(
        daily_drawdown=-round(config.manual_daily_drawdown_pct * b_btc, BTC_PLACES),
        weekly_drawdown=-round(config.manual_weekly_drawdown_pct * b_btc, BTC_PLACES),
    )


def _drawdowns(
    state: AccountState, config: ConstitutionConfig
) -> tuple[float, float, float, float]:
    """(day P&L, week P&L, daily drawdown, weekly drawdown) the state's orders answer to: the
    counted ones (C3, C5), a test trade's own (C12) or a manual trade's own (C13)."""
    if state.manual:
        manual = c13_limits(state.b_btc, config)
        return (
            state.manual_day_pnl_btc,
            state.manual_week_pnl_btc,
            manual.daily_drawdown,
            manual.weekly_drawdown,
        )
    if state.test:
        test = c12_limits(state.b_btc, config)
        return (
            state.test_day_pnl_btc,
            state.test_week_pnl_btc,
            test.daily_drawdown,
            test.weekly_drawdown,
        )
    limits = limits_of(state, config)
    return state.day_pnl_btc, state.week_pnl_btc, limits.daily_drawdown, limits.weekly_drawdown


def slice_amount(b: float, config: ConstitutionConfig, size_factor: float = 1.0) -> float:
    """C2: one slice, B / 5 of notional x the day's size factor (#214: 0.5 on a quiet day, B /
    10), rounded down to the contract (0: below one contract)."""
    if b <= 0 or size_factor <= 0:
        return 0.0
    step = config.contract_usd
    return math.floor(b * size_factor / config.slices_per_trade / step + EPSILON) * step


def manual_slice_amount(b: float, config: ConstitutionConfig, size_factor: float = 1.0) -> float:
    """C13 (PRD v3.33): one manual click, `manual_size_multiplier` (3) x the C2 slice, rounded
    down to the contract: 3 x B / 5, or 3 x B / 10 on a quiet day (0: below one contract)."""
    step = config.contract_usd
    one = slice_amount(b, config, size_factor)
    return math.floor(one * config.manual_size_multiplier / step + EPSILON) * step


def manual_goal(b_btc: float, config: ConstitutionConfig) -> float:
    """C13 (PRD v3.33): the manual book's daily goal in BTC, +1 % of B_btc to the satoshi. Shown
    with its progress; not a lock (the owner may keep trading after it)."""
    return round(config.manual_daily_goal_pct * b_btc, BTC_PLACES) if b_btc > 0 else 0.0


# --- C2: the drawdown cap on every slice ---------------------------------------------------------


@dataclass(frozen=True)
class Leg:
    """A slice in the worst case: `amount` USD at `price` (its fill, or its trigger)."""

    amount: float
    price: float


@dataclass(frozen=True)
class Cap:
    """The cap's answer for one slice: the amount that fits (USD notional, 0: none), the room
    left and what the slice asked for would need (BTC, #168)."""

    amount: float
    room: float
    needs: float

    @property
    def capped(self) -> bool:
        return self.needs > self.room + EPSILON

    def reason(self) -> str:
        return f"capped by the drawdown left: room {self.room:.8f} BTC, needs {self.needs:.8f} BTC"


def drawdown_room(state: AccountState, config: ConstitutionConfig) -> float:
    """What a trade may still lose (BTC, #168): the smaller of the day's and the week's drawdown
    left, the P&L realized and open; a test trade's from the test limits (C12)."""
    day, week, daily, weekly = _drawdowns(state, config)
    return round(min(day - daily, week - weekly), BTC_PLACES)


def _loss_per_usd(price: float, stop: float, entry_fee: bool, fee: float, tick: float) -> float:
    """A leg's loss at the stop in BTC per USD of notional (#168), the inverse contract's, exact
    for a buy and a sell: |1/price - 1/stop|, plus one tick of slippage past the stop (taken on
    the side where it costs more, tick / (stop x (stop - tick))), plus the stop's taker fee on
    its BTC notional (fee / stop) and, for a slice not filled yet, its entry's (fee / price)."""
    loss = abs(1 / price - 1 / stop) + tick / (stop * (stop - tick)) + fee / stop
    return loss + fee / price if entry_fee else loss


def worst_case_loss(
    filled: Sequence[Leg],
    new: Leg | None,
    stop: float,
    config: ConstitutionConfig,
    taker_fee: float | None = None,
) -> float:
    """The trade's loss in BTC (#168) if every filled slice and `new` were stopped at `stop`.

    Per leg: amount x |1/(fill or trigger) - 1/stop|, plus one tick, plus the taker fee of the
    stop; `new` also pays its own entry's (the filled slices' entry fees are already in the
    day's P&L)."""
    if stop <= config.tick:
        raise ValueError("the stop must be a positive price")
    fee = config.taker_fee if taker_fee is None else taker_fee
    loss = sum(
        leg.amount * _loss_per_usd(leg.price, stop, False, fee, config.tick) for leg in filled
    )
    if new is not None:
        loss += new.amount * _loss_per_usd(new.price, stop, True, fee, config.tick)
    return loss


def held_loss(
    held: Sequence[tuple[Leg, float]], config: ConstitutionConfig, taker_fee: float | None = None
) -> float:
    """The loss in BTC if each open slice in `held` were stopped at its own stop (#222: a
    pullback slice, a breakout add), as `worst_case_loss` counts a filled slice."""
    return sum(worst_case_loss([leg], None, stop, config, taker_fee) for leg, stop in held)


def cap_slice(
    state: AccountState,
    filled: Sequence[Leg],
    new: Leg,
    stop: float,
    config: ConstitutionConfig,
    taker_fee: float | None = None,
    held: Sequence[tuple[Leg, float]] = (),
) -> Cap:
    """C2's drawdown cap, before a slice is placed or moved: the largest amount, up to
    `new.amount`, rounded down to the contract, whose trade's loss in BTC still fits in the
    drawdown left in BTC. Below one contract: 0, no slice.

    `held`: the trade's other open slices, each counted to its own stop (#222)."""
    room = drawdown_room(state, config)
    extra = held_loss(held, config, taker_fee)
    needs = worst_case_loss(filled, new, stop, config, taker_fee) + extra
    if needs <= room + EPSILON:
        return Cap(new.amount, room, needs)
    fee = config.taker_fee if taker_fee is None else taker_fee
    base = worst_case_loss(filled, None, stop, config, taker_fee) + extra
    per_usd = _loss_per_usd(new.price, stop, True, fee, config.tick)
    fits = (room - base) / per_usd if per_usd > 0 else 0.0
    step = config.contract_usd
    amount = max(0.0, math.floor(fits / step + EPSILON) * step)
    amount = min(amount, new.amount)
    return Cap(amount if amount >= step else 0.0, room, needs)


def _require_aware(now: datetime) -> None:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware (UTC)")


def _in_blackout(event: MacroEvent, now: datetime, config: ConstitutionConfig) -> bool:
    return event.at - config.blackout_before <= now <= event.at + config.blackout_after


def _limit_refusal(state: AccountState, order: Order, config: ConstitutionConfig) -> Refused | None:
    """C3, C4, C5: the day's and the week's limits, in % of B, in BTC (#168): the book's
    figures, against the counted P&L."""
    limits = limits_of(state, config)
    day, week = state.day_pnl_btc, state.week_pnl_btc
    if day <= limits.daily_drawdown:
        return Refused(
            "C3",
            f"daily drawdown {day:+.8f} reached {limits.daily_drawdown:+.8f} BTC "
            f"(-{config.daily_drawdown_pct:.1%} of B {state.b_btc:.8f} BTC): "
            "no entries until 00:00 UTC",
        )
    finishing_build = (
        order.intent is Intent.ENTRY and state.building_trade and state.open_slices > 0
    )
    if day >= limits.daily_target and not finishing_build:
        return Refused(
            "C4",
            f"daily target {day:+.8f} reached {limits.daily_target:+.8f} BTC: "
            "no new trades or re-entries; the trade being built and its exits continue",
        )
    if week <= limits.weekly_drawdown:
        return Refused(
            "C5",
            f"weekly drawdown {week:+.8f} reached {limits.weekly_drawdown:+.8f} BTC: "
            "no entries until Monday 00:00 UTC",
        )
    return None


def _test_refusal(state: AccountState, config: ConstitutionConfig) -> Refused | None:
    """C12: the test trades' day or week reached its drawdown: no test entry until 00:00 UTC
    (Monday 00:00 UTC)."""
    test = c12_limits(state.b_btc, config)
    day, week = state.test_day_pnl_btc, state.test_week_pnl_btc
    if day <= test.daily_drawdown:
        return Refused(
            "C12",
            f"test daily drawdown {day:+.8f} reached {test.daily_drawdown:+.8f} BTC "
            f"(-{config.test_daily_drawdown_pct:.1%} of B {state.b_btc:.8f} BTC): "
            "no test entries until 00:00 UTC",
        )
    if week <= test.weekly_drawdown:
        return Refused(
            "C12",
            f"test weekly drawdown {week:+.8f} reached {test.weekly_drawdown:+.8f} BTC: "
            "no test entries until Monday 00:00 UTC",
        )
    return None


def _manual_refusal(state: AccountState, config: ConstitutionConfig) -> Refused | None:
    """C13: the manual trades' day or week reached its drawdown: no manual entry until 00:00 UTC
    (Monday 00:00 UTC)."""
    manual = c13_limits(state.b_btc, config)
    day, week = state.manual_day_pnl_btc, state.manual_week_pnl_btc
    if day <= manual.daily_drawdown:
        return Refused(
            "C13",
            f"manual daily drawdown {day:+.8f} reached {manual.daily_drawdown:+.8f} BTC "
            f"(-{config.manual_daily_drawdown_pct:.1%} of B {state.b_btc:.8f} BTC): "
            "no manual entries until 00:00 UTC",
        )
    if week <= manual.weekly_drawdown:
        return Refused(
            "C13",
            f"manual weekly drawdown {week:+.8f} reached {manual.weekly_drawdown:+.8f} BTC: "
            "no manual entries until Monday 00:00 UTC",
        )
    return None


def check_order(
    state: AccountState, order: Order, now: datetime, config: ConstitutionConfig
) -> Decision:
    """Allowed, or Refused by the first rule the order breaks."""
    _require_aware(now)
    if order.intent is Intent.EXIT:
        return Allowed()
    if state.kill_switch:
        return Refused("C11", "kill switch on: exits only")

    # C1: the budget comes from the day's book, in USD (the slices) and in BTC (the limits).
    b = state.b
    if b <= 0:
        return Refused("C1", "no B: the day's book has no budget from the margin band")
    if state.b_btc <= 0:
        return Refused("C1", "no B in BTC: the day's book has no index to fix B in BTC")

    # C2: at most 5 slices of B/5 open (B/10 on a quiet day, #214; 3 x that for a manual trade,
    # C13); a re-entry only replaces a realised slice.
    if state.open_slices + order.slices > config.slices_per_trade:
        return Refused(
            "C2",
            f"{state.open_slices} slices open + {order.slices} > {config.slices_per_trade}",
        )
    per_slice = b * state.size_factor / config.slices_per_trade
    if state.manual:  # C13 (PRD v3.33): a manual slice is 3 x the C2 slice
        per_slice *= config.manual_size_multiplier
    slice_limit = per_slice * order.slices * (1 + config.slice_tolerance)
    if order.amount > slice_limit:
        return Refused(
            "C2", f"{order.amount:,.2f} USD > {slice_limit:,.2f} for {order.slices} slice(s)"
        )

    # C3, C4, C5 on the counted P&L (C12, C13: the test and manual trades' is not in it); a test
    # trade's orders answer to the test limits instead, a manual trade's to the manual ones.
    if state.manual:
        limited = _manual_refusal(state, config)
    elif state.test:
        limited = _test_refusal(state, config)
    else:
        limited = _limit_refusal(state, order, config)
    if limited is not None:
        return limited

    # C7: every slice is protected on the exchange from the moment it fills.
    if not order.has_stop:
        return Refused("C7", "no exchange-side stop with the order")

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
    """Why every position must be closed now, or None. Called each cycle by the playbook.

    00:00 UTC is not a reason (C8): the day ends for the books, not for the positions.
    """
    _require_aware(now)
    if state.kill_switch:
        return "C11: kill switch"
    if state.b_btc > 0:
        day, _, daily, _ = _drawdowns(state, config)
        if day <= daily:
            if state.manual:
                return MANUAL_DRAWDOWN
            return TEST_DRAWDOWN if state.test else C3_DRAWDOWN
    for event in state.events:
        if event.high_impact and event.at - config.blackout_before <= now < event.at:
            return f"C9: close before {event.name} at {event.at:%H:%M} UTC"
    return None
