"""The decision journal: one JSON line per 5-minute close, "nothing" included (PRD E4 §2, #21).

The line itself is `playbook.journal_line`, pure. This module only writes it, so the decision
stays free of I/O and the same code runs in backtest and paper (E2).
"""

from pathlib import Path

from agentic_daytrade_lab.trading.playbook import Decision, journal_line


def append(path: Path, decision: Decision) -> None:
    """Add the decision as one line at the end of the journal file, creating it if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as journal:
        journal.write(journal_line(decision) + "\n")
