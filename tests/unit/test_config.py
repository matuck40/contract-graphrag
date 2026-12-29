"""The model settings (phase 16, Task 2): which provider a model belongs to,
and where the Anthropic key comes from. No .env is read here."""

import pytest
from pydantic import ValidationError

from contract_graphrag.config import Settings, provider


def settings(**values) -> Settings:
    return Settings(_env_file=None, openai_api_key="k", **values)


@pytest.fixture(autouse=True)
def no_model_variables(monkeypatch):
    # A developer's shell must not change what these tests see.
    for name in ("ANTHROPIC_API_KEY", "LLM_MODEL", "EXTRACTION_MODEL", "LLM_EFFORT", "LLM_MAX_TOKENS"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    "model, expected",
    [("claude-haiku-5-5", "anthropic"), ("claude-sonnet-5-6", "anthropic"), ("gpt-5.4-mini", "openai")],
)
def test_the_provider_follows_from_the_model_name(model, expected):
    assert provider(model) == expected


def test_the_agent_and_the_extraction_have_their_own_model():
    # No fallback: EXTRACTION_MODEL also names the folder of the graphs, so a
    # new model for the agent must not change which graphs are read.
    changed = settings(llm_model="gpt-5.4-mini")
    assert changed.extraction_model == "claude-haiku-5-5"


def test_the_anthropic_key_is_read_when_set(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    key = settings().anthropic_api_key
    assert key is not None and key.get_secret_value() == "secret"


def test_a_missing_or_empty_anthropic_key_is_none(monkeypatch):
    # None means "pass no key": the SDK then looks for an `ant auth login`
    # sign-in. An empty line in .env must mean the same as no line.
    assert settings().anthropic_api_key is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert settings().anthropic_api_key is None


def test_claude_effort_and_max_tokens_have_defaults_and_limits():
    assert (settings().llm_effort, settings().llm_max_tokens) == ("low", 16000)
    with pytest.raises(ValidationError):
        settings(llm_effort="lots")
    with pytest.raises(ValidationError):
        settings(llm_max_tokens=0)


@pytest.mark.parametrize("name", ["llm_model", "extraction_model"])
def test_an_empty_model_name_is_refused(name):
    # EXTRACTION_MODEL= would name the folder that holds every model's graphs.
    with pytest.raises(ValidationError):
        settings(**{name: ""})
