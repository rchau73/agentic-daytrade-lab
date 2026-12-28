"""The cases API (#203): the candles the owner tagged "I'd take this", on this machine only.

    GET    /api/cases          every case, the newest candle first (`CaseList`)
    POST   /api/cases          save a case (`CaseInput`); 422 `CaseRefusal`, nothing written
    PUT    /api/cases/{id}     change one; 404 when there is none
    DELETE /api/cases/{id}     remove one; 404 when there is none

The body is the case and nothing else (`CaseInput` refuses any other key), never a path; an id
that is not a case's is a 404, never a file name. Writes answer 409 when the cases folder is
read only here. The journal is the monitor's only other writable mount besides the settings
(compose.yaml: the `cases` volume); the bot never mounts it, so a case cannot change the bot.
The writes pass the manual desk's guard first (#370, `monitor/manual.py` `GUARDED`): the
`X-ADL-Token` header and the monitor's own Origin, else 403.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException, Response

from agentic_daytrade_lab.monitor.case_store import CaseStore, problems
from agentic_daytrade_lab.monitor.schema import CaseData, CaseInput, CaseList, CaseRefusal

Clock = Callable[[], datetime]


class CasesPage:
    def __init__(self, store: CaseStore, asset: str) -> None:
        self.store = store
        self.asset = asset

    def list(self) -> CaseList:
        writable = self.store.writable()
        try:
            cases = self.store.read()
        except ValueError as error:
            return CaseList(asset=self.asset, cases=[], writable=False, problem=str(error))
        return CaseList(asset=self.asset, cases=cases, writable=writable, problem=None)

    def _check(self, case: CaseInput, now: datetime) -> None:
        found = problems(case, now)
        if found:
            words = "; ".join(f"{p.field}: {p.message}" for p in found)
            refusal = CaseRefusal(message=f"Refused, nothing was written: {words}.", problems=found)
            raise HTTPException(status_code=422, detail=refusal.model_dump())
        if not self.store.writable():
            raise HTTPException(
                status_code=409, detail="the cases folder is read only here: nothing was written"
            )

    def add(self, case: CaseInput, now: datetime) -> CaseData:
        self._check(case, now)
        try:
            return self.store.add(case, now)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    def update(self, case_id: str, case: CaseInput, now: datetime) -> CaseData:
        self._check(case, now)
        try:
            changed = self.store.update(case_id, case, now)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        if changed is None:
            raise HTTPException(status_code=404, detail=f"no case {case_id}")
        return changed

    def delete(self, case_id: str) -> None:
        if not self.store.writable():
            raise HTTPException(
                status_code=409, detail="the cases folder is read only here: nothing was written"
            )
        try:
            removed = self.store.delete(case_id)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        if not removed:
            raise HTTPException(status_code=404, detail=f"no case {case_id}")


def cases_routes(app: FastAPI, page: CasesPage, clock: Clock) -> None:
    """The four routes. Plain `def`s: FastAPI runs them in a thread, so the file never stalls
    the streams."""

    def now() -> datetime:
        return clock().astimezone(UTC)

    @app.get("/api/cases")
    def get_cases() -> CaseList:
        return page.list()

    @app.post("/api/cases", status_code=201, responses={422: {"model": CaseRefusal}})
    def post_case(case: Annotated[CaseInput, Body()]) -> CaseData:
        return page.add(case, now())

    @app.put("/api/cases/{case_id}", responses={422: {"model": CaseRefusal}})
    def put_case(case_id: str, case: Annotated[CaseInput, Body()]) -> CaseData:
        return page.update(case_id, case, now())

    @app.delete("/api/cases/{case_id}", status_code=204)
    def delete_case(case_id: str) -> Response:
        page.delete(case_id)
        return Response(status_code=204)
