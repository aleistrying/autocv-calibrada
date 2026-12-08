"""ai.llm.describe_ai: what the app's "AI: ..." line says, from the provider actually in use. No network."""

import pytest

from ai import llm
from backend.app.config import get_settings


@pytest.fixture
def provider_env(monkeypatch):
    def set_env(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        llm.get_provider.cache_clear()

    yield set_env
    get_settings.cache_clear()
    llm.get_provider.cache_clear()


def test_fake_is_the_offline_demo(provider_env):
    provider_env(LLM_PROVIDER="fake")
    assert llm.describe_ai() == {"provider": "fake", "model": "fake-rules-v1", "label": "offline demo",
                                 "sends_out": False}


def test_claude_through_the_openai_compatible_endpoint_is_named_by_family(provider_env):
    provider_env(LLM_PROVIDER="openai_compat", LLM_MODEL="claude-haiku-5-5", LLM_BASE_URL="https://api.example.test/v1",
                 LLM_API_KEY="not-a-real-key")
    info = llm.describe_ai()
    assert info["label"] == "Claude Haiku" and info["sends_out"] is True and info["model"] == "claude-haiku-5-5"
    assert "not-a-real-key" not in str(info)


def test_a_missing_key_that_falls_back_to_the_fake_says_so(provider_env):
    provider_env(LLM_PROVIDER="openai_compat", LLM_MODEL="claude-haiku-5-5", LLM_BASE_URL="https://api.example.test/v1",
                 LLM_API_KEY="", LLM_FAKE_WITHOUT_KEY="true")
    assert llm.describe_ai()["label"] == "offline demo"


def test_a_local_ollama_keeps_the_text_here(provider_env):
    provider_env(LLM_PROVIDER="ollama", LLM_MODEL="qwen3:4b", LLM_BASE_URL="http://localhost:11434")
    info = llm.describe_ai()
    assert info == {"provider": "ollama", "model": "qwen3:4b", "label": "qwen3:4b (local)", "sends_out": False}
