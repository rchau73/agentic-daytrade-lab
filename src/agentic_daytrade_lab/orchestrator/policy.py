"""The policy gate: decisions a model must not make, found without a model.

A merge conflict that sets a trading parameter (a stop multiple, a delta, a limit…) to two
different values is a trading-rule decision, whatever the model's confidence (ADR 0006).
Pure functions, so they are tested exhaustively and cost nothing to run.
"""

import re

# Names that hold trading or risk policy. Matched anywhere in an identifier or YAML key.
POLICY_NAME = re.compile(
    r"stop|delta|dte|margin|limit|threshold|multiple|leverage|size|lots|premium|"
    r"take_profit|cooldown|risk|slot",
    re.IGNORECASE,
)
_ASSIGNMENT = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*[:=]\s*(.+?)\s*$")
_OURS, _SPLIT, _THEIRS = "<<<<<<<", "=======", ">>>>>>>"


def conflict_hunks(text: str) -> list[tuple[list[str], list[str]]]:
    """The (ours, theirs) line lists of every git conflict hunk in `text`."""
    hunks: list[tuple[list[str], list[str]]] = []
    ours: list[str] = []
    theirs: list[str] = []
    side = None
    for line in text.splitlines():
        if line.startswith(_OURS):
            ours, theirs, side = [], [], "ours"
        elif line.startswith(_SPLIT) and side == "ours":
            side = "theirs"
        elif line.startswith(_THEIRS) and side == "theirs":
            hunks.append((ours, theirs))
            side = None
        elif side == "ours":
            ours.append(line)
        elif side == "theirs":
            theirs.append(line)
    return hunks


def _assignments(lines: list[str]) -> dict[str, str]:
    return {m.group(1): m.group(2) for line in lines if (m := _ASSIGNMENT.match(line))}


def policy_hits(text: str) -> list[str]:
    """Each policy parameter a conflict's two sides set differently: `name: ours vs theirs`."""
    hits: list[str] = []
    for ours, theirs in conflict_hunks(text):
        a, b = _assignments(ours), _assignments(theirs)
        for name in sorted(a.keys() | b.keys()):
            if POLICY_NAME.search(name) and a.get(name) != b.get(name):
                hits.append(f"{name}: {a.get(name, '(absent)')} vs {b.get(name, '(absent)')}")
    return hits
