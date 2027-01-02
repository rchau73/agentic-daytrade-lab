"""Token budgets (#32): how much one run, one day and one provider may spend.

Every model reply carries LangChain's usage metadata (input + output tokens). The `Meter` wraps
the tiers (`llm.build_models(..., meter=...)`) and, around each call:
- before it: a run at its budget, or a day at its budget, stops with `BudgetExceeded` and the
  call is never made; a provider at its own daily quota raises `QuotaExhausted`, which the
  tier's fallbacks catch, so the next provider answers (ADR 0004: Ollama, local, has no quota);
- after it: the reply's tokens are written to the ledger;
- when the provider refuses for its **daily** quota (Google's free tier: requests per day per
  model), the model is skipped until the quota resets, by every run and every tier, Aider's
  included (`quota_skip_until`, the `adl_quota_skips` table; the owner, 2027-01-02).

A run is the LangGraph thread (`dev-31-…`, `issue-31`): its id reaches the model call through
the config LangGraph passes to every node. Days are UTC dates.

The ledger is a table in the checkpoint database (`.adl/checkpoints.sqlite`), so the spend
survives restarts like the runs themselves.
"""

import logging
import re
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from langchain_core.messages import BaseMessage
from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda

from agentic_daytrade_lab.orchestrator.comment import ORCHESTRATOR_TAG

log = logging.getLogger(__name__)

ChatRunnable = Runnable[Any, BaseMessage]
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_day(when: datetime) -> date:
    """The UTC date of `when`: the day a token is counted in, wherever the machine is."""
    return when.astimezone(UTC).date()


@dataclass(frozen=True)
class Budget:
    run_tokens: int  # one run (one LangGraph thread)
    day_tokens: int  # all runs together, one UTC day
    provider_day_tokens: Mapping[str, int]  # a provider's own daily quota; absent: none


class BudgetExceeded(Exception):
    """A run or the day reached its token budget; no further call is made.

    Not a transient error: LangGraph's RetryPolicy does not retry it, so it leaves the graph.
    """

    def __init__(self, run_id: str, reason: str, spend: Mapping[str, int]) -> None:
        super().__init__(reason)
        self.run_id = run_id
        self.reason = reason
        self.spend = dict(spend)


class QuotaExhausted(Exception):
    """A provider reached its daily quota: the tier's next provider answers instead."""


# --- a provider's daily quota (the owner, 2027-01-02) --------------------------------------------

# Google's words for a daily cap: the quota id `GenerateRequestsPerDayPerProjectPerModel-FreeTier`
# and "requests per day limit exceeded"; Aider's feedback keeps `DAILY_QUOTA` (`quota_note`).
DAILY_QUOTA = "daily quota"
_DAILY = re.compile(r"PerDay|per day|daily quota", re.IGNORECASE)
# How long the provider says to wait: `'retryDelay': '15154s'` or "retry in 4h12m34.4s".
_RETRY_DELAY = re.compile(r"retryDelay['\"]?\s*:\s*['\"](\d+(?:\.\d+)?)s")
_RETRY_IN = re.compile(r"retry in (?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?", re.IGNORECASE)
_RETRY_S = re.compile(r"retry in (\d+) s\b")
GOOGLE_RESET = ZoneInfo("America/Los_Angeles")  # Google's free quotas reset at midnight Pacific


def daily_quota(text: str) -> bool:
    """True when a provider's error says its daily quota is spent (not a per-minute limit)."""
    return bool(_DAILY.search(text))


def retry_after(text: str) -> timedelta | None:
    """The wait the provider names, or None when it names none."""
    if m := _RETRY_DELAY.search(text):
        return timedelta(seconds=float(m.group(1)))
    if m := _RETRY_S.search(text):
        return timedelta(seconds=int(m.group(1)))
    for m in _RETRY_IN.finditer(text):
        h, mins, secs = m.groups()
        if h or mins or secs:
            return timedelta(hours=int(h or 0), minutes=int(mins or 0), seconds=float(secs or 0))
    return None


def quota_skip_until(text: str, now: datetime) -> datetime | None:
    """Until when to skip a model after this error: None unless it is a daily quota.

    The provider's own wait when it names one, else Google's reset (midnight Pacific). Pure.
    """
    if not daily_quota(text):
        return None
    if wait := retry_after(text):
        return now + wait
    local = now.astimezone(GOOGLE_RESET)
    midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time())
    return midnight.replace(tzinfo=GOOGLE_RESET).astimezone(UTC)


def quota_note(text: str) -> str:
    """`daily quota, retry in 15154 s` for Aider's feedback, so the caller can skip the model."""
    if not daily_quota(text):
        return ""
    wait = retry_after(text)
    return DAILY_QUOTA + (f", retry in {round(wait.total_seconds())} s" if wait else "")


def quota_key(model: str) -> str:
    """One name per model for both paths: `gemini/gemini-flash-latest` (Aider) and
    `gemini-flash-latest` (the planner) share Google's quota."""
    return model.split("/", 1)[-1]


