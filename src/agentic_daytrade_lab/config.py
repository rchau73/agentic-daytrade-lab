"""Settings, read from the environment and `.env` (pydantic-settings)."""

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Provider = Literal["ollama", "groq", "gemini"]
Embedder = Literal["model", "hashing"]

DEFAULT_WALL_HALF_WIDTH_PCT = 1.25
"""The owner's starting range around a wall, in percent (see `Settings.wall_half_width_pct`)."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ADL_", env_file=".env", extra="ignore")

    # One asset per bot (PRD v3.11): the Deribit currency whose options this bot reads.
    asset: str = "BTC"

    ollama_model: str = "qwen2.5-coder:7b"
    ollama_base_url: str = "http://localhost:11434"
    # Groq retired Llama 3.3 70B in 2026; gpt-oss-120b is its strongest open model now.
    groq_model: str = "openai/gpt-oss-120b"
    # An alias Google moves to its current free Flash model: gemini-2.5-flash was closed to new
    # users in 2026 ("no longer available"), which broke the coding agents' first runs.
    gemini_model: str = "gemini-flash-latest"
    # Coding only: a second Gemini model with its own free daily quota. The free tier allowed
    # gemini-flash-latest 20 requests a day (2026-12-17), about one Aider story.
    gemini_lite_model: str = "gemini-flash-lite-latest"

    # The providers' own variable names, so the keys work with their other tools too.
    groq_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GROQ_API_KEY", "ADL_GROQ_API_KEY")
    )
    google_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GOOGLE_API_KEY", "ADL_GOOGLE_API_KEY")
    )

    # ADR 0004: cheap, frequent work runs locally; code-shaped work goes to the larger free models.
    light_providers: list[Provider] = ["ollama", "groq"]
    heavy_providers: list[Provider] = ["groq", "gemini", "ollama"]

    max_attempts: int = Field(default=3, ge=1, le=10)

    # Run controls (#32). The WIP limit: cards the free agents hold In progress at once; the
    # board column is the lock, so a card is never picked twice.
    wip_limit: int = Field(default=2, ge=0, le=10)
    # Tokens (input + output, from each reply's usage metadata) one orchestrator run may spend,
    # and all runs together in one UTC day. A run at its budget stops before its next call.
    run_token_budget: int = Field(default=50_000, ge=0)
    day_token_budget: int = Field(default=1_000_000, ge=0)
    # Each provider's own daily quota, as JSON: {"groq": 200000}. A provider at its quota is
    # skipped in its tier until 00:00 UTC; one left out (Ollama, local) has none. Groq's free
    # tier allowed openai/gpt-oss-120b 200,000 tokens a day (2026-12); recheck before relying.
    provider_day_tokens: dict[Provider, int] = {"groq": 200_000}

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

    # The premium coding step (#31, ADR 0005): Claude Code headless after the free models fail.
    # Off until the owner turns it on: it spends the Claude subscription. At most this many runs
    # a UTC day (counted in .adl/checkpoints.sqlite); above it the card goes to Blocked and no
    # Claude call is made. A smaller model than the default, and a turn cap per run.
    premium_enabled: bool = False
    premium_runs_per_day: int = Field(default=2, ge=0)
    premium_model: str = "sonnet"
    premium_max_turns: int = Field(default=30, ge=1, le=200)

    # Langfuse traces (#32), off unless both keys are set; needs the `langfuse` extra.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"  # or a self-hosted Langfuse

    # The owner's starting rule (#11): a wall's range is the wall +/- 1.25 % (40,000 gives
    # 39,500-40,500), until study M1/M2 calibrates it. A percent, not a fraction.
    wall_half_width_pct: float = Field(default=DEFAULT_WALL_HALF_WIDTH_PCT, gt=0)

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
