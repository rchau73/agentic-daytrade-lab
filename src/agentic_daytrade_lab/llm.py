"""Model routing by tier (ADR 0004).

A tier is an ordered list of providers: the first configured one answers,
the others are fallbacks (`Runnable.with_fallbacks`) when it errors, e.g. on a rate limit.
A cloud provider without an API key is left out; Ollama needs no key.
"""

from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.runnables import Runnable

from agentic_daytrade_lab.config import Provider, Settings

ChatRunnable = Runnable[Any, BaseMessage]


@dataclass(frozen=True)
class Models:
    """The two tiers the orchestrator's nodes call."""

    light: ChatRunnable  # triage, labels, summaries: many small calls
    heavy: ChatRunnable  # plans, code, conflict resolution: fewer, harder calls


def is_configured(provider: Provider, settings: Settings) -> bool:
    if provider == "groq":
        return settings.groq_api_key is not None
    if provider == "gemini":
        return settings.google_api_key is not None
    return True  # ollama: local, no key


def build_chat_model(provider: Provider, settings: Settings) -> BaseChatModel:
    # Imports stay local so a missing optional provider never breaks the others.
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.ollama_model, base_url=settings.ollama_base_url, temperature=0
        )
    if provider == "groq":
        from langchain_groq import ChatGroq

        assert settings.groq_api_key is not None
        return ChatGroq(model=settings.groq_model, api_key=settings.groq_api_key, temperature=0)
    from langchain_google_genai import ChatGoogleGenerativeAI

    assert settings.google_api_key is not None
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model, google_api_key=settings.google_api_key, temperature=0
    )


def build_tier(providers: list[Provider], settings: Settings) -> ChatRunnable:
    usable = [p for p in providers if is_configured(p, settings)]
    if not usable:
        raise ValueError(f"no configured provider among {providers}: set an API key or add ollama")
    primary, *fallbacks = (build_chat_model(p, settings) for p in usable)
    if not fallbacks:
        return primary
    return primary.with_fallbacks(fallbacks)


def build_models(settings: Settings) -> Models:
    return Models(
        light=build_tier(settings.light_providers, settings),
        heavy=build_tier(settings.heavy_providers, settings),
    )
