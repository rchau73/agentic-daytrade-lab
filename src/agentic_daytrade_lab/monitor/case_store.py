"""The cases journal (#203): the candles the owner tagged "I'd take this", one JSON file.

    <cases dir>/cases.json   {"version": 1, "cases": [CaseData, ...]}

The folder is `ADL_CASES_DIR` when set (in the stack: the `cases` volume, writable by the
monitor only, read only by the analyst, never mounted by the bot), else `<root>/cases`. Every
write replaces the whole file atomically (`data.atomic`: a temporary file, then a rename), so the
analyst reading it at night sees the old journal or the new, never half. One lock serialises the
monitor's own writes (its routes run in threads).

A case is checked here (`problems`) before anything is written: the side's order of the prices
(long: stop < entry < target), finite positive prices, a candle on its timeframe's boundary and
not in the future, a note of at most 500 characters. The journal never leaves this machine, and
nothing here imports the bot: a case never changes it (`tests/test_cases.py`).
"""

import json
import math
import os
import secrets
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.monitor.schema import (
    CASE_NOTE_MAX,
    CaseData,
    CaseField,
    CaseInput,
    CaseProblem,
    Timeframe,
)

CASES_DIR_ENV = "ADL_CASES_DIR"
FILE_NAME = "cases.json"
VERSION = 1
MAX_CASES = 2000
"""A bound on the journal's size: more is refused, never silently dropped."""
STEP: dict[Timeframe, int] = {"30s": 30, "5m": 300, "15m": 900, "1h": 3600}


def cases_dir(root: Path) -> Path:
    """`ADL_CASES_DIR` when set (the stack's `cases` volume), else `<root>/cases`."""
    configured = os.environ.get(CASES_DIR_ENV)
    return Path(configured) if configured else root / "cases"


def moment(case: CaseData | CaseInput) -> datetime:
    """When the case is about: the close of its candle (the candle's start + its timeframe)."""
    return case.candle.astimezone(UTC) + timedelta(seconds=STEP[case.tf])


def problems(case: CaseInput, now: datetime) -> list[CaseProblem]:
    """Why the case is refused; empty when it can be saved."""
    out: list[CaseProblem] = []
    candle = case.candle if case.candle.tzinfo else case.candle.replace(tzinfo=UTC)
    if int(candle.timestamp()) % STEP[case.tf] or candle.microsecond:
        out.append(CaseProblem(field="candle", message=f"not the start of a {case.tf} candle"))
    if candle > now:
        out.append(CaseProblem(field="candle", message="a candle in the future"))
    prices: dict[CaseField, float | None] = {
        "entry": case.entry,
        "stop": case.stop,
        "target": case.target,
    }
    for name, value in prices.items():
        if value is not None and not (math.isfinite(value) and value > 0):
            out.append(CaseProblem(field=name, message="a price above 0"))
    if out:
        return out
    entry, stop, target = case.entry, case.stop, case.target
    long = case.side == "long"
    if entry is not None and stop is not None and (stop >= entry if long else stop <= entry):
        where = "below" if long else "above"
        out.append(CaseProblem(field="stop", message=f"a {case.side}'s stop is {where} its entry"))
    if entry is not None and target is not None and (target <= entry if long else target >= entry):
        where = "above" if long else "below"
        out.append(
            CaseProblem(field="target", message=f"a {case.side}'s target is {where} its entry")
        )
    if (
        entry is None
        and stop is not None
        and target is not None
        and (stop >= target if long else stop <= target)
    ):
        out.append(CaseProblem(field="target", message="the target is on the stop's side"))
    if len(case.note) > CASE_NOTE_MAX:
        out.append(CaseProblem(field="note", message=f"at most {CASE_NOTE_MAX} characters"))
    return out


class CaseStore:
    """Reads and writes `cases.json` in `directory`. The analyst only reads (`read`)."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self.directory / FILE_NAME

    def writable(self) -> bool:
        """The folder exists (or can be made) and can be written: false on a read-only mount."""
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False
        return os.access(self.directory, os.W_OK)

    def read(self) -> list[CaseData]:
        """Every case, the newest candle first; none when there is no journal yet.

        Raises `ValueError` when the file is there but is not a journal."""
        if not self.path.is_file():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            cases = [CaseData.model_validate(c) for c in raw["cases"]]
        except (OSError, KeyError, TypeError, ValueError, ValidationError) as error:
            raise ValueError(f"{self.path.name} is not a cases journal: {error}") from error
        return sorted(cases, key=lambda c: (c.candle, c.created_at), reverse=True)

    def add(self, case: CaseInput, now: datetime) -> CaseData:
        with self._lock:
            cases = self.read()
            if len(cases) >= MAX_CASES:
                raise ValueError(f"the journal holds {MAX_CASES} cases: delete some first")
            saved = _saved(case, _new_id(now, {c.id for c in cases}), now, now)
            self._write([saved, *cases])
            return saved

    def update(self, case_id: str, case: CaseInput, now: datetime) -> CaseData | None:
        """The case changed, or None when there is no case with that id."""
        with self._lock:
            cases = self.read()
            old = next((c for c in cases if c.id == case_id), None)
            if old is None:
                return None
            new = _saved(case, old.id, old.created_at, now)
            self._write([new if c.id == case_id else c for c in cases])
            return new

    def delete(self, case_id: str) -> bool:
        """True when a case was removed."""
        with self._lock:
            cases = self.read()
            kept = [c for c in cases if c.id != case_id]
            if len(kept) == len(cases):
                return False
            self._write(kept)
            return True

    def _write(self, cases: list[CaseData]) -> None:
        body = {"version": VERSION, "cases": [c.model_dump(mode="json") for c in cases]}
        write_text(self.path, json.dumps(body, indent=1, ensure_ascii=False) + "\n")


def _saved(case: CaseInput, case_id: str, created: datetime, updated: datetime) -> CaseData:
    candle = case.candle if case.candle.tzinfo else case.candle.replace(tzinfo=UTC)
    return CaseData(
        id=case_id,
        tf=case.tf,
        candle=candle.astimezone(UTC),
        side=case.side,
        entry=case.entry,
        stop=case.stop,
        target=case.target,
        note=case.note.strip(),
        created_at=created,
        updated_at=updated,
    )


def _new_id(now: datetime, taken: set[str]) -> str:
    """`c-20261220-030830-a1b2`: the save time and a random suffix (never reused)."""
    while True:
        found = f"c-{now.astimezone(UTC):%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        if found not in taken:
            return found
