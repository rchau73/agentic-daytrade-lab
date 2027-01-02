"""A model at its provider's daily quota is skipped until the quota resets (the owner, 2027-01-02).

And Aider starts with the files the story names, not every file the brief mentions (#463: 9 files,
about 82k tokens a request, spent Gemini's free quota).
"""

import sqlite3
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableLambda

from agentic_daytrade_lab.orchestrator.board import Card
from agentic_daytrade_lab.orchestrator.budget import (
    Ledger,
    daily_quota,
    quota_key,
    quota_note,
    quota_skip_until,
    retry_after,
)
from agentic_daytrade_lab.orchestrator.coding import AGENT_CHECKLIST, AiderCoder, story_files
from agentic_daytrade_lab.orchestrator.develop import Developer, Setup, brief
from tests.test_coding import FakeShell
from tests.test_run_controls import NOON, FakeBoard, Model, meter

# What Google answered on 2027-01-02 at 00:47 BRT, cut to the parts that matter.
GOOGLE_DAILY = (
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current "
    "quota ... Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, "
    "model: gemini-3.8-flash ... Please retry in 4h12m34.413446579s.', 'details': "
    "[{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}, "
    "{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '15154s'}]}}"
)
GOOGLE_MINUTE = (
    "429 RESOURCE_EXHAUSTED. quotaId: GenerateRequestsPerMinutePerProjectPerModel-FreeTier, "
    "'retryDelay': '21s'"
)


# --- reading the provider's error --------------------------------------------------------------


def test_a_daily_quota_is_told_from_a_per_minute_limit():
    assert daily_quota(GOOGLE_DAILY)
    assert not daily_quota(GOOGLE_MINUTE)
    assert not daily_quota("503 UNAVAILABLE: high demand")


def test_the_wait_is_read_from_either_form():
    assert retry_after(GOOGLE_DAILY) == timedelta(seconds=15154)
    assert retry_after("Please retry in 4h12m34.5s.") == timedelta(
        hours=4, minutes=12, seconds=34.5
    )
    assert retry_after("daily quota, retry in 900 s") == timedelta(seconds=900)
    assert retry_after("no wait named") is None


def test_the_skip_lasts_the_providers_wait_or_until_midnight_pacific():
    now = datetime(2027, 1, 2, 3, 47, tzinfo=UTC)  # 00:47 BRT
    assert quota_skip_until(GOOGLE_DAILY, now) == now + timedelta(seconds=15154)
    assert quota_skip_until(GOOGLE_MINUTE, now) is None  # a minute's limit: no skip
    # No wait named: Google's reset, midnight Pacific (08:00 UTC in January)
    until = quota_skip_until("requests per day limit exceeded", now)
    assert until == datetime(2027, 1, 2, 8, 0, tzinfo=UTC)


def test_aiders_feedback_keeps_the_daily_quota_and_the_wait():
    assert quota_note(GOOGLE_DAILY) == "daily quota, retry in 15154 s"
    assert quota_note(GOOGLE_MINUTE) == ""
    assert quota_skip_until(f"rate limited ({quota_note(GOOGLE_DAILY)})", NOON) == NOON + timedelta(
        seconds=15154
    )


def test_aider_and_the_planner_share_one_name_per_model():
    assert quota_key("gemini/gemini-flash-latest") == quota_key("gemini-flash-latest")


def test_the_ledger_keeps_a_skip_until_it_expires():
    ledger = Ledger(sqlite3.connect(":memory:"))
    until = NOON + timedelta(hours=4)
    ledger.record_skip("gemini/gemini-flash-latest", until, NOON)
    assert ledger.skipped_until("gemini-flash-latest", NOON) == until
    assert ledger.skipped_until("gemini-flash-lite-latest", NOON) is None  # its own quota
    assert ledger.skipped_until("gemini-flash-latest", until) is None  # reset


# --- the planner's models (the Meter) --------------------------------------------------------


