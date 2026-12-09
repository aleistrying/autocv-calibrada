"""docs/slides/demo/serve.py --real-ai: bedrock needs no API key, and the embedder follows EMBED_PROVIDER."""

import importlib.util
from pathlib import Path

import pytest

SERVE = Path(__file__).resolve().parents[2] / "docs" / "slides" / "demo" / "serve.py"


@pytest.fixture
def serve():
    spec = importlib.util.spec_from_file_location("demo_serve", SERVE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _env(monkeypatch, **kw):
    for k in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY", "BEDROCK_REGION", "EMBED_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    for k, v in kw.items():
        monkeypatch.setenv(k, v)


def test_bedrock_needs_no_key_and_names_model_and_region(serve, monkeypatch):
    _env(monkeypatch, LLM_PROVIDER="bedrock", LLM_MODEL="amazon.nova-micro-v1:0", BEDROCK_REGION="us-east-1")
    line = serve.check_real_ai()
    assert "amazon.nova-micro-v1:0" in line and "us-east-1" in line and "fastembed" in line


def test_embedder_follows_embed_provider(serve, monkeypatch):
    _env(monkeypatch, LLM_PROVIDER="bedrock", LLM_MODEL="m", EMBED_PROVIDER="bedrock_titan")
    assert "bedrock_titan" in serve.check_real_ai() and serve.embed_provider() == "bedrock_titan"
    _env(monkeypatch, EMBED_PROVIDER="fake")
    assert serve.embed_provider() == "fastembed"  # --real-ai never uses the fake embedder


def test_openai_compat_still_demands_a_key(serve, monkeypatch):
    _env(monkeypatch, LLM_PROVIDER="openai_compat", LLM_MODEL="m")
    with pytest.raises(SystemExit):
        serve.check_real_ai()
