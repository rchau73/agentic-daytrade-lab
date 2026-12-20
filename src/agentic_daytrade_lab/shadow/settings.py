"""The defended-levels thresholds (#178): one object, adjustable at runtime without a deploy.

**Where the values come from.** The defaults below are starting values, chosen so the rule of
E4 §8 reads literally (two rejected tests and one flow sign make a signal). They are NOT
calibrated: the defended-levels study (E5, `docs/research/defended-levels.md`) and the shadow run
replace them. When the study lands, put its values in `DefendedSettings` (and say so in
`DEFAULTS_SOURCE`); until then the owner may override any of them in the file.

**The file.** `settings/defended_levels.json` in the settings folder (`ADL_SETTINGS_DIR`, else
`<root>/settings`, as the wall ranges' widths, #166). It may name any subset of the fields:
`{"min_tests": 3, "stop_ticks": 8}`; the rest keep their defaults. It is reread at most once a
minute (`RuntimeDefended`), so a change applies from the next minute, with no restart. A bad file
(not JSON, an unknown field, a value out of bounds) is ignored with a warning, and the defaults
apply.
"""

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from agentic_daytrade_lab.data.range_widths import settings_dir

FILE_NAME = "defended_levels.json"
REREAD_EVERY = timedelta(minutes=1)
DEFAULTS_SOURCE = (
    "starting values, not calibrated: the defended-levels study (docs/research/defended-levels.md)"
    " will set them"
)

log = logging.getLogger(__name__)


