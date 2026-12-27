"""The owner's flow labels (#326): moments of a trade's playback, labelled by eye.

    GET    /api/flow-labels?trade=&from=&to=   the trade's labels in that window (`FlowLabelList`)
    POST   /api/flow-labels                    save one (`FlowLabelInput`; with `id`: change it)
    DELETE /api/flow-labels/{id}               remove one; 404 when there is none

They are the reference the bot's flow state is trained on and judged against (#325), read by
`research/flow_labels.py`. The monitor writes them; the bot never reads them, and nothing here
places, moves or cancels an order.

**Storage.** One JSON line per label, one file per UTC day of the label's `t`:

    <labels dir>/<ASSET>/<YYYY-MM-DD>.jsonl

The folder is `ADL_FLOW_LABELS_DIR` when set, else `flow-labels/` in the cases folder
(`ADL_CASES_DIR`: in the stack the `cases` volume, the monitor's writable mount for the owner's
own notes). Each write rewrites that one day's file atomically (`data.atomic.write_text`), under
one lock (the routes run in threads). A label's id starts with its day, so an edit or a delete
reads one file; a GET reads only the days of the window asked, at most `FLOW_LABEL_DAYS`.

**Security.** The writes pass the manual desk's guard (`manual.GUARDED`: the loopback Origin and
the page's session token, `X-ADL-Token`), the same middleware, so `create_app` refuses these
routes without the manual desk. The body is validated (`FlowLabelInput`: digits for the trade, a
known label, a note of at most 200 characters, no other key); an id is a pattern, never a path.
"""

import json
import logging
import os
import re
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, Query, Response
from pydantic import ValidationError

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.monitor.case_store import cases_dir
from agentic_daytrade_lab.monitor.schema import (
    FLOW_LABEL_ID,
    FlowLabel,
    FlowLabelInput,
    FlowLabelList,
)
from agentic_daytrade_lab.monitor.trade_review import REVIEW_DAYS_BACK, valid_trade_id

log = logging.getLogger(__name__)

Clock = Callable[[], datetime]
FLOW_LABELS_DIR_ENV = "ADL_FLOW_LABELS_DIR"
FLOW_LABEL_DAYS = REVIEW_DAYS_BACK + 2
"""The most day files a GET reads: the trade review's window spans at most these days."""
MAX_PER_DAY = 1000
"""A bound on a day file: more is refused (409), never silently dropped."""
FUTURE_SLACK = timedelta(minutes=1)
"""A label's `t` is a moment of a past trade: later than now by more than this is refused."""
ROUTE = "/api/flow-labels"
LABEL_ID = re.compile(FLOW_LABEL_ID)


def flow_labels_dir(root: Path) -> Path:
    """`ADL_FLOW_LABELS_DIR` when set, else `flow-labels/` in the cases folder."""
    configured = os.environ.get(FLOW_LABELS_DIR_ENV)
    return Path(configured) if configured else cases_dir(root) / "flow-labels"


def day_of_id(label_id: str) -> date | None:
    """The UTC day an id names, or None when it is not a label's id."""
    if LABEL_ID.fullmatch(label_id) is None:
        return None
    try:
        return datetime.strptime(label_id[:8], "%Y%m%d").date()
    except ValueError:
        return None


