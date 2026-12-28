"""The owner's flow labels as a table (#326): the reference the flow state is judged against.

    adl-research flow-labels --labels-dir <copy of the cases volume>/flow-labels \
        [--asset BTC] [--trade 5994544] [--from 2026-12-27 --to 2026-12-27]

The monitor writes them (`monitor/flow_labels.py`): one JSON line per label, one file per UTC day
of its `t`, in `<labels dir>/<ASSET>/<YYYY-MM-DD>.jsonl`. This reads those files (only the days
asked, when asked), read only, into a pyarrow table, one row per label, oldest `t` first. A line
that is not a label is skipped and logged, never guessed at.

#371 adds the stamp bar's columns: `source` (review, live, ask), `judged` (live, hindsight),
`stale`, `case` (the ★ case an "I'd enter" stamp saved), the print it was retargeted to
(`anchor_*`) and what the screen showed (`snapshot_*`, null when the page did not have it, never
0). `session` is derived from `t` (Asia, Europe, US, late US), not stored. A trade's review keeps
its trade and direction; a flat stamp has neither (null).

The snapshot's columns, for the owner's breakout hypothesis ("the big players' T&T and the flow
tape agreeing, with the DOM running like crazy, sign a breakout and its direction"):

    snapshot_price                     the last traded price
    snapshot_flow_age_s                the flow feed's age (C10: <= 1.5 s; `stale` above)
    snapshot_aggression_{buy,sell}_btc the Flow card's decayed meter, both tapes together
    snapshot_gate_min_ratio, _gate_side the entries' gate (read only) and the side that met it
    snapshot_big_{min,buy,sell,net}_btc   the big players' tape, last 5 min, orders >= min
    snapshot_flow_tape_{min,max}_btc   the flow tape's band (min <= size < max)
    snapshot_flow_tape_{buy,sell,net}_btc the flow tape, last 5 min, orders in the band
    snapshot_dom_{bid,ask}_btc, _dom_imbalance  the top 10 levels each side
    snapshot_dom_{added,pulled}_per_s  levels added / pulled in the top 10, per s, last 5 s
    snapshot_spread                    best ask - best bid

The tapes are not decayed and count each aggressive order once (fills of one millisecond and
side joined), block trades left out, as the page shows them.
"""

import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
from pydantic import ValidationError

from agentic_daytrade_lab.monitor.flow_labels import session_of
from agentic_daytrade_lab.monitor.schema import FlowLabel, FlowLabelAnchor, FlowLabelSnapshot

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
        ("source", pa.string()),
        ("judged", pa.string()),
        ("stale", pa.bool_()),
        ("case", pa.string()),
        ("session", pa.string()),
        ("anchor_time", pa.timestamp("ms", tz="UTC")),
        ("anchor_price", pa.float64()),
        ("anchor_amount_btc", pa.float64()),
        ("anchor_side", pa.string()),
        *[
            (f"snapshot_{name}", pa.string() if name == "gate_side" else pa.float64())
            for name in FlowLabelSnapshot.model_fields
        ],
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


def row(label: FlowLabel) -> dict[str, object]:
    """One label's columns: the anchor and the snapshot flattened, the session derived."""
    out: dict[str, object] = {
        name: getattr(label, name) for name in FlowLabel.model_fields if name in SCHEMA.names
    }
    out["session"] = session_of(label.t)
    anchor = label.anchor
    for name in FlowLabelAnchor.model_fields:
        out[f"anchor_{name}"] = getattr(anchor, name) if anchor is not None else None
    snapshot = label.snapshot
    for name in FlowLabelSnapshot.model_fields:
        out[f"snapshot_{name}"] = getattr(snapshot, name) if snapshot is not None else None
    return out


def table(labels: list[FlowLabel]) -> pa.Table:
    """One row per label; times stay UTC."""
    columns: dict[str, list[object]] = {name: [] for name in SCHEMA.names}
    for label in labels:
        values = row(label)
        for name in SCHEMA.names:
            columns[name].append(values[name])
    return pa.table(columns, schema=SCHEMA)


def text(labels: list[FlowLabel]) -> str:
    """The labels for the owner, times in BRT."""
    if not labels:
        return "no flow labels"
    lines = [f"{len(labels)} flow labels (times BRT)"]
    for x in labels:
        note = f"  “{x.note}”" if x.note else ""
        who = f"trade {x.trade} {x.direction:<4}" if x.trade else f"{x.source:<15}"
        stale = " stale" if x.stale else ""
        lines.append(f"{_brt(x.t)}  {who}  {x.label:<18}  {x.id}{stale}{note}")
    return "\n".join(lines)


def _brt(time: datetime) -> str:
    return time.astimezone(BRT).strftime("%d/%m %H:%M:%S")
