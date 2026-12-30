"""`GET /api/shadow?date=YYYY-MM-DD` (#178): the shadow signals and trades of a day.

Two setups (#204): the defended levels and the sweep reclaim; each signal and trade says which
(`setup`, read from the line, its state or its pending, a defended level's when none says). The
pullback slices in shadow mode (#222, `trading/pullback.py`) are shown as trades too, `setup`
"pullback slice": a hypothetical slice added to the live trade (`shadow pullback slice` lines
with `status` entry or update, then its `shadow pullback exit`); their signals are journalled
but not listed here. The flow exits on the live trade (#248, `shadow/flow_exits_live.py`) are a
trade too, `setup` "flow exit": the live trade's slices followed in shadow, the trailed last
target's steps as updates, and its exits (`trailed target`, `reversal exit`, `stop`, `live exit`).
The range edge as the first target of a continuation pullback (PRD v3.43,
`shadow/first_exit_edge_live.py`) is a trade too, `setup` "edge first exit": the live trade's
exits copied with the first one at the entry range's far edge, with its first exit beside the
live one, when it filled and when its stops reached break-even.
The direction shadows (PRD v3.48, `shadow/direction_live.py`) are trades too, `setup` "sigma
defence" and "phase A": each its own trade on today's rules, simulated, with its gamma regime,
sigma band and phase; and their `shadow decision` lines are the day's `decisions`, each beside
the live decision at the same close (what it decided, why, and the trade it opened).

Read only from the bot's journal: the `shadow signal`, `shadow entry`, `shadow update` and
`shadow exit` lines `shadow/runner.py` writes (`shadow: true`). The figures are the runner's, as
journaled (ADR 0008: no trading arithmetic in the browser). The day before is read too, so a
shadow trade entered before 00:00 UTC shows whole on the day it ends.

The day also carries two of the detector's active settings (#182: the DOM's Shadow lane), read
from the same settings file the runner reads: the touch tolerance and the delta turn's seconds.
"""

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agentic_daytrade_lab.bot.journal import BotJournal, parse_time
from agentic_daytrade_lab.monitor.schema import (
    ShadowDay,
    ShadowDecisionData,
    ShadowExitData,
    ShadowSetup,
    ShadowSign,
    ShadowSignalData,
    ShadowSweep,
    ShadowTradeData,
)
from agentic_daytrade_lab.shadow.direction import PHASE_A, SIGMA_DEFENCE
from agentic_daytrade_lab.shadow.direction_live import DECISION
from agentic_daytrade_lab.shadow.first_exit_edge import SETUP as EDGE_FIRST_EXIT
from agentic_daytrade_lab.shadow.flow_exits import SETUP as FLOW_EXIT
from agentic_daytrade_lab.shadow.runner import (
    ENTRY,
    EXIT,
    SIGNAL,
    SWEEP,
    UPDATE,
    setup_of,
    shadow_lines,
)
from agentic_daytrade_lab.shadow.settings import DEFAULT_SETTINGS, DefendedSettings, active
from agentic_daytrade_lab.trading import pullback

log = logging.getLogger(__name__)

ENDED = ("expired", "invalidated")


class ShadowReader:
    def __init__(self, root: Path, asset: str) -> None:
        self.journal = BotJournal(root, asset)
        self.asset = asset
        self.root = root

    def day(self, day: date, now: datetime) -> ShadowDay:
        records = [
            (d, r)
            for d in (day - timedelta(days=1), day)
            for r in [*shadow_lines(self.journal, d), *pullback_lines(self.journal, d)]
        ]
        records.sort(key=lambda dr: (dr[0], str(dr[1].get("time", ""))))
        signals: dict[str, ShadowSignalData] = {}
        trades: dict[str, dict[str, Any]] = {}
        for on, record in records:
            try:
                _read(on, day, record, signals, trades)
            except (KeyError, TypeError, ValueError, ValidationError) as error:
                log.warning("shadow: skipped a line it cannot read (%s)", error)
        shown = [
            t["data"]
            for t in trades.values()
            if t["data"] is not None and (t["entry_day"] == day or day in t["days"])
        ]
        decisions = []
        for record in self.journal.lines(day):
            if record.get("shadow") is not True or record.get("event") != DECISION:
                continue
            try:
                decisions.append(decision_of(record))
            except (KeyError, TypeError, ValueError, ValidationError) as error:
                log.warning("shadow: skipped a decision line it cannot read (%s)", error)
        return ShadowDay(
            asset=self.asset,
            day=day.isoformat(),
            journal_found=self.journal.directory().is_dir(),
            signals=sorted(signals.values(), key=lambda s: s.time),
            trades=sorted(shown, key=lambda t: t.entry_time),
            as_of=now,
            decisions=sorted(decisions, key=lambda d: (d.time, d.setup)),
            **settings_fields(active(self.root).settings),
        )


