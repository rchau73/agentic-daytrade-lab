"""The owner's takeovers beside the bot's own path (PRD E9, decision 2026-12-28, item 6).

Every takeover is a lesson for the models: the journal holds both outcomes. The owner's path is
the live trade after the takeover (its `fill` lines); the bot's is its shadow from the takeover
on (`shadow/takeover_path.py`: `setup` "bot path after takeover", ids `T-<trade>`). Per takeover,
`compare` reports both paths, measured on the position held at the takeover:

- **P&L in BTC net of fees**: each exit after the takeover, `amount x (1/average entry -
  1/price)` signed by the side, less its fee (the owner's: the exchange's fee when the `fill`
  line carries it, else the taker rate; the bot path's: its exits' `fee_btc`). The average entry
  is the trade's, from its entry fills, for both paths, so the two are comparable to the satoshi
  once both are flat. The entries' fees were paid before the takeover, by both paths: in neither.
  In % of B: of the takeover day's B (the books), null without a book.
- **Max adverse excursion** (`mae_pts`): the furthest the price went against the trade from the
  takeover price while that path held a position; **risk carried** (`risk_btc`): the most it had
  at risk to its stops on any bar. Both measured by the shadow on the same 30 s bars.
- **Duration**: from the takeover to that path's last exit.

A path that has not ended has no P&L (null, `missing` says so): never a guess. Then the
takeovers are grouped by **reason** (the pick list) and by **setup** (the trade's rule:
continuation or wall range, `trades.setup_of`). When at least `case_study.MIN_CASES` compared
takeovers share a reason and a setup and the owner's path did better in most of them, a
**shadow hypothesis** is proposed, as the owner's cases' are (`case_study.py`): a proposal only,
the owner approves it, shadow mode first. No new rule mechanism.

Read only: the journal and the books are read; nothing here can place an order or steer the bot.
"""

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from agentic_daytrade_lab.analyst.case_study import MIN_CASES
from agentic_daytrade_lab.analyst.stats import b_by_day
from agentic_daytrade_lab.analyst.trades import TAKER_FEE, setup_of
from agentic_daytrade_lab.bot.journal import TAKEN_OVER, TAKEOVER, BotJournal, fill_fee, parse_time
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.schema import (
    AnalystTakeover,
    AnalystTakeoverGroup,
    AnalystTakeovers,
    TradeSide,
)
from agentic_daytrade_lab.shadow.takeover_path import SETUP

log = logging.getLogger(__name__)

EPSILON = 1e-9
BTC_DIGITS = 8
PCT_DIGITS = 3
METHOD = (
    "Per takeover, the owner's path (the live trade's exits after the takeover) beside the "
    "bot's own (its shadow from the takeover on, by today's exit rules; it does not play the "
    "slices not yet placed, the re-entries or the flow exits). P&L of the position held at the "
    "takeover, net of the exits' fees, at the trade's average entry; MAE from the takeover price."
)


@dataclass
class _Fill:
    at: datetime
    kind: str
    amount: float
    price: float
    fee: float


@dataclass
class _Trade:
    number: int
    side: TradeSide
    rule: str | None
    fills: list[_Fill] = field(default_factory=list)
    taken: dict[str, Any] | None = None
    closed_at: datetime | None = None
    path: list[dict[str, Any]] = field(default_factory=list)


def read_takeovers(
    journal_root: Path,
    asset: str,
    first: date,
    last: date,
    books: BooksStore | None = None,
) -> AnalystTakeovers | None:
    """The takeovers made from `first` to `last` (UTC days); None when there is none. The week
    before is read too (the trade's entries), and the day after `last` (a path ending later)."""
    journal = BotJournal(journal_root, asset)
    lines: list[dict[str, Any]] = []
    for n in range((last - first).days + 9):
        lines += journal.lines(first - timedelta(days=7) + timedelta(days=n))
    missing: list[str] = []
    b_of = b_by_day(books, asset, first, last, missing)
    cases = [
        c for c in compare(lines, lambda d: b_of.get(d)) if first <= c.taken_over_at.date() <= last
    ]
    if not cases:
        return None
    return summarise(cases, missing)