def days_between(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


class FlowLabelStore:
    """One asset's flow labels, one JSONL file per UTC day of `t`."""

    def __init__(self, directory: Path, asset: str) -> None:
        self.directory = directory / asset
        self.asset = asset
        self._lock = threading.Lock()

    def path(self, day: date) -> Path:
        return self.directory / f"{day.isoformat()}.jsonl"

    def writable(self) -> bool:
        """The folder exists (or can be made) and can be written: false on a read-only mount."""
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False
        return os.access(self.directory, os.W_OK)

    def day(self, day: date) -> list[FlowLabel]:
        """One day's labels, in file order; a line it cannot read is skipped and logged."""
        path = self.path(day)
        if not path.is_file():
            return []
        out: list[FlowLabel] = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                out.append(FlowLabel.model_validate_json(line))
            except ValidationError:
                log.warning("%s line %d is not a flow label: skipped", path.name, number)
        return out

    def read(self, trade: str, days: list[date]) -> list[FlowLabel]:
        """The trade's labels in those days' files, oldest `t` first."""
        found = [label for d in days for label in self.day(d) if label.trade == trade]
        return sorted(found, key=lambda label: (label.t, label.created_at))

    def save(self, given: FlowLabelInput, now: datetime) -> FlowLabel | None:
        """A new label, or the one `given.id` names changed; None when there is no such label.

        Raises `ValueError` when the day file is full or the id's day is not `t`'s."""
        t = given.t.astimezone(UTC)
        day = t.date()
        with self._lock:
            labels = self.day(day)
            if given.id is None:
                if len(labels) >= MAX_PER_DAY:
                    raise ValueError(f"{day} holds {MAX_PER_DAY} labels: delete some first")
                saved = FlowLabel(
                    id=_new_id(day, {label.id for label in labels}),
                    trade=given.trade,
                    direction=given.direction,
                    t=t,
                    label=given.label,
                    note=given.note.strip(),
                    created_at=now,
                    updated_at=now,
                )
                self._write(day, [*labels, saved])
                return saved
            if day_of_id(given.id) != day:
                raise ValueError("a label's time cannot move to another day: delete it instead")
            old = next((x for x in labels if x.id == given.id and x.trade == given.trade), None)
            if old is None:
                return None
            new = old.model_copy(
                update={"label": given.label, "note": given.note.strip(), "updated_at": now}
            )
            self._write(day, [new if x.id == old.id else x for x in labels])
            return new

    def delete(self, label_id: str) -> bool:
        """True when a label was removed."""
        day = day_of_id(label_id)
        if day is None:
            return False
        with self._lock:
            labels = self.day(day)
            kept = [x for x in labels if x.id != label_id]
            if len(kept) == len(labels):
                return False
            self._write(day, kept)
            return True

    def _write(self, day: date, labels: list[FlowLabel]) -> None:
        text = "".join(
            json.dumps(x.model_dump(mode="json"), ensure_ascii=False) + "\n" for x in labels
        )
        write_text(self.path(day), text)


def _new_id(day: date, taken: set[str]) -> str:
    while True:
        found = f"{day:%Y%m%d}-{secrets.token_hex(6)}"
        if found not in taken:
            return found


def _utc(time: datetime) -> datetime:
    return time.replace(tzinfo=UTC) if time.tzinfo is None else time.astimezone(UTC)


def flow_labels_routes(app: FastAPI, store: FlowLabelStore, clock: Clock) -> None:
    """The three routes. Plain `def`s: FastAPI runs them in a thread, so the file never stalls
    the streams. The writes' guard is the manual desk's middleware (`manual.GUARDED`)."""

    def now() -> datetime:
        return clock().astimezone(UTC)

    @app.get(ROUTE)
    def get_labels(
        trade: str,
        start: Annotated[datetime, Query(alias="from")],
        end: Annotated[datetime, Query(alias="to")],
    ) -> FlowLabelList:
        if not valid_trade_id(trade):
            raise HTTPException(status_code=422, detail="trade: digits only")
        first, last = _utc(start).date(), _utc(end).date()
        if last < first:
            raise HTTPException(status_code=422, detail="to is before from")
        days = days_between(first, last)
        if len(days) > FLOW_LABEL_DAYS:
            raise HTTPException(
                status_code=422, detail=f"at most {FLOW_LABEL_DAYS} days of labels at once"
            )
        return FlowLabelList(
            asset=store.asset,
            trade=trade,
            labels=store.read(trade, days),
            days_read=[d.isoformat() for d in days],
            writable=store.writable(),
        )

    @app.post(ROUTE)
    def post_label(given: Annotated[FlowLabelInput, Body()]) -> FlowLabel:
        at = now()
        if given.t.tzinfo is None:
            raise HTTPException(status_code=422, detail="t: a time with its zone (UTC)")
        if given.t > at + FUTURE_SLACK:
            raise HTTPException(status_code=422, detail="t: a moment in the future")
        if not store.writable():
            raise HTTPException(
                status_code=409, detail="the flow labels' folder is read only here: nothing written"
            )
        try:
            saved = store.save(given, at)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        if saved is None:
            raise HTTPException(status_code=404, detail=f"no flow label {given.id}")
        log.info("flow label %s saved: trade %s, %s", saved.id, saved.trade, saved.label)
        return saved

    @app.delete(ROUTE + "/{label_id}", status_code=204)
    def delete_label(label_id: str) -> Response:
        if day_of_id(label_id) is None:
            raise HTTPException(status_code=404, detail="not a flow label's id")
        if not store.writable():
            raise HTTPException(
                status_code=409, detail="the flow labels' folder is read only here: nothing written"
            )
        if not store.delete(label_id):
            raise HTTPException(status_code=404, detail=f"no flow label {label_id}")
        log.info("flow label %s deleted", label_id)
        return Response(status_code=204)
