"""The owner's flow labels as a table (#326): the reference the flow state is judged against.

    adl-research flow-labels --labels-dir <copy of the cases volume>/flow-labels \
        [--asset BTC] [--trade 5994544] [--from 2026-12-27 --to 2026-12-27]

The monitor writes them (`monitor/flow_labels.py`): one JSON line per label, one file per UTC day
of its `t`, in `<labels dir>/<ASSET>/<YYYY-MM-DD>.jsonl`. This reads those files (only the days
asked, when asked), read only, into a pyarrow table, one row per label, oldest `t` first. A line
that is not a label is skipped and logged, never guessed at.
"""

import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
from pydantic import ValidationError

from agentic_daytrade_lab.monitor.schema import FlowLabel

log = logging.getLogger(__name__)

BRT = timezone(timedelta(hours=-3), "BRT")
SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("trade", pa.string()),
        ("direction", pa.string()),
        ("t", pa.timestamp("ms", tz="UTC")),
        ("label", pa.string()),
        ("note", pa.string()),
        ("created_at", pa.timestamp("ms", tz="UTC")),
        ("updated_at", pa.timestamp("ms", tz="UTC")),
    ]
)


def day_files(folder: Path, first: date | None = None, last: date | None = None) -> list[Path]:
    """The asset's day files, oldest first, within [first, last] when given."""
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.jsonl")):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue  # not a day file
        if (first is None or day >= first) and (last is None or day <= last):
            out.append(path)
    return out


def read_labels(
    labels_dir: Path,
    asset: str = "BTC",
    *,
    trade: str | None = None,
    first: date | None = None,
    last: date | None = None,
) -> list[FlowLabel]:
    """The labels of those days (every day when none is given), oldest `t` first."""
    out: list[FlowLabel] = []
    for path in day_files(labels_dir / asset, first, last):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                label = FlowLabel.model_validate_json(line)
            except ValidationError:
                log.warning("%s line %d is not a flow label: skipped", path.name, number)
                continue
            if trade is None or label.trade == trade:
                out.append(label)
    return sorted(out, key=lambda x: (x.t, x.created_at))


def table(labels: list[FlowLabel]) -> pa.Table:
    """One row per label; times stay UTC."""
    columns: dict[str, list[object]] = {name: [] for name in SCHEMA.names}
    for label in labels:
        for name in SCHEMA.names:
            columns[name].append(getattr(label, name))
    return pa.table(columns, schema=SCHEMA)


def text(labels: list[FlowLabel]) -> str:
    """The labels for the owner, times in BRT."""
    if not labels:
        return "no flow labels"
    lines = [f"{len(labels)} flow labels (times BRT)"]
    for x in labels:
        note = f"  “{x.note}”" if x.note else ""
        lines.append(f"{_brt(x.t)}  trade {x.trade} {x.direction:<4}  {x.label:<18}  {x.id}{note}")
    return "\n".join(lines)


def _brt(time: datetime) -> str:
    return time.astimezone(BRT).strftime("%d/%m %H:%M:%S")
