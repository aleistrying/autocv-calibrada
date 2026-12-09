"""The optional second pass of ai.redact (REDACT_SECOND_PASS=llm): a tiny local model lists names the rules
missed. The model is replaced by a stub here; the one live test runs only with REDACT_LIVE_TEST=1 and a local
Ollama that has the model (it loads ~600 MB). All text is synthetic."""

import json
import os

import pytest

from ai import redact as R
from backend.app.config import get_settings

CV = ("SENIOR DATA ANALYST\nPriya Nair\nHamilton, ON\n\nSKILLS\nPython, Julia, Tableau\n\n"
      "Priya Nair led the dashboard rebuild.")  # no sign-off: the rules can't find a name below a job title


def reply(*names: str, kind: str = "name") -> str:
    return json.dumps({"pii": [{"type": kind, "text": n} for n in names]})


@pytest.fixture
def second_pass(monkeypatch):
    monkeypatch.setenv("REDACT_SECOND_PASS", "llm")
    get_settings.cache_clear()
    yield
    monkeypatch.setenv("REDACT_SECOND_PASS", "off")
    get_settings.cache_clear()


def test_off_by_default_never_calls_a_model(monkeypatch):
    monkeypatch.delenv("REDACT_SECOND_PASS", raising=False)
    get_settings.cache_clear()
    monkeypatch.setattr(R, "_ask_local_model", lambda text: pytest.fail("the model was called"))
    out, counts = R.redact(CV)
    assert "Priya Nair" in out  # the rules miss a name below a job title: the gap the second pass closes
    assert counts["name"] == 0


def test_names_the_model_finds_are_removed_and_counted(second_pass, monkeypatch):
    seen = []
    monkeypatch.setattr(R, "_ask_local_model", lambda text: seen.append(text) or reply("Priya Nair"))
    out, counts = R.redact(CV)
    assert "Priya" not in out and "Nair" not in out and counts["name"] == 2
    assert "Hamilton, ON" in out and "Python, Julia, Tableau" in out


def test_the_model_only_sees_the_rules_output(second_pass, monkeypatch):
    seen = []
    monkeypatch.setattr(R, "_ask_local_model", lambda text: seen.append(text) or reply())
    R.redact("Ana Demo\nData Analyst\nana.demo@example.com | (613) 555-0142\n")
    assert "example.com" not in seen[0] and "555" not in seen[0] and "[EMAIL]" in seen[0]


def test_only_names_whole_words_and_never_tags(monkeypatch):
    ask = lambda text: json.dumps({"pii": [  # noqa: E731
        {"type": "email", "text": "Hamilton"}, {"type": "name", "text": "R"}, {"type": "name", "text": "[NAME]"},
        {"type": "name", "text": "Nair"}, {"type": "name", "text": "Not In Text"}]})
    out, n = R.second_pass_names("Nair uses R and Rust in Hamilton. [NAME]", ask=ask)
    assert out == "[NAME] uses R and Rust in Hamilton. [NAME]" and n == 1


@pytest.mark.parametrize("bad", ["not json", '{"pii": [', "<think>...</think>"])
def test_invalid_replies_leave_the_text_alone(bad):
    assert R.second_pass_names("Priya Nair", ask=lambda text: bad) == ("Priya Nair", 0)


def test_a_dead_server_fails_open(caplog):
    def boom(text):
        raise ConnectionError("refused")

    out, n = R.second_pass_names("Priya Nair", ask=boom)
    assert (out, n) == ("Priya Nair", 0)
    assert "ConnectionError" in caplog.text and "Priya" not in caplog.text  # the error type, never the text


def _local_model_ready() -> bool:
    if os.environ.get("REDACT_LIVE_TEST") != "1":
        return False
    try:
        import httpx

        tags = httpx.get("http://localhost:11434/api/tags", timeout=1).json()["models"]
    except Exception:  # noqa: BLE001 - no server: skip
        return False
    return any(m["name"] == get_settings().REDACT_LLM_MODEL for m in tags)


@pytest.mark.skipif(not _local_model_ready(), reason="needs REDACT_LIVE_TEST=1 and a local Ollama with the model")
def test_live_tiny_model_removes_a_name_below_a_job_title(second_pass):
    out, counts = R.redact(CV)
    assert "Nair" not in out and counts["name"] >= 1
    assert "Python, Julia, Tableau" in out