class Refusing:
    """A provider that refuses with Google's daily-quota error; counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def runnable(self) -> RunnableLambda[Any, BaseMessage]:
        def call(_: Any) -> BaseMessage:
            self.calls += 1
            raise RuntimeError(GOOGLE_DAILY)

        return RunnableLambda(call)


def test_a_daily_quota_error_skips_the_model_for_every_later_call():
    m = meter()
    flash, lite = Refusing(), Model("from lite", "again from lite")
    tier = m.tier(
        [("gemini", flash.runnable()), ("gemini-lite", lite.runnable())],
        {"gemini": "gemini-flash-latest", "gemini-lite": "gemini-flash-lite-latest"},
    )
    config = {"configurable": {"thread_id": "run-1"}}
    assert tier.invoke("hi", config).content == "from lite"  # the fallback answers
    assert tier.invoke("hi", config).content == "again from lite"
    assert flash.calls == 1  # asked once; then skipped before the call
    assert m.ledger.skipped_until("gemini-flash-latest", NOON) == NOON + timedelta(seconds=15154)


def test_a_per_minute_limit_skips_nothing():
    m = meter()

    def minute(_: Any) -> BaseMessage:
        raise RuntimeError(GOOGLE_MINUTE)

    tier = m.tier([("gemini", RunnableLambda(minute)), ("ollama", Model("ok").runnable())])
    assert tier.invoke("hi").content == "ok"
    assert m.ledger.skipped_until("gemini", NOON) is None


# --- the coding models (Aider) ---------------------------------------------------------------


class QuotaShell(FakeShell):
    """Aider's round on `model` ends on Google's daily quota after writing a change."""

    def __init__(self, model: str = "gemini/gemini-flash-latest", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.model = model

    def __call__(self, cmd: Any, cwd: Path | None = None, env: Any = None) -> str:
        out = super().__call__(cmd, cwd, env)
        if "--message" in cmd and self.model in cmd:
            return out + "litellm.RateLimitError: " + GOOGLE_DAILY
        return out


def card() -> Card:
    return Card(463, "[E4] sigma 2 touch, part 1", "Ready", "P2", ("story",))


def setup(models: tuple[str, ...]) -> Setup:
    return Setup(Path("/r/main"), Path("/py"), Path("/aider"), models)


def test_a_round_at_the_daily_quota_ends_the_models_rounds():
    shell = QuotaShell(checks=["mypy: 1 error"])
    attempt = AiderCoder(Path("/aider"), "gemini/gemini-flash-latest", {}, shell).attempt(
        Path("/t"), "the brief"
    )
    assert not attempt.passed and attempt.rounds == 1  # not 3 rounds of the same checks
    assert "daily quota, retry in 15154 s" in attempt.feedback


def test_the_developer_records_the_skip_and_the_next_run_skips_the_model():
    ledger = Ledger(sqlite3.connect(":memory:"))
    models = ("gemini/gemini-flash-latest", "gemini/gemini-flash-lite-latest")
    developer = Developer(
        setup(models), FakeBoard([]), None, QuotaShell(), ledger=ledger, clock=lambda: NOON
    )
    developer.code(Path("/t"), card(), "body", ["add a test"])  # Flash-Lite then passes
    assert ledger.skipped_until("gemini-flash-latest", NOON) == NOON + timedelta(seconds=15154)
    assert ledger.skipped_until("gemini-flash-lite-latest", NOON) is None

    shell = FakeShell()
    developer = Developer(
        setup(models), FakeBoard([]), None, shell, ledger=ledger, clock=lambda: NOON
    )
    done = developer.code(Path("/t"), card(), "body", ["add a test"])
    aider_runs = shell.ran("--message")
    assert all("gemini-flash-lite-latest" in " ".join(c) for c in aider_runs)  # Flash skipped
    assert not isinstance(done, str) and done.agent == "aider gemini/gemini-flash-lite-latest"


def test_every_model_skipped_says_so_with_the_reset_in_brt():
    ledger = Ledger(sqlite3.connect(":memory:"))
    ledger.record_skip("gemini-flash-latest", datetime(2027, 1, 2, 8, 0, tzinfo=UTC), NOON)
    developer = Developer(
        setup(("gemini/gemini-flash-latest",)),
        FakeBoard([]),
        None,
        FakeShell(),
        ledger=ledger,
        clock=lambda: datetime(2027, 1, 2, 4, 0, tzinfo=UTC),
    )
    reason = developer.code(Path("/t"), card(), "body", ["add a test"])
    assert isinstance(reason, str)
    assert "all are at their daily quota" in reason and "until 05:00 BRT" in reason


# --- the story's files, not the brief's every mention ----------------------------------------

STORY = """**Design**
- `src/agentic_daytrade_lab/shadow/settings.py`: two settings.
- `shadow/direction.py`, beside `sigma_defence`: a pure function.

**What must not change:** `trading/`, `shadow/direction_live.py`, the journal.

Decision: `docs/product/decisions/2027-01-01-sigma-2-touch-shadow.md` (PRD v3.52)."""


def tree(tmp_path: Path) -> Path:
    for name in (
        "src/agentic_daytrade_lab/shadow/settings.py",
        "src/agentic_daytrade_lab/shadow/direction.py",
        "src/agentic_daytrade_lab/shadow/direction_live.py",
        "src/agentic_daytrade_lab/trading/constitution.py",
        "docs/product/decisions/2027-01-01-sigma-2-touch-shadow.md",
        "tests/fake_deribit.py",
        "tests/conftest.py",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x\n")
    return tmp_path


def test_aider_gets_the_files_the_story_names_and_not_the_checklists(tmp_path):
    message = brief(card(), STORY, ["Add the settings to shadow/settings.py", "add a test"])
    assert "tests/fake_deribit.py" in AGENT_CHECKLIST  # named by the rules, not the story
    assert story_files(message, tree(tmp_path)) == [
        "src/agentic_daytrade_lab/shadow/settings.py",
        "src/agentic_daytrade_lab/shadow/direction.py",
        "docs/product/decisions/2027-01-01-sigma-2-touch-shadow.md",
    ]


def test_aiders_first_round_starts_with_them_the_decision_read_only(tmp_path):
    shell = FakeShell()
    message = brief(card(), STORY, ["add a test"])
    AiderCoder(Path("/aider"), "gemini/x", {}, shell).attempt(tree(tmp_path), message)
    (cmd,) = shell.ran("--message")
    pairs = list(pairwise(cmd))
    assert ("--file", "src/agentic_daytrade_lab/shadow/settings.py") in pairs
    assert ("--file", "src/agentic_daytrade_lab/shadow/direction.py") in pairs
    assert ("--read", "docs/product/decisions/2027-01-01-sigma-2-touch-shadow.md") in pairs
    assert not any("constitution.py" in c or "direction_live.py" in c for c in cmd[:-1])
