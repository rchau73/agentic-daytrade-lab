"""One past trade for the Overview's review mode (#321): `GET /api/trade-review`, read only.

The owner clicks a trade on the Performance page and the Overview's 5 min and 30 s charts freeze
on it. The candles and the walls come from the history APIs (`/api/candles`, `/api/walls` with
`from` and `to`); this reads what only the bot's journal knows, for that one trade:

- its chart marks (`mark` lines: the signal, each entry and exit at its fill, every change of its
  resting stops), as the live stream sends them (`trades.trade_event`);
- every change of its exit targets: the `exit order` lines (`place`, `move`, `cancel`, `skip`)
  and the closing `fill` lines, so the page can draw each target as a step line over time;
- its `trade` line (side, rule, the decision's time and reason) and its `trade closed` line;
- its `flow state` lines (#325): each change of its flow state in shadow, with the evidence and
  the risk/return left, for the playback's event log;
- its `takeover` lines (PRD E9): when the owner took it over (`taken_over_at`, price, reason),
  and each target the owner moved or cancelled after, as a target change.

**Bounded.** It never scans the history: it reads the day asked (the trade's closing day, as the
Performance page gives it) and, only until it finds the trade's first line, at most
`REVIEW_DAYS_BACK` days before; and the day after while the trade is not closed (never past
today). At most `REVIEW_DAYS_BACK + 2` files, each once.
"""

import logging
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

from agentic_daytrade_lab.bot.journal import (
    EXIT_ORDER,
    FILL,
    FLOW_STATE,
    MARK,
    TAKEN_OVER,
    TAKEOVER,
    TEST_MODE,
    TRADE,
    TRADE_CLOSED,
    BotJournal,
)
from agentic_daytrade_lab.monitor.schema import (
    FlowStateChange,
    FlowStateName,
    TradeEventData,
    TradeReview,
    TradeTargetAction,
    TradeTargetChange,
)
from agentic_daytrade_lab.monitor.trades import trade_event

log = logging.getLogger(__name__)

REVIEW_DAYS_BACK = 2
"""Days read before the one asked, until the trade's first line: a trade carries over 00:00 UTC
(C8), rarely more than a day."""
TRADE_ID = re.compile(r"^\d{1,20}$")
"""A bot trade's number (`trade_number`): digits only. Shadow ids ("P-…") are never reviewed."""
TARGET_ACTIONS: frozenset[str] = frozenset({"place", "move", "cancel", "skip"})


def valid_trade_id(trade_id: str) -> bool:
    return TRADE_ID.fullmatch(trade_id) is not None


class TradeReviewReader:
    """One asset's journal, read one trade at a time."""

    def __init__(self, journal: BotJournal) -> None:
        self.journal = journal

    def read(self, trade_id: str, day: date, now: datetime) -> TradeReview:
        """The trade's events and target changes, from its day files only."""
        if not valid_trade_id(trade_id):
            raise ValueError(f"not a trade number: {trade_id!r}")
        today = now.astimezone(UTC).date()
        by_day: dict[date, list[dict[str, Any]]] = {}
        if day <= today:
            by_day[day] = self._of_trade(day, trade_id)
        back = day
        while not _opened(by_day) and (day - back).days < REVIEW_DAYS_BACK:
            back -= timedelta(days=1)
            by_day[back] = self._of_trade(back, trade_id)
        after = day + timedelta(days=1)
        if by_day and not _closed(by_day) and after <= today:
            by_day[after] = self._of_trade(after, trade_id)
        records = [r for d in sorted(by_day) for r in by_day[d]]
        return review(self.journal.asset, trade_id, records, sorted(by_day), now)

    def _of_trade(self, day: date, trade_id: str) -> list[dict[str, Any]]:
        return [
            r
            for r in self.journal.lines(day)
            if str(r.get("trade")) == trade_id and not r.get("shadow")
        ]


def _opened(by_day: dict[date, list[dict[str, Any]]]) -> bool:
    return any(r.get("event") == TRADE for lines in by_day.values() for r in lines)


def _closed(by_day: dict[date, list[dict[str, Any]]]) -> bool:
    return any(r.get("event") == TRADE_CLOSED for lines in by_day.values() for r in lines)