class Ledger:
    """Tokens spent, one row per model call, in the checkpoint database.

    One connection is shared by the developer agents' threads, so a lock serialises it.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.lock = threading.Lock()
        with self.lock, self.conn:
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS adl_token_usage ("
                " at TEXT NOT NULL, day TEXT NOT NULL, run_id TEXT NOT NULL,"
                " provider TEXT NOT NULL, tokens INTEGER NOT NULL)"
            )
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS adl_budget_stops ("
                " at TEXT NOT NULL, run_id TEXT NOT NULL, reason TEXT NOT NULL)"
            )
            # Claude Code runs (#31): the premium step's daily cap counts these rows.
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS adl_premium_runs ("
                " at TEXT NOT NULL, day TEXT NOT NULL, run_id TEXT NOT NULL)"
            )
            # A model at its daily quota, skipped until `until` (ISO, UTC).
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS adl_quota_skips ("
                " at TEXT NOT NULL, model TEXT NOT NULL, until TEXT NOT NULL)"
            )

    def record_skip(self, model: str, until: datetime, when: datetime) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO adl_quota_skips VALUES (?, ?, ?)",
                (when.isoformat(), quota_key(model), until.astimezone(UTC).isoformat()),
            )

    def skipped_until(self, model: str, now: datetime) -> datetime | None:
        """When the model's daily quota resets, if it is skipped at `now`."""
        with self.lock:
            row = self.conn.execute(
                "SELECT MAX(until) FROM adl_quota_skips WHERE model = ?", (quota_key(model),)
            ).fetchone()
        if not row or row[0] is None:
            return None
        until = datetime.fromisoformat(str(row[0]))
        return until if until > now else None

    def record(self, run_id: str, provider: str, tokens: int, when: datetime) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO adl_token_usage VALUES (?, ?, ?, ?, ?)",
                (when.isoformat(), utc_day(when).isoformat(), run_id, provider, tokens),
            )

    def record_stop(self, run_id: str, reason: str, when: datetime) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO adl_budget_stops VALUES (?, ?, ?)", (when.isoformat(), run_id, reason)
            )

    def record_premium(self, run_id: str, when: datetime) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO adl_premium_runs VALUES (?, ?, ?)",
                (when.isoformat(), utc_day(when).isoformat(), run_id),
            )

    def premium_runs(self, day: date) -> int:
        """Claude Code runs started on one UTC day."""
        with self.lock:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM adl_premium_runs WHERE day = ?", (day.isoformat(),)
            ).fetchone()
        return int(row[0])

    def run_spend(self, run_id: str) -> dict[str, int]:
        """Tokens per provider spent by one run, on any day."""
        return self._sum("run_id = ?", (run_id,))

    def day_spend(self, day: date) -> dict[str, int]:
        """Tokens per provider spent by all runs on one UTC day."""
        return self._sum("day = ?", (day.isoformat(),))

    def _sum(self, where: str, args: tuple[str, ...]) -> dict[str, int]:
        with self.lock:
            rows = self.conn.execute(
                f"SELECT provider, SUM(tokens) FROM adl_token_usage WHERE {where} "
                "GROUP BY provider ORDER BY provider",
                args,
            ).fetchall()
        return {provider: int(total) for provider, total in rows}

    def daily(self, first: date, last: date) -> list[tuple[str, str, int, int]]:
        """(day, provider, tokens, runs) for each day in [first, last], oldest first."""
        with self.lock:
            rows = self.conn.execute(
                "SELECT day, provider, SUM(tokens), COUNT(DISTINCT run_id) FROM adl_token_usage"
                " WHERE day BETWEEN ? AND ? GROUP BY day, provider ORDER BY day, provider",
                (first.isoformat(), last.isoformat()),
            ).fetchall()
        return [(d, p, int(t), int(r)) for d, p, t, r in rows]

    def stops(self, first: date, last: date) -> list[tuple[str, str, str]]:
        """(at, run id, reason) of each run stopped by a budget in [first, last]."""
        end = (last + timedelta(days=1)).isoformat()
        with self.lock:
            rows = self.conn.execute(
                "SELECT at, run_id, reason FROM adl_budget_stops WHERE at >= ? AND at < ?"
                " ORDER BY at",
                (first.isoformat(), end),
            ).fetchall()
        return [(str(a), str(r), str(why)) for a, r, why in rows]


def run_id_of(config: RunnableConfig) -> str:
    """The LangGraph thread a model call belongs to; `unattached` outside a graph run."""
    thread = (config.get("configurable") or {}).get("thread_id")
    thread = thread or (config.get("metadata") or {}).get("thread_id")
    return str(thread) if thread else "unattached"


def total(spend: Mapping[str, int]) -> int:
    return sum(spend.values())


def describe(spend: Mapping[str, int]) -> str:
    """`51,200 tokens (gemini 40,000 · ollama 11,200)`."""
    parts = " · ".join(f"{p} {t:,}" for p, t in sorted(spend.items()))
    return f"{total(spend):,} tokens" + (f" ({parts})" if parts else "")