def compare(
    lines: Iterable[Mapping[str, Any]], b_of: Callable[[date], float | None]
) -> list[AnalystTakeover]:
    """Each taken-over trade in `lines`, owner vs bot path; `b_of` a day's B in BTC."""
    trades: dict[int, _Trade] = {}
    for record in lines:
        try:
            _fold(record, trades)
        except (KeyError, TypeError, ValueError) as error:
            log.warning("analyst takeovers: skipped a journal line it cannot read (%s)", error)
    out = [_case(t, b_of) for t in trades.values() if t.taken is not None]
    return sorted(out, key=lambda c: (c.taken_over_at, c.trade_id))


def summarise(cases: list[AnalystTakeover], missing: list[str]) -> AnalystTakeovers:
    by_reason = _groups(cases, lambda c: c.reason)
    by_setup = _groups(cases, lambda c: c.setup)
    both = _groups(cases, lambda c: f"{c.reason} · {c.setup}")
    proposals = [
        (
            f"Run '{g.key}' as a shadow hypothesis: in {g.owner_better} of {g.compared} "
            f"takeovers the owner's path beat the bot's by {g.difference_btc:+.8f} BTC in all"
            f"{'' if g.difference_b_pct is None else f' ({g.difference_b_pct:+.3f} % of B)'}. "
            "Proposal — needs the owner's approval; shadow mode first, no order."
        )
        for g in both
        if g.compared >= MIN_CASES and g.owner_better * 2 > g.compared
    ]
    return AnalystTakeovers(
        method=METHOD,
        cases=cases,
        by_reason=by_reason,
        by_setup=by_setup,
        min_cases=MIN_CASES,
        proposals=proposals,
        missing=missing,
    )


# --- folding the lines ----------------------------------------------------------------------------


def _fold(record: Mapping[str, Any], trades: dict[int, _Trade]) -> None:
    event = record.get("event")
    if record.get("shadow") is True:
        number = record.get("live_trade")
        if record.get("setup") == SETUP and isinstance(number, int) and number in trades:
            trades[number].path.append(dict(record))
        return
    number = record.get("trade")
    if not isinstance(number, int):
        return
    if event == "trade":
        if record.get("mode") == "test":
            return  # a test trade (#227): in no result
        side: TradeSide = "buy" if record["direction"] in ("buy", "long") else "sell"
        trades[number] = _Trade(number, side, record.get("rule"))
        return
    trade = trades.get(number)
    if trade is None:
        return
    if event == "fill":
        trade.fills.append(
            _Fill(
                parse_time(record.get("fill_time") or record["time"]),
                str(record.get("kind")),
                float(record["amount"]),
                float(record["price"]),
                fill_fee(dict(record), TAKER_FEE).coin,
            )
        )
    elif event == TAKEOVER and record.get("action") == TAKEN_OVER:
        trade.taken = dict(record)
    elif event == "trade closed":
        trade.closed_at = parse_time(record["time"])


# --- one takeover ---------------------------------------------------------------------------------


