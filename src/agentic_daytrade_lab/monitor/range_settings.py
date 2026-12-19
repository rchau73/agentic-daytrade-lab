"""The Settings page's API (#166): the wall ranges' widths per side and day type, with no deploy.

    GET  /api/settings/ranges           the active widths, their source, today's preview, history
    POST /api/settings/ranges/preview   the ranges some widths would give today (nothing written)
    PUT  /api/settings/ranges           validate and write the widths (422 refused: nothing written)
    DELETE /api/settings/ranges         back to the env widths (removes the file)

The widths live in `settings/wall_ranges.json` (`data.range_widths`), which the walls recorder
rereads each minute, so a change applies from the next minute's wall rows; rows already recorded
and open trades keep theirs. The preview is computed here, not in the browser (ADR 0008): the
latest wall row of today, each ranked wall with the widths asked for today's day type.

Writes go through `range_widths.change` only: the body is the six widths and nothing else
(`SideRangeWidths` refuses any other key), never a path. In the stack only the settings folder is
mounted writable (compose.yaml); the rest of the data stays read only. The monitor has no login
yet and listens on 127.0.0.1: the page is local only until login exists.
"""

from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, HTTPException

from agentic_daytrade_lab.data.range_widths import (
    MAX_HALF_WIDTH_PCT,
    SIDES,
    ActiveRule,
    Change,
    Problem,
    SideWidths,
    Widths,
    active_rule,
    change,
    env_widths,
    file_meta,
    history,
    problem_with,
    problems,
    writable,
)
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.data.wall_range import RangeSettings, day_type, half_width_pct, wall_range
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.monitor.schema import (
    PreviewRange,
    RangeChange,
    RangeProblem,
    RangeRefusal,
    RangeSettingsView,
    RangesPreview,
    RangeWidthsData,
    SideRangeWidths,
)

SAVED_BY = "Settings page"
Clock = Callable[[], datetime]
HISTORY_SHOWN = 10


def to_data(widths: SideWidths) -> SideRangeWidths:
    return SideRangeWidths(
        call=RangeWidthsData(**asdict(widths.call)), put=RangeWidthsData(**asdict(widths.put))
    )


def from_data(data: SideRangeWidths) -> SideWidths:
    return SideWidths(Widths(**data.call.model_dump()), Widths(**data.put.model_dump()))


def _problem(p: Problem) -> RangeProblem:
    assert p.side is not None  # always named for per-side widths
    return RangeProblem(side=p.side, field=p.field, message=p.message)


def _change(c: Change) -> RangeChange:
    return RangeChange(
        at=c.at,
        by=c.by,
        old=to_data(c.old),
        old_source=c.old_source,
        new=to_data(c.new),
        new_source=c.new_source,
    )


class RangeSettingsPage:
    """Reads and writes the widths under `root` for the bot's `asset`; `settings` gives the env
    widths and the holidays (`config.Settings`)."""

    def __init__(self, root: Path, asset: str, settings: RangeSettings) -> None:
        self.root = root
        self.asset = asset
        self.settings = settings
        self.walls = WallStore(root)

    def _latest_row(self, now: datetime) -> WallRow | None:
        rows = self.walls.read(self.asset, now.astimezone(UTC).date())
        return rows[-1] if rows else None

    def preview(self, widths: SideWidths, now: datetime) -> RangesPreview:
        """The ranges `widths` would give today for the latest wall row; refused widths say why,
        and their side shows no ranges."""
        today = now.astimezone(UTC).date()
        found = problems(widths)
        refused = {p.side for p in found}
        rule = ActiveRule(widths.call, widths.put, self.settings.holidays, "file")
        pct = {
            side: None if side in refused else half_width_pct(today, rule.for_side(side))
            for side in SIDES
        }
        row = self._latest_row(now)
        ranges: list[PreviewRange] = []
        for side in SIDES:
            width = pct[side]
            if row is None or width is None:
                continue
            call = side == "call"
            ranked = row.call_walls if call else row.put_walls
            main = row.call_wall if call else row.put_wall
            low0, high0 = (row.call_low, row.call_high) if call else (row.put_low, row.put_high)
            walls: list[tuple[int, float, float | None, float | None]] = [
                (w.rank, w.strike, w.low, w.high) for w in ranked
            ]
            if not walls and main is not None:  # a row from before the ranked walls (#84)
                walls = [(1, main, low0, high0)]
            for rank, strike, old_low, old_high in walls:
                low, high = wall_range(strike, width)
                changed = (
                    old_low is None
                    or old_high is None
                    or round(old_low, 1) != round(low, 1)
                    or round(old_high, 1) != round(high, 1)
                )
                ranges.append(
                    PreviewRange(
                        side=side,
                        rank=rank,
                        wall=strike,
                        low=round(low, 1),
                        high=round(high, 1),
                        recorded_low=old_low,
                        recorded_high=old_high,
                        changed=changed,
                    )
                )
        return RangesPreview(
            day=today.isoformat(),
            day_type=day_type(today, self.settings.holidays),
            call_pct=pct["call"],
            put_pct=pct["put"],
            walls_at=row.time if row else None,
            ranges=ranges,
            problems=[_problem(p) for p in found],
        )

    def view(self, now: datetime) -> RangeSettingsView:
        rule = active_rule(self.root, self.settings)
        changed_at, by = file_meta(self.root) if rule.source == "file" else (None, None)
        return RangeSettingsView(
            asset=self.asset,
            active=to_data(rule.widths),
            source=rule.source,
            changed_at=_time(changed_at),
            by=by,
            problem=rule.problem,
            defaults=to_data(SideWidths.both(env_widths(self.settings))),
            max_pct=MAX_HALF_WIDTH_PCT,
            writable=writable(self.root),
            preview=self.preview(rule.widths, now),
            history=[_change(c) for c in history(self.root, HISTORY_SHOWN)],
        )

    def save(self, widths: SideWidths | None, now: datetime) -> RangeSettingsView:
        """Write the widths (None: back to the env widths), then the new view.

        Raises `HTTPException` 422 (`RangeRefusal`) for refused widths and 409 when the settings
        folder cannot be written; nothing is written either way.
        """
        if widths is not None and (found := problems(widths)):
            refusal = RangeRefusal(
                message=problem_with(widths) or "", problems=[_problem(p) for p in found]
            )
            raise HTTPException(status_code=422, detail=refusal.model_dump())
        if not writable(self.root):
            raise HTTPException(
                status_code=409,
                detail="the settings folder is read only here: nothing was written",
            )
        change(self.root, self.settings, widths, now, by=SAVED_BY)
        return self.view(now)


def _time(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def range_settings_routes(app: FastAPI, page: RangeSettingsPage, clock: Clock) -> None:
    """The four routes. Plain `def`s: FastAPI runs them in a thread, so reading the wall files
    and writing the settings never stall the streams."""

    @app.get("/api/settings/ranges")
    def get_ranges() -> RangeSettingsView:
        return page.view(clock())

    @app.post("/api/settings/ranges/preview")
    def preview_ranges(widths: Annotated[SideRangeWidths, Body()]) -> RangesPreview:
        return page.preview(from_data(widths), clock())

    @app.put("/api/settings/ranges", responses={422: {"model": RangeRefusal}})
    def put_ranges(widths: Annotated[SideRangeWidths, Body()]) -> RangeSettingsView:
        return page.save(from_data(widths), clock())

    @app.delete("/api/settings/ranges")
    def reset_ranges() -> RangeSettingsView:
        return page.save(None, clock())