def review(
    asset: str, trade_id: str, records: list[dict[str, Any]], days: list[date], now: datetime
) -> TradeReview:
    """The review of one trade from its journal lines, oldest first."""
    events: list[TradeEventData] = []
    targets: list[TradeTargetChange] = []
    flow_states: list[FlowStateChange] = []
    fills: list[datetime] = []
    opened: dict[str, Any] | None = None
    closed_at: datetime | None = None
    taken: dict[str, Any] | None = None
    test = False
    for record in records:
        test = test or record.get("mode") == TEST_MODE
        event = record.get("event")
        if event == TRADE and opened is None:
            opened = record
        elif event == TRADE_CLOSED:
            closed_at = _time(record.get("time"))
        elif event == MARK:
            data = trade_event(record)
            if data is not None:
                events.append(data)
        elif event == FLOW_STATE:
            state = _flow_state(record)
            if state is not None:
                flow_states.append(state)
        elif event == EXIT_ORDER:
            change = _exit_order(record)
            if change is not None:
                targets.append(change)
        elif event == TAKEOVER:
            if record.get("action") == TAKEN_OVER and taken is None:
                taken = record
            elif record.get("role") == "target" and record.get("action") in ("move", "cancel"):
                change = _exit_order({**record, "reason": "moved or cancelled by the owner"})
                if change is not None:
                    targets.append(change)
        elif event == FILL:
            at = _time(record.get("fill_time")) or _time(record.get("time"))
            if at is not None:
                fills.append(at)
            if record.get("kind") == "close":
                change = _exit_fill(record, at)
                if change is not None:
                    targets.append(change)
    events.sort(key=lambda e: e.time)
    targets.sort(key=lambda t: t.time)
    flow_states.sort(key=lambda f: f.time)
    if not fills:  # an older journal: the marks' times
        fills = [e.time for e in events if e.kind in ("entry", "exit")]
    side = None
    if opened is not None and opened.get("direction") in ("buy", "sell"):
        side = opened["direction"]
    elif events:
        side = events[0].side
    return TradeReview(
        asset=asset,
        trade_id=trade_id,
        found=bool(records),
        side=side,
        mode="test" if test else "counted",
        rule=_text(opened, "rule"),
        reason=_text(opened, "reason"),
        decided_at=_time(opened.get("decided_at")) if opened else None,
        first_fill=min(fills, default=None),
        last_fill=max(fills, default=None),
        closed_at=closed_at,
        events=events,
        targets=targets,
        days_read=[d.isoformat() for d in days],
        as_of=now,
        flow_states=flow_states,
        taken_over_at=_time(taken.get("time")) if taken else None,
        taken_over_price=_float(taken.get("price")) if taken else None,
        taken_over_reason=_text(taken, "reason"),
    )


def _text(record: dict[str, Any] | None, key: str) -> str | None:
    value = None if record is None else record.get(key)
    return value if isinstance(value, str) else None


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _exit_order(record: dict[str, Any]) -> TradeTargetChange | None:
    action = record.get("action")
    label = record.get("label")
    at = _time(record.get("time"))
    if action not in TARGET_ACTIONS or not isinstance(label, str) or at is None:
        return None  # a market exit (no `action`): its fill is the exit marker
    try:
        step = record.get("step")
        return TradeTargetChange(
            time=at,
            label=label,
            step=step if isinstance(step, int) else None,
            action=_action(action),
            price=_float(record.get("price")),
            amount=_float(record.get("amount")),
            levels=[str(level) for level in record.get("levels") or []],
            reason=_text(record, "reason"),
        )
    except (TypeError, ValueError):
        log.warning("skipped an exit order line it cannot read")
        return None


def _exit_fill(record: dict[str, Any], at: datetime | None) -> TradeTargetChange | None:
    label = record.get("label")
    if not isinstance(label, str) or at is None:
        return None
    try:
        return TradeTargetChange(
            time=at,
            label=label,
            step=None,
            action="fill",
            price=_float(record.get("price")),
            amount=_float(record.get("amount")),
            levels=[],
            reason=None,
        )
    except (TypeError, ValueError):
        log.warning("skipped a fill line it cannot read")
        return None


FLOW_STATES: dict[str, FlowStateName] = {
    "for": "for", "neutral": "neutral", "turning": "turning", "against": "against",
}  # fmt: skip


def _flow_state(record: dict[str, Any]) -> FlowStateChange | None:
    """A `flow state` line (#325) as the review's change; None for a line it cannot read."""
    at = _time(record.get("time"))
    state = FLOW_STATES.get(str(record.get("state")))
    direction = record.get("direction")
    if at is None or state is None or direction not in ("buy", "sell"):
        log.warning("skipped a flow state line it cannot read")
        return None
    try:
        return FlowStateChange(
            time=at,
            at=_time(record.get("at")),
            direction="buy" if direction == "buy" else "sell",
            state=state,
            previous=FLOW_STATES.get(str(record.get("previous"))),
            score=_float(record.get("score")),
            evidence=[str(e) for e in record.get("evidence") or []],
            target=_float(record.get("target")),
            stop=_float(record.get("stop")),
            reward_pts=_float(record.get("reward_pts")),
            risk_pts=_float(record.get("risk_pts")),
            rr=_float(record.get("rr")),
        )
    except (TypeError, ValueError):
        log.warning("skipped a flow state line it cannot read")
        return None


def _action(action: str) -> TradeTargetAction:
    if action == "place":
        return "place"
    if action == "move":
        return "move"
    if action == "cancel":
        return "cancel"
    return "skip"
