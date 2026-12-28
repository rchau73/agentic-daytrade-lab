"""The test-mode switch's API (#227, PRD C12): the top bar's toggle.

    GET  /api/settings/trading-mode   the switch: counted or test, since when, by whom
    POST /api/settings/trading-mode   {"mode": "test"} writes it (409: the folder is read only)

The switch lives in `settings/trading_mode.json` (`bot/trading_mode.py`), written atomically; the
bot rereads it every minute and journals the change. A new mode applies to the next trade: the
open one keeps the mode it opened with. A missing or bad file reads as `counted`. The body is
the mode and nothing else (`TradingModeChange` refuses any other key), never a path. The POST
passes the manual desk's guard first (#370, `monitor/manual.py` `GUARDED`): the `X-ADL-Token`
header and the monitor's own Origin, else 403.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException

from agentic_daytrade_lab.bot.trading_mode import ModeReading, read_mode, write_mode
from agentic_daytrade_lab.data.range_widths import writable
from agentic_daytrade_lab.monitor.schema import TradingModeChange, TradingModeView

SAVED_BY = "monitor top bar"
Clock = Callable[[], datetime]


def mode_view(root: Path, reading: ModeReading | None = None) -> TradingModeView:
    found = reading or read_mode(root)
    return TradingModeView(
        mode=found.mode,
        source=found.source,
        changed_at=found.changed_at,
        by=found.by,
        problem=found.problem,
        writable=writable(root),
    )


def trading_mode_routes(app: FastAPI, root: Path, clock: Clock) -> None:
    """The two routes, on the settings folder of `root`. Plain `def`s: FastAPI runs them in a
    thread, so the file never stalls the streams."""

    @app.get("/api/settings/trading-mode")
    def get_mode() -> TradingModeView:
        return mode_view(root)

    @app.post("/api/settings/trading-mode")
    def set_mode(change: Annotated[TradingModeChange, Body()]) -> TradingModeView:
        if not writable(root):
            raise HTTPException(
                status_code=409,
                detail="the settings folder is read only here: the mode was not changed",
            )
        try:
            reading = write_mode(root, change.mode, clock(), by=SAVED_BY)
        except OSError as error:
            raise HTTPException(
                status_code=409, detail=f"the mode was not changed: {error}"
            ) from error
        return mode_view(root, reading)