def decision_of(record: dict[str, Any]) -> ShadowDecisionData:
    """A `shadow decision` line (PRD v3.48) as the page shows it, beside the live decision."""
    live = record.get("live") or {}
    setup = str(record["setup"])
    if setup not in (SIGMA_DEFENCE, PHASE_A):
        raise ValueError(f"not a direction shadow: {setup}")
    return ShadowDecisionData(
        time=parse_time(record["decision_time"]),
        setup=_setup(record),
        side=record.get("side"),
        verdict=record["verdict"],
        reason=str(record["reason"]),
        opens=record.get("opens"),
        live_action=str(live["action"]),
        live_rule=live.get("rule"),
        live_reason=str(live.get("reason") or ""),
        live_trade=live.get("trade"),
        live_blocked=live.get("blocked"),
        regime=record.get("regime"),
        sigma_level=record.get("sigma_level"),
        sigma_widths=record.get("sigma_widths"),
        sigma_bp=record.get("sigma_bp"),
        sigma_band=record.get("sigma_band"),
        sigma_missing=record.get("sigma_missing"),
        wyckoff_phase=record.get("wyckoff_phase"),
        wyckoff_event=record.get("wyckoff_event"),
    )


PULLBACK_AS = {"entry": ENTRY, "update": UPDATE}


def pullback_lines(journal: BotJournal, day: date) -> list[dict[str, Any]]:
    """The day's shadow pullback slices (#222) as the trade lines `_read` takes: the slice's
    hypothetical fill as an entry, its stop move as an update, its exit as an exit."""
    out = []
    for record in journal.lines(day):
        if record.get("shadow") is not True:
            continue
        event = record.get("event")
        if event == pullback.SLICE_EVENT and record.get("status") in PULLBACK_AS:
            out.append({**record, "event": PULLBACK_AS[str(record["status"])]})
        elif event == pullback.EXIT_EVENT:
            out.append({**record, "event": EXIT})
    return out


def settings_fields(settings: DefendedSettings = DEFAULT_SETTINGS) -> dict[str, Any]:
    """The detector's settings the DOM's Shadow lane needs (#182): the tolerance of a level and
    the seconds a delta turn is read in; and the volume ratio an absorption needs (#201: the
    legend states it)."""
    return {
        "touch_pct": settings.touch_pct,
        "delta_turn_seconds": settings.delta_turn_seconds,
        "absorption_volume_ratio": settings.absorption_volume_ratio,
    }