class DefendedSettings(BaseModel):
    """Every threshold of the detector and the shadow trade; percentages are of the price."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True
    """False: the shadow runner reads nothing and journals nothing."""

    # --- the candidate levels --------------------------------------------------------------
    swing_fractal: int = Field(default=5, ge=1, le=10)
    """5-minute swings of this many candles on each side (5/5), as the playbook's."""
    swing_lookback_hours: float = Field(default=24.0, gt=0, le=48)
    """5-minute swings whose pivot is at most this old are candidate levels."""
    round_step: float = Field(default=500.0, gt=0)
    """Round numbers: every multiple of this many USD (the nearest below and above the price)."""
    merge_pct: float = Field(default=0.02, ge=0, le=1)
    """Levels closer than this (in % of the price) are one level, its names joined."""

    # --- the tests -------------------------------------------------------------------------
    touch_pct: float = Field(default=0.03, gt=0, le=1)
    """A 30 s candle tests a level when its extreme comes within this % of it."""
    test_window_minutes: int = Field(default=120, ge=5, le=24 * 60)
    """Tests are counted on the 30 s candles of this window, since the level last broke."""
    retest_gap_candles: int = Field(default=2, ge=1)
    """Two tests are separate when at least this many 30 s candles between them do not touch."""
    wick_min_fraction: float = Field(default=0.4, ge=0, le=1)
    """A rejection: the candle closes back away beyond the tolerance with a wick at the level of
    at least this share of its range."""
    min_tests: int = Field(default=2, ge=1)
    """Rejected tests a level needs, the current one included (E4 §8: at least 2)."""

    # --- the flow signs (the rejection candle's seconds) -------------------------------------
    absorption_volume_ratio: float = Field(default=1.5, gt=0)
    """Absorption: aggressive volume into the level at least this many times the window's
    average 30 s aggressor volume ..."""
    absorption_min_share: float = Field(default=0.3, ge=0, le=1)
    """... of which the DOM absorbed at least this share (`bid_absorption`/`ask_absorption`) ...
    and no new extreme beyond the earlier tests' by more than the touch tolerance."""
    dom_min_size: float = Field(default=50_000.0, ge=0)
    """DOM refill: the resting size at the level (USD) was at least this before it was hit ..."""
    dom_hit_fraction: float = Field(default=0.3, gt=0, le=1)
    """... dropped by at least this share ..."""
    dom_refill_fraction: float = Field(default=0.8, gt=0)
    """... and was back to at least this share of it by the close."""
    delta_turn_seconds: int = Field(default=10, ge=1, le=29)
    """Delta turning: the delta of the candle's last seconds is on our side ..."""
    delta_turn_min_usd: float = Field(default=20_000.0, ge=0)
    """... by at least this, after the seconds before were against us by at least this."""

    # --- the score ---------------------------------------------------------------------------
    weight_tests: float = Field(default=30.0, ge=0)
    """The tests' share: 2/3 of it at `min_tests`, all of it at 2 more."""
    weight_confluence: float = Field(default=10.0, ge=0)
    """Half of it per other level merged into this one (a swing that is also a round number)."""
    weight_absorption: float = Field(default=25.0, ge=0)
    weight_refill: float = Field(default=20.0, ge=0)
    weight_delta: float = Field(default=15.0, ge=0)
    min_score: float = Field(default=0.0, ge=0, le=100)
    """A signal needs this score as well as the tests and a flow sign."""
    high_score: float = Field(default=70.0, ge=0, le=100)
    """A trade against the gamma rule (a buy in negative gamma) needs this score (E4 §8)."""

    # --- the hypothetical trade ----------------------------------------------------------------
    tick: float = Field(default=0.5, gt=0)
    entry_ticks: int = Field(default=1, ge=0)
    """The entry stop: this many ticks beyond the rejection candle's extreme."""
    entry_window_candles: int = Field(default=4, ge=1)
    """A signal whose entry no 30 s close confirms within this many candles expires."""
    stop_ticks: int = Field(default=6, ge=0)
    """The stop: this many ticks beyond the defended extreme (fail fast)."""
    min_stop_bp: float = Field(default=0.0, ge=0, le=500)
    """The stop is at least this many basis points from the entry trigger, widened if the
    defended extreme is closer (0: off). The study (docs/research/defended-levels.md) found a
    round trip costs about 10 bp, so stops near 8 bp lose to fees; it suggests about 25 bp."""
    fees_in_r: bool = False
    """R includes the round trip's taker fees: risk = |entry - stop| + 2 x fee x entry, and each
    exit's R is net of its fees (the study's suggestion)."""
    time_stop_candles: int = Field(default=6, ge=0)
    """The time stop: no +`time_stop_min_r` within this many 30 s candles: out at the close.
    0 turns it off (the study: a clock time stop closed ~80 % of trades, each paying fees)."""
    time_stop_min_r: float = Field(default=0.5, ge=0)
    breakeven_r: float = Field(default=1.0, gt=0)
    partial_r: float = Field(default=2.0, gt=0)
    partial_fraction: float = Field(default=0.5, gt=0, le=1)
    breakout_lookback_candles: int = Field(default=10, ge=2)
    breakout_range_ratio: float = Field(default=1.5, gt=0)
    """The breakout: the candle that reaches the partial has a range at least this many times
    the average of the candles before it ..."""
    breakout_volume_ratio: float = Field(default=1.5, gt=0)
    """... the volume too, and the flow of its seconds on our side (delta > 0 for a long)."""
    runner_max_minutes: int = Field(default=240, ge=1)
    """A runner still open this long exits at the close."""

    # --- the size (the decision of 2026-12-20, C2) -----------------------------------------------
    max_risk_b_pct: float = Field(default=0.1, gt=0, le=1)
    """Outside a wall range: 1 slice, and a stop that costs at most this % of B (in BTC)."""
    against_gamma_size: float = Field(default=0.5, gt=0, le=1)
    """Against the gamma rule: this share of the size (half)."""
    taker_fee: float = Field(default=0.0005, ge=0, lt=0.01)
    """Deribit's taker fee on the perpetual, paid on the entry and on every exit."""

    # --- the per-second marks (#197, `shadow/live.py`): streamed, never journaled ---------------
    live_marks: bool = True
    """False: the monitor's per-second loop sends heartbeats only (no marks)."""
    live_near_pct: float = Field(default=0.2, gt=0, le=5)
    """Iceberg prices and tested levels are watched within this % of the mid."""
    iceberg_min_refills: int = Field(default=2, ge=1)
    """An iceberg mark from this many refills at one price (hit, then back; `dom_min_size`,
    `dom_hit_fraction` and `dom_refill_fraction` as the defended level's DOM refill)."""
    iceberg_traded_share: float = Field(default=0.5, gt=0, le=1)
    """A drop at a price is a hit (not a pull) when that second's aggression into its side is
    at least this share of the drop."""
    iceberg_memory_seconds: int = Field(default=120, ge=5, le=3600)
    """A price with no refill for this long starts counting again."""
    live_absorption_seconds: int = Field(default=5, ge=1, le=60)
    """Absorption anywhere is read over the last this many seconds ..."""
    live_absorption_min_usd: float = Field(default=100_000.0, ge=0)
    """... with at least this much aggression into one side (and `absorption_volume_ratio`
    times the average of `live_baseline_seconds`, `absorption_min_share` of it absorbed, and the
    touch no further than `touch_pct` through the price where it started)."""
    live_baseline_seconds: int = Field(default=300, ge=30, le=3600)
    """The average aggression absorption anywhere is compared with: the seconds before."""
    live_mark_seconds: int = Field(default=15, ge=1, le=300)
    """An event mark stays in the stream this long after its last second (the #182 lane shows
    it 10 s and fades it over 5 s)."""

    @model_validator(mode="after")
    def _in_order(self) -> "DefendedSettings":
        if not self.breakeven_r <= self.partial_r:
            raise ValueError("breakeven_r must not be above partial_r")
        return self


