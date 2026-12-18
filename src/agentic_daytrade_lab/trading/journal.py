"""The trade journal: one JSON line per 5-minute close, "nothing" included (PRD E4 §2, #21), one
per entry event: every slice, refusal and stop change (E4 §3-§4, #107), and one per exit step and
stop move (E4 §4-§6, #108).

The lines themselves are `playbook.journal_line`, `entries.journal_line` and
`exits.journal_lines`, pure. This module only writes them, so the decisions stay free of I/O and
the same code runs in backtest and paper (E2).
"""

from pathlib import Path

from agentic_daytrade_lab.trading.exits import ExitDecision, journal_lines
from agentic_daytrade_lab.trading.playbook import Decision, journal_line


def append(path: Path, decision: Decision) -> None:
    """Add the decision as one line at the end of the journal file, creating it if needed."""
    append_line(path, journal_line(decision))


def append_line(path: Path, line: str) -> None:
    """Add one already-built JSON line at the end of the journal file, creating it if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as journal:
        journal.write(line + "\n")


def append_exits(path: Path, decision: ExitDecision, asset: str | None = None) -> None:
    """Add the decision's exit steps and stop moves, one line each (nothing when it has none)."""
    lines = journal_lines(decision, asset)
    if not lines:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as journal:
        journal.writelines(line + "\n" for line in lines)
