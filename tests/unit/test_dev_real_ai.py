"""scripts/dev.py --real-ai: refuses without a real model in the environment, never prints the key."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _dev():
    spec = importlib.util.spec_from_file_location("dev_script", ROOT / "scripts" / "dev.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("env", [{}, {"LLM_PROVIDER": "fake", "LLM_MODEL": "x", "LLM_API_KEY": "k"},
                                 {"LLM_PROVIDER": "openai_compat", "LLM_MODEL": "claude-haiku-5-5"}])
def test_refuses_without_a_real_model_and_key(monkeypatch, env):
    for k in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY", "LLM_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit) as e:
        _dev().real_ai_env()
    assert "wrapper" in str(e.value) and "--real-ai" in str(e.value)


def test_with_the_wrapper_env_it_switches_embeddings_and_anthropic_flags(monkeypatch, capsys):
    secret = "sk-test-not-real-0123456789"
    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.anthropic.com/v1")
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.delenv("LLM_JSON_MODE", raising=False)
    monkeypatch.delenv("LLM_SEND_TEMPERATURE", raising=False)
    dev = _dev()
    monkeypatch.setattr(dev.subprocess, "run", lambda *a, **k: type("P", (), {"returncode": 0})())
    monkeypatch.setattr(dev, "py", lambda: "python")  # CI has no .venv; the venv lookup is not what this test checks
    env = dev.real_ai_env()
    assert env["EMBED_PROVIDER"] == "fastembed"
    assert env["LLM_JSON_MODE"] == "false" and env["LLM_SEND_TEMPERATURE"] == "false"
    assert "LLM_API_KEY" not in env
    out = capsys.readouterr().out
    assert "claude-haiku-5-5" in out and secret not in out
