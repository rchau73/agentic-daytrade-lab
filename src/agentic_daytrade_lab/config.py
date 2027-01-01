"""Settings, read from the environment and `.env` (pydantic-settings)."""

import logging
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from agentic_daytrade_lab.trading.quiet_days import YearEndWindow

# Free tiers only (ADR 0011): Groq was removed on 2026-12-31, its free tier asking for a paid plan.
Provider = Literal["ollama", "gemini", "gemini-lite"]
# Providers that are gone: an old `.env` that still names one loses it, with a warning, rather
# than failing every command that reads the settings (the bot included).
REMOVED_PROVIDERS = frozenset({"groq"})
Embedder = Literal["model", "hashing"]

log = logging.getLogger(__name__)

# The half-widths of a wall's range, in percent, by type of day (#99; narrowed by the owner on
# 2026-12-18, #139), until the volatility study (E5 M2) calibrates them. See `data.wall_range`;
# `adl-walls ranges set` overrides them at runtime (`data.range_widths`).
DEFAULT_WALL_HALF_WIDTH_PCT_QUIET = 0.10
DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL = 0.20
DEFAULT_WALL_HALF_WIDTH_PCT_HIGH = 0.30

# NYSE full-day closures (no early closes), 2026 and 2027, as published on
# https://www.nyse.com/markets/hours-calendars (checked 2026-12-18). The macro sessions follow the
# US market. Add 2028 before it starts.
NYSE_HOLIDAYS: tuple[date, ...] = (
    date(2026, 1, 1),  # New Year's Day
    date(2026, 1, 19),  # Martin Luther King, Jr. Day
    date(2026, 2, 16),  # Washington's Birthday
    date(2026, 4, 3),  # Good Friday
    date(2026, 5, 25),  # Memorial Day
    date(2026, 6, 19),  # Juneteenth
    date(2026, 7, 3),  # Independence Day (observed)
    date(2026, 9, 7),  # Labor Day
    date(2026, 11, 26),  # Thanksgiving Day
    date(2026, 12, 25),  # Christmas Day
    date(2027, 1, 1),  # New Year's Day
    date(2027, 1, 18),  # Martin Luther King, Jr. Day
    date(2027, 2, 15),  # Washington's Birthday
    date(2027, 3, 26),  # Good Friday
    date(2027, 5, 31),  # Memorial Day
    date(2027, 6, 18),  # Juneteenth (observed)
    date(2027, 7, 5),  # Independence Day (observed)
    date(2027, 9, 6),  # Labor Day
    date(2027, 11, 25),  # Thanksgiving Day
    date(2027, 12, 24),  # Christmas Day (observed)
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ADL_", env_file=".env", extra="ignore")

    # One asset per bot (PRD v3.11): the Deribit currency whose options this bot reads.
    asset: str = "BTC"

    ollama_model: str = "qwen2.5-coder:7b"
    ollama_base_url: str = "http://localhost:11434"
    # An alias Google moves to its current free Flash model: gemini-2.5-flash was closed to new
    # users in 2026 ("no longer available"), which broke the coding agents' first runs.
    gemini_model: str = "gemini-flash-latest"
    # Coding only: a second Gemini model with its own free daily quota. The free tier allowed
    # gemini-flash-latest 20 requests a day (2026-12-17), about one Aider story.
    gemini_lite_model: str = "gemini-flash-lite-latest"

    # The providers' own variable names, so the keys work with their other tools too.
    google_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GOOGLE_API_KEY", "ADL_GOOGLE_API_KEY")
    )

    # ADR 0004: cheap, frequent work runs locally. Plans and reviews go to Google's free tier
    # only, Flash then Flash-Lite (its own, larger daily quota): the local 7B model failed every
    # coding run it had (the owner, 2027-01-01; ADR 0011).
    light_providers: list[Provider] = ["ollama"]
    heavy_providers: list[Provider] = ["gemini", "gemini-lite"]

    max_attempts: int = Field(default=3, ge=1, le=10)

    # Run controls (#32). The WIP limit: cards the free agents hold In progress at once; the
    # board column is the lock, so a card is never picked twice.
    wip_limit: int = Field(default=2, ge=0, le=10)
    # The scheduler starts no card while the 5-minute load average is over this, or while the
    # bot's guard says busy (a trade open, the price at a wall): the owner, 2026-12-28.
    schedule_max_load: float = Field(default=8.0, gt=0)
    # Tokens (input + output, from each reply's usage metadata) one orchestrator run may spend,
    # and all runs together in one UTC day. A run at its budget stops before its next call.
    run_token_budget: int = Field(default=50_000, ge=0)
    day_token_budget: int = Field(default=1_000_000, ge=0)
    # Each provider's own daily quota, as JSON: {"gemini": 200000}. A provider at its quota is
    # skipped in its tier until 00:00 UTC; one left out (Ollama, local) has none.
    provider_day_tokens: dict[Provider, int] = {}

    @field_validator("light_providers", "heavy_providers", "provider_day_tokens", mode="before")
    @classmethod
    def _drop_removed_providers(cls, value: Any) -> Any:
        """Leave out a removed provider (Groq, ADR 0011) an old `.env` still names, and say so."""
        if isinstance(value, list):
            gone = [p for p in value if p in REMOVED_PROVIDERS]
            value = [p for p in value if p not in REMOVED_PROVIDERS]
        elif isinstance(value, dict):
            gone = [p for p in value if p in REMOVED_PROVIDERS]
            value = {p: v for p, v in value.items() if p not in REMOVED_PROVIDERS}
        else:
            return value
        if gone:
            log.warning("%s removed (ADR 0011): left out of the settings", ", ".join(gone))
        return value

    # The monitor's top bar (#30): its OWN read-only testnet key (scope account:read), under these
    # exact names (no ADL_ prefix). Never the trading key (DERIBIT_CLIENT_ID/SECRET): the monitor
    # does not read those. Only DERIBIT_ENV=testnet connects for now: live is a later decision.
    deribit_read_client_id: SecretStr | None = Field(
        default=None, validation_alias="DERIBIT_READ_CLIENT_ID"
    )
    deribit_read_client_secret: SecretStr | None = Field(
        default=None, validation_alias="DERIBIT_READ_CLIENT_SECRET"
    )
    deribit_env: str | None = Field(default=None, validation_alias="DERIBIT_ENV")

    # The bot's trading key (#100): its own Deribit sub-account, under these exact names (no ADL_
    # prefix). Only the execution client reads it, and only with DERIBIT_ENV=testnet; it is sent
    # inside the WebSocket's auth message, never in a URL or a log.
    deribit_client_id: SecretStr | None = Field(default=None, validation_alias="DERIBIT_CLIENT_ID")
    deribit_client_secret: SecretStr | None = Field(
        default=None, validation_alias="DERIBIT_CLIENT_SECRET"
    )
    # The monitor's Times & Trades and DOM (#102): Deribit's raw channels (every trade and book
    # change as it happens) need an authorized connection, and the market data must be
    # mainnet's. A Deribit key works only in its own environment, so the testnet key above can
    # never be used for this: it takes a separate mainnet read-only key (no read_write scope),
    # under these exact names, and ADL_FLOW_RAW=true. Without both, the flow stays on the
    # public 100 ms channels.
    flow_raw: bool = False
    # How many days the raw flow (every book change and trade, #102) is kept (PRD v3.27, #240):
    # the retention service deletes older days. The disk guard (data.disk) deletes the oldest
    # sooner when the data volume runs under 5 GB free.
    raw_flow_days: int = Field(default=90, ge=1)
    deribit_mainnet_read_client_id: SecretStr | None = Field(
        default=None, validation_alias="DERIBIT_MAINNET_READ_CLIENT_ID"
    )
    deribit_mainnet_read_client_secret: SecretStr | None = Field(
        default=None, validation_alias="DERIBIT_MAINNET_READ_CLIENT_SECRET"
    )

    # The premium coding step (#31, ADR 0005): Claude Code headless after the free models fail.
    # On by default, the third step after Gemini Flash and Flash-Lite (the owner, 2027-01-01).
    # It spends the Claude subscription, so at most this many runs a UTC day (counted in
    # .adl/checkpoints.sqlite); above it the card goes to Blocked and no Claude call is made.
    # ADL_PREMIUM_ENABLED=false turns it off. A smaller model than the default, a turn cap per run.
    premium_enabled: bool = True
    premium_runs_per_day: int = Field(default=2, ge=0)
    premium_model: str = "sonnet"
    premium_max_turns: int = Field(default=30, ge=1, le=200)
    # Rounds inside one premium run: a change that fails the checks gets their output once more.
    premium_rounds: int = Field(default=2, ge=1, le=5)

    # Langfuse traces (#32), off unless both keys are set; needs the `langfuse` extra.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"  # or a self-hosted Langfuse

    # A wall's range is the wall +/- a percent set by the UTC day's type (#99): quiet (weekend,
    # holiday), normal, high (Friday, the month's last business day, the monthly expiry). 40,000
    # gives 39,960-40,040 / 39,920-40,080 / 39,880-40,120. Percents, not fractions. A valid
    # `<root>/settings/wall_ranges.json` (`adl-walls ranges set`) overrides these three.
    wall_half_width_pct_quiet: float = Field(default=DEFAULT_WALL_HALF_WIDTH_PCT_QUIET, gt=0)
    wall_half_width_pct_normal: float = Field(default=DEFAULT_WALL_HALF_WIDTH_PCT_NORMAL, gt=0)
    wall_half_width_pct_high: float = Field(default=DEFAULT_WALL_HALF_WIDTH_PCT_HIGH, gt=0)
    # The quiet days besides weekends, as JSON: ADL_HOLIDAYS='["2026-12-25", "2027-01-01"]'.
    holidays: list[date] = Field(default_factory=lambda: list(NYSE_HOLIDAYS))
    # Half size on quiet days (#214, PRD v3.25 C2): weekends, the holidays above and this yearly
    # window of UTC days, inclusive, MM-DD..MM-DD (it may wrap the new year).
    year_end_window: str = "12-24..01-01"

    @field_validator("year_end_window")
    @classmethod
    def _valid_window(cls, value: str) -> str:
        return str(YearEndWindow.parse(value))

    # RAG corpus (E6, #22). "model" is the local sentence-transformers model below; "hashing" is
    # the dependency-free bag of words the tests use, for a machine without PyTorch.
    rag_embedder: Embedder = "model"
    rag_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    rag_index_path: Path = Path("data/rag/qdrant")  # Qdrant local mode; data/ is not committed
    rag_top_k: int = Field(default=5, ge=1, le=50)
    # Below this cosine similarity a chunk is not cited, and a question with no chunk above it is
    # "not in the corpus". 0.3 for all-MiniLM-L6-v2: the golden questions' best chunks scored 0.35
    # to 0.78, off-topic questions at most 0.29 (2026-12-18). A starting value, to recalibrate
    # when the corpus or the model changes. The hashing embedder uses its own (rag.service).
    rag_min_score: float = Field(default=0.3, ge=-1, le=1)

    # Pullback slices (#222, PRD v3.25 E4 §3): off, shadow (journalled with `shadow: true`, never
    # an order) or live (the slice is placed). Live since PRD v3.36 (2026-12-27, the owner's word,
    # `decisions/2026-12-27-pullback-slices-live.md`), with the re-entries' RSI table at EMA 9.
    pullback_slices: Literal["off", "shadow", "live"] = "live"
    # The range edge as the first target of the continuation pullbacks, in shadow (PRD v3.43,
    # decision 2026-12-28): journaled beside the live trade, never an order. False: not run.
    edge_exit_shadow: bool = True
    # The direction shadows "sigma defence" and "phase A" (PRD v3.48, decision 2026-12-30):
    # journaled beside each live decision, never an order. False: not run (the sigma distance and
    # the Wyckoff phase are still recorded with every decision).
    direction_shadows: bool = True
    # The 1DTE walls in shadow (PRD v3.50, decision 2026-12-31): the playbook on the next day's
    # expiry's walls (`data/walls_1dte/`), journaled beside each live decision, never an order.
    dte1_shadow: bool = True