def _case(t: _Trade, b_of: Callable[[date], float | None]) -> AnalystTakeover:
    taken = t.taken
    assert taken is not None
    at = parse_time(taken["time"])
    missing: list[str] = []
    entries = [f for f in t.fills if f.kind == "entry"]
    coins = sum(f.amount / f.price for f in entries)
    average = sum(f.amount for f in entries) / coins if coins > 0 else None
    sign = 1.0 if t.side == "buy" else -1.0
    b = b_of(at.date())
    if b is None:
        missing.append(f"no B for {at.date()}: % of B unknown")

    owner_pnl: float | None = None
    if average is None:
        missing.append("the trade's entries are not in the journal read")
    elif t.closed_at is None:
        missing.append("the owner's trade is still open")
    else:
        closing = [f for f in t.fills if f.kind != "entry" and f.at >= at]
        owner_pnl = sum(sign * f.amount * (1 / average - 1 / f.price) - f.fee for f in closing)

    exits_ = [x for x in t.path if x.get("event") == "shadow exit"]
    final = next((x for x in exits_ if x.get("final")), None)
    bot_pnl: float | None = None
    bot_closed: datetime | None = None
    if not t.path:
        missing.append("no bot path journaled (the shadow was off, or a restart came first)")
    elif final is None:
        missing.append("the bot path has not ended")
    elif average is not None:
        bot_closed = parse_time(final["time"])
        bot_pnl = sum(
            _shadow_pnl(x, average, sign) for x in exits_ if parse_time(x["time"]) <= bot_closed
        )
    path = (t.path[-1].get("state") or {}).get("path") or {} if t.path else {}

    def pct(x: float | None) -> float | None:
        return None if x is None or not b else round(x / b * 100, PCT_DIGITS)

    def btc(x: float | None) -> float | None:
        return None if x is None else round(x, BTC_DIGITS)

    difference = None if owner_pnl is None or bot_pnl is None else owner_pnl - bot_pnl
    better = _better(difference)
    price = taken.get("price")
    return AnalystTakeover(
        trade_id=str(t.number),
        setup=setup_of(t.rule),
        side=t.side,
        reason=str(taken.get("reason") or "other"),
        note=taken.get("note"),
        taken_over_at=at,
        takeover_price=float(price) if isinstance(price, (int, float)) else None,
        owner_closed_at=t.closed_at,
        owner_pnl_btc=btc(owner_pnl),
        owner_pnl_b_pct=pct(owner_pnl),
        owner_mae_pts=_float(path.get("owner_mae_pts")),
        owner_risk_btc=btc(_float(path.get("owner_risk_btc"))),
        owner_duration_s=None if t.closed_at is None else (t.closed_at - at).total_seconds(),
        bot_closed_at=bot_closed,
        bot_pnl_btc=btc(bot_pnl),
        bot_pnl_b_pct=pct(bot_pnl),
        bot_mae_pts=_float(path.get("mae_pts")),
        bot_risk_btc=btc(_float(path.get("risk_btc"))),
        bot_duration_s=None if bot_closed is None else (bot_closed - at).total_seconds(),
        difference_btc=btc(difference),
        better=better,
        missing=missing,
    )


def _better(difference: float | None) -> Literal["owner", "bot", "same"] | None:
    if difference is None:
        return None
    if abs(difference) < EPSILON:
        return "same"
    return "owner" if difference > 0 else "bot"


def _shadow_pnl(exit_: Mapping[str, Any], average: float, sign: float) -> float:
    """One bot-path exit at the trade's average entry, net of its fee."""
    usd = sum(float(s["size"]) for s in exit_.get("slices") or [])
    price = float(exit_["price"])
    return sign * usd * (1 / average - 1 / price) - float(exit_.get("fee_btc") or 0.0)


def _groups(
    cases: list[AnalystTakeover], key: Callable[[AnalystTakeover], str]
) -> list[AnalystTakeoverGroup]:
    out: list[AnalystTakeoverGroup] = []
    for k in sorted({key(c) for c in cases}):
        mine = [c for c in cases if key(c) == k]
        both = [c for c in mine if c.difference_btc is not None]
        pcts = [
            c.owner_pnl_b_pct - c.bot_pnl_b_pct
            for c in both
            if c.owner_pnl_b_pct is not None and c.bot_pnl_b_pct is not None
        ]
        out.append(
            AnalystTakeoverGroup(
                key=k,
                count=len(mine),
                compared=len(both),
                owner_better=sum(c.better == "owner" for c in both),
                bot_better=sum(c.better == "bot" for c in both),
                owner_pnl_btc=round(sum(c.owner_pnl_btc or 0.0 for c in both), BTC_DIGITS),
                bot_pnl_btc=round(sum(c.bot_pnl_btc or 0.0 for c in both), BTC_DIGITS),
                difference_btc=round(sum(c.difference_btc or 0.0 for c in both), BTC_DIGITS),
                difference_b_pct=round(sum(pcts), PCT_DIGITS)
                if len(pcts) == len(both) and pcts
                else None,
            )
        )
    return out


def _float(x: Any) -> float | None:
    return float(x) if isinstance(x, (int, float)) else None
