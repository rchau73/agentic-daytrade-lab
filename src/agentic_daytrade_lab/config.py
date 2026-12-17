"""Settings, read from the environment and `.env` (pydantic-settings)."""

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Provider = Literal["ollama", "groq", "gemini"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATL_", env_file=".env", extra="ignore")

    ollama_model: str = "qwen2.5-coder:7b"
    ollama_base_url: str = "http://localhost:11434"
    groq_model: str = "llama-3.3-70b-versatile"
    gemini_model: str = "gemini-2.5-flash"

    # The providers' own variable names, so the keys work with their other tools too.
    groq_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GROQ_API_KEY", "ATL_GROQ_API_KEY")
    )
    google_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GOOGLE_API_KEY", "ATL_GOOGLE_API_KEY")
    )

    # ADR 0004: cheap, frequent work runs locally; code-shaped work goes to the larger free models.
    light_providers: list[Provider] = ["ollama", "groq"]
    heavy_providers: list[Provider] = ["groq", "gemini", "ollama"]

    max_attempts: int = Field(default=3, ge=1, le=10)
