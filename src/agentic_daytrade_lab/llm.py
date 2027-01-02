"""Model routing by tier (ADR 0004; free tiers only, ADR 0011).

A tier is an ordered list of providers: the first configured one answers,
the others are fallbacks (`Runnable.with_fallbacks`) when it errors, e.g. on a rate limit.
A cloud provider without an API key is left out; Ollama needs no key.
"""

import logging
import warnings
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.runnables import Runnable

from agentic_daytrade_lab.config import Provider, Settings

if TYPE_CHECKING:
    from agentic_daytrade_lab.orchestrator.budget import Meter

ChatRunnable = Runnable[Any, BaseMessage]

log = logging.getLogger(__name__)


class LogFailure(BaseCallbackHandler):
    """Say when a provider fails, so a fallback never hides it (a retired model went unseen)."""

    def __init__(self, provider: Provider) -> None:
        self.provider = provider

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        log.warning("%s failed, trying the next provider: %s", self.provider, error)


@dataclass(frozen=True)
class Models:
    """The two tiers the orchestrator's nodes call."""

    light: ChatRunnable  # triage, labels, summaries: many small calls
    heavy: ChatRunnable  # plans, code, conflict resolution: fewer, harder calls


def is_configured(provider: Provider, settings: Settings) -> bool:
    if provider.startswith("gemini"):  # gemini, gemini-lite: the same Google key
        return settings.google_api_key is not None
    return True  # ollama: local, no key


def model_id(provider: Provider, settings: Settings) -> str:
    """The model a provider calls: the name its quota is counted under."""
    if provider == "ollama":
        return settings.ollama_model
    return settings.gemini_lite_model if provider == "gemini-lite" else settings.gemini_model


def build_chat_model(provider: Provider, settings: Settings) -> BaseChatModel:
    # Imports stay local so a missing optional provider never breaks the others.
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.ollama_model, base_url=settings.ollama_base_url, temperature=0
        )
    from langchain_google_genai import ChatGoogleGenerativeAI

    assert settings.google_api_key is not None
    # Temperature 0 for repeatable plans. Models with fixed sampling (Gemini 2.5 and later)
    # ignore it and the client warns on every call; that one warning is silenced. Without a
    # value, an alias such as gemini-flash-latest would get the client's default of 0.7.
    warnings.filterwarnings("ignore", message=".*uses fixed sampling defaults.*")
    return ChatGoogleGenerativeAI(
        model=model_id(provider, settings), google_api_key=settings.google_api_key, temperature=0
    )


def build_tier(
    providers: list[Provider], settings: Settings, meter: "Meter | None" = None
) -> ChatRunnable:
    """The tier's configured providers, in order, the later ones as fallbacks.

    With a `meter` (#32) every call checks the run's and the day's token budget first, a
    provider at its daily quota is skipped, and each reply's tokens are recorded.
    """
    usable = [p for p in providers if is_configured(p, settings)]
    if not usable:
        raise ValueError(f"no configured provider among {providers}: set an API key or add ollama")
    if meter is None and len(usable) == 1:
        return build_chat_model(usable[0], settings)
    models = [build_chat_model(p, settings).with_config(callbacks=[LogFailure(p)]) for p in usable]
    if meter is not None:
        keys: dict[str, str] = {
            p: model_id(p, settings) for p in usable
        }  # the daily-quota skip's names
        return meter.tier(list(zip(usable, models, strict=True)), keys)
    primary, *fallbacks = models
    return primary.with_fallbacks(fallbacks)


def build_models(settings: Settings, meter: "Meter | None" = None) -> Models:
    return Models(
        light=build_tier(settings.light_providers, settings, meter),
        heavy=build_tier(settings.heavy_providers, settings, meter),
    )
