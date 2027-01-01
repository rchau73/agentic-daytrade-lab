import pytest
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from agentic_daytrade_lab.config import Provider, Settings
from agentic_daytrade_lab.llm import build_tier, is_configured
from agentic_daytrade_lab.orchestrator.nodes import parse_reply
from agentic_daytrade_lab.orchestrator.state import Plan


def settings(**keys: str) -> Settings:
    return Settings(_env_file=None, **{k: SecretStr(v) for k, v in keys.items()})  # type: ignore[arg-type]


def test_cloud_providers_without_a_key_are_left_out(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    s = settings()
    assert is_configured("ollama", s)
    assert not is_configured("gemini", s)
    tier = build_tier(["gemini", "ollama"], s)
    assert type(tier).__name__ == "ChatOllama"  # the only one left: no fallback wrapper


def test_configured_providers_become_fallbacks():
    s = settings(google_api_key="k")
    tier = build_tier(["gemini", "ollama"], s)
    assert type(tier).__name__ == "RunnableWithFallbacks"
    assert type(tier.runnable.bound).__name__ == "ChatGoogleGenerativeAI"
    assert [type(m.bound).__name__ for m in tier.fallbacks] == ["ChatOllama"]


def test_the_heavy_tier_is_gemini_flash_then_flash_lite():
    s = settings(google_api_key="k")
    tier = build_tier(s.heavy_providers, s)
    assert tier.runnable.bound.model.endswith(s.gemini_model)
    assert [m.bound.model.split("/")[-1] for m in tier.fallbacks] == [s.gemini_lite_model]
    assert not is_configured("gemini-lite", settings())  # no Google key, no Flash-Lite either


def test_a_tier_with_no_usable_provider_fails_loudly(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="no configured provider"):
        build_tier(["gemini"], settings())


def test_the_default_tiers_are_free_tiers_only():
    # ADR 0011: Ollama (local) and Gemini's free tier; Claude Code is the premium step, not a tier.
    s = settings()
    assert s.light_providers == ["ollama"]
    assert s.heavy_providers == ["gemini", "gemini-lite"]  # Ollama: light work only
    assert s.provider_day_tokens == {}
    assert set(Provider.__args__) == {"ollama", "gemini", "gemini-lite"}


def test_an_old_env_naming_a_removed_provider_still_loads(monkeypatch, caplog):
    # An .env copied from the old .env.example: the bot and the CLIs must still read their settings.
    monkeypatch.setenv("ADL_LIGHT_PROVIDERS", '["ollama","groq"]')
    monkeypatch.setenv("ADL_HEAVY_PROVIDERS", '["groq","gemini","ollama"]')
    monkeypatch.setenv("ADL_PROVIDER_DAY_TOKENS", '{"groq":200000}')
    with caplog.at_level("WARNING"):
        s = settings()
    assert s.light_providers == ["ollama"]
    assert s.heavy_providers == ["gemini", "ollama"]  # what the old .env named, less Groq
    assert s.provider_day_tokens == {}
    assert "removed (ADR 0011)" in caplog.text


@pytest.mark.parametrize(
    "text",
    [
        '{"steps": ["a"], "confidence": 0.9}',
        'Sure! Here it is:\n```json\n{"steps": ["a"], "confidence": 0.9}\n```',
        'Plan: {"steps": ["a"], "confidence": 0.9} hope it helps',
        '```\n{"steps": ["a"], "confidence": 0.9}\n```',
    ],
)
def test_parse_reply_accepts_what_small_models_write(text):
    assert parse_reply(AIMessage(content=text), Plan).steps == ["a"]


def test_parse_reply_keeps_a_code_block_inside_a_step():
    # gpt-oss-120b (2026-12-17): a step held ```python, and the inner fence was taken
    # for the answer, failing 3 of 4 valid plans.
    text = (
        '{"steps": ["Add a guard:", "```python", "if not trades:", "    continue", "```",'
        ' "add a test"], "confidence": 0.9}'
    )
    assert parse_reply(AIMessage(content=text), Plan).steps[1] == "```python"
    fenced = f"```json\n{text}\n```"
    assert parse_reply(AIMessage(content=fenced), Plan).steps[-1] == "add a test"


@pytest.mark.parametrize("text", ["", "no json", '{"steps": [], "confidence": 0.9}'])
def test_parse_reply_rejects_invalid_answers(text):
    with pytest.raises(ValueError):
        parse_reply(AIMessage(content=text), Plan)


def test_gemini_is_built_with_temperature_zero():
    # An alias (gemini-flash-latest) would otherwise get the client's default of 0.7.
    from agentic_daytrade_lab.llm import build_chat_model

    model = build_chat_model("gemini", settings(google_api_key="test-key"))
    assert getattr(model, "temperature", None) == 0


def test_a_failing_provider_is_logged_before_the_fallback_answers(caplog):
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    from agentic_daytrade_lab.llm import LogFailure

    class Retired(FakeListChatModel):
        def _call(self, *args: object, **kwargs: object) -> str:
            raise ValueError("model_not_found")

    primary = Retired(responses=[""]).with_config(callbacks=[LogFailure("gemini")])
    tier = primary.with_fallbacks([FakeListChatModel(responses=["ok"])])
    with caplog.at_level("WARNING"):
        assert tier.invoke("hi").content == "ok"
    assert "gemini failed, trying the next provider: model_not_found" in caplog.text


def test_the_default_gemini_model_is_the_moving_alias():
    assert settings().gemini_model == "gemini-flash-latest"


def test_parse_reply_reads_a_reply_made_of_content_blocks():
    # Gemini 3 replies with a list of blocks; its Python repr is not JSON.
    blocks = [{"type": "text", "text": '{"steps": ["a"], "confidence": 0.9}'}]
    assert parse_reply(AIMessage(content=blocks), Plan).steps == ["a"]
