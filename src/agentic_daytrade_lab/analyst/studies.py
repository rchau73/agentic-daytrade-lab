"""The studies' and harness runs' results, read from their JSON summaries (#180).

A study writes its report as `docs/research/<name>.md` for people and, for the analyst, a small
summary next to it, `docs/research/<name>.json`:

    {
      "study": "defended-levels",
      "title": "Defended levels: does a defended price hold?",
      "status": "too few cases",
      "updated": "2026-12-21",
      "doc": "docs/research/defended-levels.md",
      "summary": "One sentence: what the study says today.",
      "findings": [
        {"name": "hold rate, 2 tests + absorption", "value": 0.62, "unit": "rate", "n": 41,
         "low": 0.47, "high": 0.75, "note": "95 % Wilson interval"}
      ]
    }

`study`, `title` and `status` are required; the rest may be left out or null. `status` is the
study's own word ("too few cases", "inconclusive", "supported", "rejected"...). A finding's
`value` is a number (a rate as a fraction, R, BTC, a count...), `unit` says which, `n` the cases
behind it, `low`/`high` its interval. A file that does not parse, or lacks a required field, is
skipped and named in the report's `missing`; a study with no JSON summary is not read (its
Markdown is for people).
"""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agentic_daytrade_lab.monitor.schema import AnalystFinding, AnalystStudy


def read_studies(directory: Path) -> tuple[list[AnalystStudy], list[str]]:
    """The summaries in `directory` (sorted by name), and what could not be read."""
    if not directory.is_dir():
        return [], [f"no studies folder at {directory}"]
    studies: list[AnalystStudy] = []
    missing: list[str] = []
    for path in sorted(directory.glob("*.json")):
        try:
            studies.append(_study(json.loads(path.read_text(encoding="utf-8")), path))
        except (OSError, ValueError, TypeError, KeyError, ValidationError) as error:
            missing.append(f"study {path.name} skipped: {type(error).__name__}")
    return studies, missing


def _study(raw: Any, path: Path) -> AnalystStudy:
    if not isinstance(raw, dict):
        raise TypeError("not an object")
    findings = [
        AnalystFinding(
            name=str(f["name"]),
            value=_number(f.get("value")),
            unit=_text(f.get("unit")),
            n=None if f.get("n") is None else int(f["n"]),
            low=_number(f.get("low")),
            high=_number(f.get("high")),
            note=_text(f.get("note")),
        )
        for f in raw.get("findings") or []
    ]
    return AnalystStudy(
        study=str(raw["study"]),
        title=str(raw["title"]),
        status=str(raw["status"]),
        updated=_text(raw.get("updated")),
        doc=_text(raw.get("doc")) or f"docs/research/{path.stem}.md",
        summary=_text(raw.get("summary")),
        findings=findings,
    )


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("a finding's value is not a number")
    return float(value)


def _text(value: Any) -> str | None:
    return None if value is None else str(value)