# ---- production fail-safe: Ollama down or slow -> rules-only, nothing leaves, health says so
def test_unreachable_ollama_falls_back_to_rules_only(second_pass, monkeypatch, caplog):
    import httpx

    R._down_until = 0.0
    urls = []

    def post(url, **kw):
        urls.append(url)
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("REDACT_LLM_BASE_URL", "http://ollama:11434")
    get_settings.cache_clear()
    with caplog.at_level("WARNING"):
        out, counts = R.redact(CV)
    assert counts["name"] == 0 and "Priya Nair" in out  # rules-only result
    assert urls == ["http://ollama:11434/api/chat"]  # the only host contacted
    assert any("skipped: ConnectError" in r.message for r in caplog.records)
    assert "Priya" not in caplog.text  # a count/type only, never text
    # the failure pauses the pass: the next CV does not wait or call again
    R.redact(CV)
    assert len(urls) == 1
    R._down_until = 0.0
    get_settings.cache_clear()


def test_timeout_setting_is_passed_and_default_is_short(second_pass, monkeypatch):
    import httpx

    R._down_until = 0.0
    seen = {}

    def post(url, json=None, timeout=None):
        seen["timeout"] = timeout
        seen["keep_alive"] = json["keep_alive"]
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.delenv("REDACT_LLM_TIMEOUT_S", raising=False)
    get_settings.cache_clear()
    out, counts = R.redact(CV)
    assert seen == {"timeout": 8, "keep_alive": "24h"} and counts["name"] == 0
    R._down_until = 0.0


def test_health_reports_redaction_mode(monkeypatch):
    import httpx

    monkeypatch.setenv("REDACT_SECOND_PASS", "off")
    get_settings.cache_clear()
    assert R.redaction_mode() == "rules"
    monkeypatch.setenv("REDACT_SECOND_PASS", "llm")
    get_settings.cache_clear()

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [{"name": "qwen2.5:0.5b"}]}

    monkeypatch.setattr(httpx, "get", lambda *a, **k: Resp())
    assert R.redaction_mode() == "rules+llm"

    def down(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", down)
    assert R.redaction_mode() == "rules (llm unavailable)"
    monkeypatch.setenv("REDACT_SECOND_PASS", "off")
    get_settings.cache_clear()


# ---- provider selection: ollama (local) or bedrock (own account); nothing else, never a fallback
def test_bedrock_provider_is_used_when_configured_and_ollama_is_not_touched(second_pass, monkeypatch):
    import httpx

    R._down_until = 0.0
    R._bedrock_provider = None
    monkeypatch.setenv("REDACT_LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("REDACT_LLM_MODEL", "ca.amazon.nova-lite-v1:0")
    monkeypatch.setenv("REDACT_BEDROCK_REGION", "ca-central-1")
    get_settings.cache_clear()
    calls = []

    class Client:
        def converse(self, **kw):
            calls.append(kw)
            return {"output": {"message": {"content": [{"text": reply("Priya Nair")}]}},
                    "usage": {"inputTokens": 100, "outputTokens": 10}}

    from ai import llm

    made = []
    real = llm.BedrockProvider

    def factory(model, region, timeout_s, **kw):
        made.append((model, region, timeout_s))
        return real(model, region, timeout_s, client=Client(), **kw)

    monkeypatch.setattr(llm, "BedrockProvider", factory)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("ollama was called"))
    out, counts = R.redact(CV)
    assert "Priya" not in out and counts["name"] == 2
    assert made == [("ca.amazon.nova-lite-v1:0", "ca-central-1", 8)]
    assert calls[0]["modelId"] == "ca.amazon.nova-lite-v1:0"
    assert R.redaction_mode() == "rules+llm"
    assert R.warm_second_pass() is False  # no paid warm-up call
    R._bedrock_provider = None
    get_settings.cache_clear()


def test_bedrock_error_fails_closed_to_rules_only_without_trying_ollama(second_pass, monkeypatch, caplog):
    import httpx

    R._down_until = 0.0
    R._bedrock_provider = None
    monkeypatch.setenv("REDACT_LLM_PROVIDER", "bedrock")
    get_settings.cache_clear()

    def boom(*a, **k):
        raise RuntimeError("AccessDenied")

    monkeypatch.setattr(R, "_ask_bedrock", boom)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("fell back to ollama"))
    with caplog.at_level("WARNING"):
        out, counts = R.redact(CV)
    assert counts["name"] == 0 and "Priya Nair" in out
    assert R.redaction_mode() == "rules (llm unavailable)"
    assert "Priya" not in caplog.text
    R._down_until = 0.0
    get_settings.cache_clear()


def test_unknown_provider_sends_nothing(second_pass, monkeypatch):
    import httpx

    R._down_until = 0.0
    monkeypatch.setenv("REDACT_LLM_PROVIDER", "openai")
    get_settings.cache_clear()
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("sent"))
    monkeypatch.setattr(R, "_ask_bedrock", lambda *a, **k: pytest.fail("sent"))
    out, counts = R.redact(CV)
    assert counts["name"] == 0 and R.redaction_mode() == "rules (llm unavailable)"
    R._down_until = 0.0
    get_settings.cache_clear()
