import pytest
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from agentic_daytrade_lab.config import Settings
from agentic_daytrade_lab.llm import build_tier, is_configured
from agentic_daytrade_lab.orchestrator.nodes import parse_reply
from agentic_daytrade_lab.orchestrator.state import Plan


def settings(**keys: str) -> Settings:
    return Settings(_env_file=None, **{k: SecretStr(v) for k, v in keys.items()})  # type: ignore[arg-type]


def test_cloud_providers_without_a_key_are_left_out(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    s = settings()
    assert is_configured("ollama", s)
    assert not is_configured("groq", s)
    tier = build_tier(["groq", "gemini", "ollama"], s)
    assert type(tier).__name__ == "ChatOllama"  # the only one left: no fallback wrapper


def test_configured_providers_become_fallbacks():
    s = settings(groq_api_key="k", google_api_key="k")
    tier = build_tier(["groq", "gemini", "ollama"], s)
    assert type(tier).__name__ == "RunnableWithFallbacks"
    assert [type(m).__name__ for m in tier.fallbacks] == ["ChatGoogleGenerativeAI", "ChatOllama"]


def test_a_tier_with_no_usable_provider_fails_loudly(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValueError, match="no configured provider"):
        build_tier(["groq"], settings())


@pytest.mark.parametrize(
    "text",
    [
        '{"steps": ["a"], "confidence": 0.9}',
        'Sure! Here it is:\n```json\n{"steps": ["a"], "confidence": 0.9}\n```',
        'Plan: {"steps": ["a"], "confidence": 0.9} hope it helps',
    ],
)
def test_parse_reply_accepts_what_small_models_write(text):
    assert parse_reply(AIMessage(content=text), Plan).steps == ["a"]


@pytest.mark.parametrize("text", ["", "no json", '{"steps": [], "confidence": 0.9}'])
def test_parse_reply_rejects_invalid_answers(text):
    with pytest.raises(ValueError):
        parse_reply(AIMessage(content=text), Plan)