class Meter:
    """Checks the budgets before each model call and records the tokens after it."""

    def __init__(self, ledger: Ledger, budget: Budget, clock: Clock = utc_now) -> None:
        self.ledger, self.budget, self.clock = ledger, budget, clock

    # --- the checks ---------------------------------------------------------------------------

    def check_run(self, run_id: str) -> None:
        """Raise `BudgetExceeded` when this run or today has spent its budget."""
        spend = self.ledger.run_spend(run_id)
        if total(spend) >= self.budget.run_tokens:
            self._stop(
                run_id,
                f"this run spent {describe(spend)} of its {self.budget.run_tokens:,} budget",
                spend,
            )
        day = utc_day(self.clock())
        today = self.ledger.day_spend(day)
        if total(today) >= self.budget.day_tokens:
            self._stop(
                run_id,
                f"the agents spent {describe(today)} on {day} (UTC) of the daily "
                f"{self.budget.day_tokens:,} budget",
                spend,
            )

    def day_left(self) -> int:
        """Tokens left in today's budget (0 when spent): the scheduler starts nothing at 0."""
        return max(0, self.budget.day_tokens - total(self.ledger.day_spend(utc_day(self.clock()))))

    def check_provider(self, provider: str) -> None:
        """Raise `QuotaExhausted` when the provider has spent its own daily quota."""
        quota = self.budget.provider_day_tokens.get(provider)
        if quota is None:
            return
        spent = self.ledger.day_spend(utc_day(self.clock())).get(provider, 0)
        if spent >= quota:
            log.warning("%s spent %s of its %s daily tokens: skipped", provider, spent, quota)
            raise QuotaExhausted(f"{provider} reached its daily quota ({spent:,} of {quota:,})")

    def _stop(self, run_id: str, reason: str, spend: Mapping[str, int]) -> None:
        self.ledger.record_stop(run_id, reason, self.clock())
        log.warning("run %s stopped: %s", run_id, reason)
        raise BudgetExceeded(run_id, reason, spend)

    # --- the wrappers -------------------------------------------------------------------------

    def check_skip(self, key: str) -> None:
        """Raise `QuotaExhausted` while the model is skipped for its provider's daily quota."""
        if until := self.ledger.skipped_until(key, self.clock()):
            log.warning("%s: daily quota reached, skipped until %s", key, until.isoformat())
            raise QuotaExhausted(f"{key} reached its daily quota: skipped until {until:%H:%M} UTC")

    def provider(self, name: str, model: ChatRunnable, key: str | None = None) -> ChatRunnable:
        """One provider of a tier: skipped at its quota, its tokens recorded after each reply.

        `key` names the model for the daily-quota skip (`quota_key`); the provider's name when
        None. An error that says the daily quota is spent records the skip, then goes on to the
        tier's next provider as any error does.
        """
        key = key or name

        def call(messages: Any, config: RunnableConfig) -> BaseMessage:
            self.check_provider(name)
            self.check_skip(key)
            try:
                reply = model.invoke(messages, config)
            except Exception as err:
                now = self.clock()
                if until := quota_skip_until(str(err), now):
                    self.ledger.record_skip(key, until, now)
                    log.warning("%s: daily quota reached, skipped until %s", key, until)
                raise
            usage = getattr(reply, "usage_metadata", None) or {}
            self.ledger.record(
                run_id_of(config), name, int(usage.get("total_tokens", 0)), self.clock()
            )
            return reply

        return RunnableLambda(call, name=f"metered-{name}")

    def tier(
        self,
        providers: Sequence[tuple[str, ChatRunnable]],
        keys: Mapping[str, str] | None = None,
    ) -> ChatRunnable:
        """A tier: the run's budget checked once, then the providers in order as fallbacks.

        `keys`: each provider's model, for the daily-quota skip (`quota_key`).
        """
        keys = keys or {}
        metered = [self.provider(name, model, keys.get(name)) for name, model in providers]
        primary, *fallbacks = metered
        chain: ChatRunnable = primary.with_fallbacks(fallbacks) if fallbacks else primary

        def call(messages: Any, config: RunnableConfig) -> BaseMessage:
            self.check_run(run_id_of(config))
            return chain.invoke(messages, config)

        return RunnableLambda(call, name="budget")


def budget_comment(error: BudgetExceeded, header: str) -> str:
    """The comment that blocks a card over budget: the spend, and the agent mark and tag.

    `header` starts with the agent mark (🤖), and the tag ends it, so the poller never reads it
    as the owner's answer although it is posted with the owner's account.
    """
    return (
        f"{header} — stopped: token budget reached.\n\n"
        f"Run `{error.run_id}`: {error.reason}. Spent by this run: {describe(error.spend)}. "
        "No further model call was made. Raise the budget (`ADL_RUN_TOKEN_BUDGET`, "
        "`ADL_DAY_TOKEN_BUDGET`) or split the story, then move the card back to Ready."
        f"\n\n{ORCHESTRATOR_TAG}"
    )