def _read(
    on: date,
    day: date,
    record: dict[str, Any],
    signals: dict[str, ShadowSignalData],
    trades: dict[str, dict[str, Any]],
) -> None:
    event, key = record["event"], str(record["id"])
    if event == SIGNAL:
        if record.get("status") in ENDED:
            if key in signals:
                signals[key] = signals[key].model_copy(
                    update={"status": record["status"], "why": record.get("why")}
                )
            return
        if on != day:
            return
        rejection = record["rejection"]
        setup = _setup(record)
        signals[key] = ShadowSignalData(
            id=key,
            time=parse_time(record["time"]),
            status=record["status"],
            why=record.get("why"),
            setup=setup,
            sweep=_sweep(record.get("sweep")) if setup == SWEEP else None,
            side=record["side"],
            kind=record["kind"],
            level=float(record["level"]),
            level_names=list(record.get("level_names") or []),
            tests=int(record["tests"]),
            test_times=[parse_time(t) for t in record.get("test_times") or []],
            extreme=float(record["extreme"]),
            score=float(record["score"]),
            reason=str(record["reason"]),
            signs=[ShadowSign(**s) for s in record.get("signs") or []],
            rejection_start=parse_time(rejection["start"]),
            rejection_high=float(rejection["high"]),
            rejection_low=float(rejection["low"]),
            trigger=record.get("trigger"),
            stop=record.get("stop"),
            target=record.get("target"),
            inside_wall_range=bool(record.get("inside_wall_range")),
            against_gamma=bool(record.get("against_gamma")),
            regime=record.get("regime"),
        )
        return
    if event == ENTRY:
        if key in signals:
            signals[key] = signals[key].model_copy(update={"status": "entered"})
        trades[key] = {"entry_day": on, "days": {on}, "exits": [], "data": None}
    entry = trades.get(key)
    if entry is None or event not in (ENTRY, UPDATE, EXIT):
        return
    entry["days"].add(on)
    if event == EXIT:
        entry["exits"].append(
            ShadowExitData(
                time=parse_time(record["time"]),
                label=record["label"],
                price=float(record["price"]),
                fraction=float(record["fraction"]),
                r=float(record["r"]),
                note=record.get("note"),
            )
        )
    state = record["state"]
    final = event == EXIT and bool(record.get("final"))
    entry["data"] = ShadowTradeData(
        id=key,
        setup=_setup({"state": state}),
        side=state["side"],
        status="closed" if final else "open",
        signal_time=parse_time(state["signal_time"]),
        entry_time=parse_time(state["entry_time"]),
        entry=float(state["entry"]),
        stop=float(state["stop"]),
        initial_stop=float(state["initial_stop"]),
        risk=float(state["risk"]),
        amount_usd=float(state["amount_usd"]),
        size_note=str(state["size_note"]),
        score=float(state["score"]),
        target=state.get("target"),
        runner=bool(state.get("runner")),
        exits=list(entry["exits"]),
        result_r=record.get("result_r") if final else None,
        result_btc=record.get("result_btc") if final else None,
        fees_btc=record.get("fees_btc") if final else None,
        live_trade=record.get("live_trade"),
        first_exit=state.get("first_exit"),
        first_exit_levels=state.get("first_exit_levels"),
        live_first_exit=state.get("live_first_exit"),
        first_exit_at=_time_or_none(state.get("first_exit_at")),
        first_exit_fill=state.get("first_exit_fill"),
        break_even_at=_time_or_none(state.get("break_even_at")),
        regime=state.get("regime"),
        sigma_level=state.get("sigma_level"),
        sigma_band=state.get("sigma_band"),
        wyckoff_phase=state.get("wyckoff_phase"),
        decision_reason=state.get("decision_reason"),
    )


def _time_or_none(raw: Any) -> datetime | None:
    return None if raw is None else parse_time(raw)


def _sweep(raw: Any) -> ShadowSweep | None:
    if not isinstance(raw, dict):
        return None
    candle = raw["candle"]
    return ShadowSweep(
        types=list(raw.get("types") or []),
        sweep_start=parse_time(candle["start"]),
        sweep_high=float(candle["high"]),
        sweep_low=float(candle["low"]),
        after=int(raw["after"]),
        beyond_bp=float(raw["beyond_bp"]),
        close_fraction=float(raw["close_fraction"]),
        ours=float(raw["ours"]),
        theirs=float(raw["theirs"]),
        flow=raw["flow"],
        day_pct=raw.get("day_pct"),
        day_sigma=raw.get("day_sigma"),
        beyond_one_sigma=raw.get("beyond_one_sigma"),
    )


def _setup(record: dict[str, Any]) -> ShadowSetup:
    setup = setup_of(record)
    if setup == pullback.SETUP:
        return "pullback slice"
    if setup == FLOW_EXIT:
        return "flow exit"
    if setup == EDGE_FIRST_EXIT:
        return "edge first exit"
    if setup == SIGMA_DEFENCE:
        return "sigma defence"
    if setup == PHASE_A:
        return "phase A"
    return "sweep reclaim" if setup == SWEEP else "defended level"
