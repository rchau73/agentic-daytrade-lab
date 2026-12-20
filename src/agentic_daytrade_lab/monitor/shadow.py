"""`GET /api/shadow?date=YYYY-MM-DD` (#178): the shadow signals and trades of a day.

Two setups (#204): the defended levels and the sweep reclaim; each signal and trade says which
(`setup`, read from the line, its state or its pending, a defended level's when none says).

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
    ShadowExitData,
    ShadowSetup,
    ShadowSign,
    ShadowSignalData,
    ShadowSweep,
    ShadowTradeData,
)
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

log = logging.getLogger(__name__)

ENDED = ("expired", "invalidated")


class ShadowReader:
    def __init__(self, root: Path, asset: str) -> None:
        self.journal = BotJournal(root, asset)
        self.asset = asset
        self.root = root

    def day(self, day: date, now: datetime) -> ShadowDay:
        records = [
            (d, r) for d in (day - timedelta(days=1), day) for r in shadow_lines(self.journal, d)
        ]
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
        return ShadowDay(
            asset=self.asset,
            day=day.isoformat(),
            journal_found=self.journal.directory().is_dir(),
            signals=sorted(signals.values(), key=lambda s: s.time),
            trades=sorted(shown, key=lambda t: t.entry_time),
            as_of=now,
            **settings_fields(active(self.root).settings),
        )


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
    )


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
    return "sweep reclaim" if setup_of(record) == SWEEP else "defended level"
