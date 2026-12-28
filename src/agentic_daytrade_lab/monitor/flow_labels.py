"""The owner's flow labels (#326): moments of a trade's playback, labelled by eye.

    GET    /api/flow-labels?trade=&from=&to=   the trade's labels in that window (`FlowLabelList`)
    GET    /api/flow-labels/coverage           30 days' labels by session (`FlowLabelCoverage`)
    POST   /api/flow-labels                    save one (`FlowLabelInput`; with `id`: change it)
    DELETE /api/flow-labels/{id}               remove one; 404 when there is none

#371 adds the Cockpit's stamp bar: labels of the market's moments (`source` "live", or "ask" for
the bar's random "What is this?"), with or without an open bot trade. An "I'd enter long / short"
stamp also saves a ★ case (`cases.py`, for the nightly analyst, #203) at its 30 s candle, linked
both ways: the label's `case` is the case's id, the case's note names the label. Deleting the
label (the bar's Undo) deletes that case too.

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

**Coverage.** The store keeps each day's (t, label, source) in memory for the last
`COVERAGE_DAYS` days: a day file is read once, at the first coverage request that needs it, and
the entry is replaced on each write of that day. Only the page asks for it (on load and after a
write); nothing here runs per bot tick.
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
from typing import Annotated, get_args

from fastapi import Body, FastAPI, HTTPException, Query, Response
from pydantic import ValidationError

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.monitor.case_store import cases_dir
from agentic_daytrade_lab.monitor.cases import CasesPage
from agentic_daytrade_lab.monitor.schema import (
    FLOW_LABEL_ID,
    CaseInput,
    CaseSide,
    FlowLabel,
    FlowLabelCoverage,
    FlowLabelInput,
    FlowLabelKind,
    FlowLabelKindCount,
    FlowLabelList,
    FlowLabelSession,
    FlowLabelSessionCount,
    FlowLabelSource,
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
COVERAGE_DAYS = 30
"""The coverage counts the last this many UTC day files (#371)."""
SESSIONS: tuple[FlowLabelSession, ...] = get_args(FlowLabelSession)
CASE_SIDE: dict[str, CaseSide] = {"would_enter_long": "long", "would_enter_short": "short"}
"""#371: these stamps also save a ★ case, for the nightly analyst (#203)."""
CASE_STEP_S = 30
"""The case is the 30 s candle the stamped second falls in."""


def session_of(t: datetime) -> FlowLabelSession:
    """#371's session of a moment: Asia 21-05 BRT (00-08 UTC), Europe 05-10 BRT (08-13 UTC), US
    10-18 BRT (13-21 UTC), late US 18-21 BRT (21-24 UTC)."""
    hour = t.astimezone(UTC).hour
    if hour < 8:
        return "asia"
    if hour < 13:
        return "europe"
    if hour < 21:
        return "us"
    return "late_us"


Summary = tuple[datetime, FlowLabelKind, FlowLabelSource]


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
        self._summaries: dict[date, list[Summary]] = {}
        """Coverage's cache: a day's labels, read once, replaced on each write of that day."""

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

    def save(
        self,
        given: FlowLabelInput,
        now: datetime,
        link_case: Callable[[str], str | None] | None = None,
    ) -> FlowLabel | None:
        """A new label, or the one `given.id` names changed; None when there is no such label.

        `link_case(label_id)` (a new label only) saves its ★ case and gives the case's id.
        Raises `ValueError` when the day file is full or the id's day is not `t`'s."""
        t = given.t.astimezone(UTC)
        day = t.date()
        with self._lock:
            labels = self.day(day)
            if given.id is None:
                if len(labels) >= MAX_PER_DAY:
                    raise ValueError(f"{day} holds {MAX_PER_DAY} labels: delete some first")
                label_id = _new_id(day, {label.id for label in labels})
                saved = FlowLabel(
                    id=label_id,
                    trade=given.trade,
                    direction=given.direction,
                    t=t,
                    label=given.label,
                    note=given.note.strip(),
                    created_at=now,
                    updated_at=now,
                    source=given.source,
                    judged=given.judged,
                    anchor=given.anchor,
                    snapshot=given.snapshot,
                    stale=given.stale,
                    case=link_case(label_id) if link_case is not None else None,
                )
                self._write(day, [*labels, saved])
                return saved
            if day_of_id(given.id) != day:
                raise ValueError("a label's time cannot move to another day: delete it instead")
            old = next((x for x in labels if x.id == given.id and x.trade == given.trade), None)
            if old is None:
                return None
            if (old.source == "review") != (given.source == "review"):
                raise ValueError("a review's label and a stamp bar's label cannot swap kinds")
            new = old.model_copy(
                update={"label": given.label, "note": given.note.strip(), "updated_at": now}
            )
            self._write(day, [new if x.id == old.id else x for x in labels])
            return new

    def delete(self, label_id: str) -> FlowLabel | None:
        """The label removed, or None when there was none."""
        day = day_of_id(label_id)
        if day is None:
            return None
        with self._lock:
            labels = self.day(day)
            gone = next((x for x in labels if x.id == label_id), None)
            if gone is None:
                return None
            self._write(day, [x for x in labels if x.id != label_id])
            return gone

    def coverage(self, today: date) -> FlowLabelCoverage:
        """The last `COVERAGE_DAYS` days' labels by session and kind (#371). Reads only the day
        files it has not read yet; the cache keeps those days only."""
        days = days_between(today - timedelta(days=COVERAGE_DAYS - 1), today)
        with self._lock:
            for old in [d for d in self._summaries if d not in days]:
                del self._summaries[old]
            for d in days:
                if d not in self._summaries:
                    self._summaries[d] = _summaries(self.day(d))
            rows = [row for d in days for row in self._summaries[d]]
        sessions = {name: 0 for name in SESSIONS}
        kinds: dict[FlowLabelKind, int] = {}
        for t, kind, _ in rows:
            sessions[session_of(t)] += 1
            kinds[kind] = kinds.get(kind, 0) + 1
        return FlowLabelCoverage(
            asset=self.asset,
            days=COVERAGE_DAYS,
            first_day=days[0].isoformat(),
            last_day=days[-1].isoformat(),
            total=len(rows),
            live=sum(1 for _, _, source in rows if source != "review"),
            sessions=[FlowLabelSessionCount(session=n, count=c) for n, c in sessions.items()],
            kinds=[FlowLabelKindCount(label=k, count=c) for k, c in sorted(kinds.items())],
            writable=self.writable(),
        )

    def _write(self, day: date, labels: list[FlowLabel]) -> None:
        text = "".join(
            json.dumps(x.model_dump(mode="json"), ensure_ascii=False) + "\n" for x in labels
        )
        write_text(self.path(day), text)
        if day in self._summaries:
            self._summaries[day] = _summaries(labels)


def _summaries(labels: list[FlowLabel]) -> list[Summary]:
    return [(x.t, x.label, x.source) for x in labels]


def _new_id(day: date, taken: set[str]) -> str:
    while True:
        found = f"{day:%Y%m%d}-{secrets.token_hex(6)}"
        if found not in taken:
            return found


def _utc(time: datetime) -> datetime:
    return time.replace(tzinfo=UTC) if time.tzinfo is None else time.astimezone(UTC)


def case_of(label: FlowLabelInput, label_id: str) -> CaseInput | None:
    """#371: the ★ case an "I'd enter long / short" stamp saves, or None for another label. Its
    candle is the 30 s candle of `t`; its entry the price the screen showed (null when unknown);
    no stop or target: the owner did not give one."""
    side = CASE_SIDE.get(label.label)
    if side is None or label.source == "review":
        return None
    t = label.t.astimezone(UTC)
    candle = datetime.fromtimestamp(int(t.timestamp()) // CASE_STEP_S * CASE_STEP_S, tz=UTC)
    price = label.snapshot.price if label.snapshot is not None else None
    entry = price if price is not None and price > 0 else None
    return CaseInput(
        tf="30s",
        candle=candle,
        side=side,
        entry=entry,
        stop=None,
        target=None,
        note=f"From flow label {label_id} (stamp bar, {label.source}).",
    )


def flow_labels_routes(
    app: FastAPI, store: FlowLabelStore, clock: Clock, cases: CasesPage | None = None
) -> None:
    """The four routes. Plain `def`s: FastAPI runs them in a thread, so the file never stalls
    the streams. The writes' guard is the manual desk's middleware (`manual.GUARDED`). `cases`:
    where an "I'd enter" stamp saves its ★ case (#371); without it, none is saved."""

    def now() -> datetime:
        return clock().astimezone(UTC)

    @app.get(ROUTE + "/coverage")
    def get_coverage() -> FlowLabelCoverage:
        return store.coverage(now().date())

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

        def link_case(label_id: str) -> str | None:
            case = case_of(given, label_id) if cases is not None else None
            if cases is None or case is None:
                return None
            try:
                return cases.add(case, at).id
            except HTTPException as error:  # the label is still saved, without its case
                log.warning("flow label %s: its case was not saved: %s", label_id, error.detail)
                return None

        try:
            saved = store.save(given, at, link_case if given.id is None else None)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        if saved is None:
            raise HTTPException(status_code=404, detail=f"no flow label {given.id}")
        log.info(
            "flow label %s saved: %s, trade %s, %s, case %s",
            saved.id,
            saved.source,
            saved.trade,
            saved.label,
            saved.case,
        )
        return saved

    @app.delete(ROUTE + "/{label_id}", status_code=204)
    def delete_label(label_id: str) -> Response:
        if day_of_id(label_id) is None:
            raise HTTPException(status_code=404, detail="not a flow label's id")
        if not store.writable():
            raise HTTPException(
                status_code=409, detail="the flow labels' folder is read only here: nothing written"
            )
        gone = store.delete(label_id)
        if gone is None:
            raise HTTPException(status_code=404, detail=f"no flow label {label_id}")
        log.info("flow label %s deleted", label_id)
        if gone.case is not None and cases is not None:
            try:  # #371: the bar's Undo takes back the stamp's ★ case too
                cases.delete(gone.case)
            except HTTPException as error:
                log.warning(
                    "flow label %s: case %s not deleted: %s", label_id, gone.case, error.detail
                )
        return Response(status_code=204)