DEFAULT_SETTINGS = DefendedSettings()


def settings_path(root: Path) -> Path:
    return settings_dir(root) / FILE_NAME


def parse(raw: Any) -> tuple[DefendedSettings | None, str | None]:
    """The file's settings, or why they are refused."""
    if not isinstance(raw, dict):
        return None, "not a JSON object"
    body = {k: v for k, v in raw.items() if k not in ("changed_at", "by")}
    try:
        return DefendedSettings.model_validate(body), None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'file'}: {e['msg']}" for e in error.errors()
        )
        return None, problems


def read_file(root: Path) -> tuple[DefendedSettings | None, str | None]:
    """(settings, None) for a valid file, (None, why) for a bad one, (None, None) with none."""
    path = settings_path(root)
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as error:
        return None, f"{path} is unreadable: {error}"
    found, problem = parse(raw)
    return (None, f"{path}: {problem}") if problem else (found, None)


@dataclass(frozen=True)
class Active:
    settings: DefendedSettings
    source: str  # "file" or "defaults"
    problem: str | None = None


def active(root: Path) -> Active:
    found, problem = read_file(root)
    if found is None:
        return Active(DEFAULT_SETTINGS, "defaults", problem)
    return Active(found, "file")


class RuntimeDefended:
    """The runner's view: `current(now)` rereads the file when a minute has passed since the
    last read (by `now`, so a replay rereads on the same closes), and logs each change once."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._read_at: datetime | None = None
        self._active: Active | None = None

    def current(self, now: datetime) -> DefendedSettings:
        if self._active is None or self._read_at is None or now - self._read_at >= REREAD_EVERY:
            found = active(self.root)
            if found.problem and (self._active is None or self._active.problem != found.problem):
                log.warning("defended levels: file ignored, using the defaults: %s", found.problem)
            if self._active is not None and found.settings != self._active.settings:
                log.info("defended levels: settings changed (%s)", found.source)
            self._active, self._read_at = found, now
        return self._active.settings


class FixedDefended:
    """Settings that never change: a replay's or a test's."""

    def __init__(self, settings: DefendedSettings = DEFAULT_SETTINGS) -> None:
        self.settings = settings

    def current(self, now: datetime) -> DefendedSettings:
        return self.settings
