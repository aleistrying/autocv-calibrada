"""Provider hardening: cache on/off, cache key, retry message, think tags, llm_calls logging, openai_compat HTTP.

No network: openai_compat gets recorded replies through a monkeypatched `httpx.post`.
"""

import json

import httpx
import pytest
from sqlalchemy import select

from ai import llm
from ai.contracts import LLMError, LLMRequest, LLMResponse
from ai.extract import CVExtraction
from ai.llm import OllamaProvider, OpenAICompatProvider, build_request, complete_json, extract_json, strip_think
from backend.app.config import get_settings
from backend.app.models import LLMCall

SECRET = "Ana-Private-CV-Line-7731"  # stands in for CV content; must never reach llm_calls or an error message
GOOD = '{"facts": [{"kind": "skill", "value": "sql"}]}'


class RecordingProvider:
    """Non-fake provider (so the cache applies) that replays canned replies and records each request."""

    name = "stub"

    def __init__(self, replies: list[str], model: str = "stub-1"):
        self.replies = list(replies)
        self.model = model
        self.requests: list[LLMRequest] = []

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        return LLMResponse(text=self.replies.pop(0), provider=self.name, model=self.model,
                           input_tokens=10, output_tokens=5, latency_ms=3)


@pytest.fixture
def cache_env(monkeypatch, tmp_path):
    """A private cache folder and a way to flip LLM_CACHE; settings and the memory cache are reset after."""

    def set_cache(value: str) -> None:
        monkeypatch.setenv("LLM_CACHE", value)
        get_settings.cache_clear()

    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "cache"))
    set_cache("on")
    llm.clear_cache()
    yield set_cache
    llm.clear_cache()
    monkeypatch.undo()
    get_settings.cache_clear()


def _extract(provider, session, cv_text: str = SECRET):
    return complete_json("cv_extract", {"cv_text": cv_text}, CVExtraction, purpose="extract_cv",
                         session=session, provider=provider)


# ---------------------------------------------------------------- cache
def test_llm_cache_defaults_to_on():
    assert get_settings().LLM_CACHE == "on"


def test_cache_on_second_call_is_a_hit_without_calling_the_provider(session, cache_env):
    provider = RecordingProvider([GOOD])
    _extract(provider, session)
    out = _extract(provider, session)
    assert out.facts[0].value == "sql" and len(provider.requests) == 1
    assert len(list((get_settings().path(get_settings().LLM_CACHE_DIR)).glob("*.json"))) == 1


def test_cache_off_neither_reads_nor_writes(session, cache_env):
    provider = RecordingProvider([GOOD])
    _extract(provider, session)  # written while on

    cache_env("off")
    llm.clear_cache()
    provider = RecordingProvider([GOOD, GOOD])
    _extract(provider, session, cv_text="other cv")
    _extract(provider, session, cv_text="other cv")
    assert len(provider.requests) == 2  # never read, not even the entry written while on
    assert len(list(get_settings().path(get_settings().LLM_CACHE_DIR).glob("*.json"))) == 1  # nothing new written
    assert llm._memory_cache == {}


def test_cache_key_covers_provider_model_prompt_system_user_and_schema():
    req = build_request("cv_extract", {"cv_text": "x"}, CVExtraction)
    base = llm._cache_key(RecordingProvider([]), req)
    other_provider = RecordingProvider([])
    other_provider.name = "stub2"
    variants = [
        llm._cache_key(other_provider, req),
        llm._cache_key(RecordingProvider([], model="stub-2"), req),
        llm._cache_key(RecordingProvider([]), req.model_copy(update={"prompt_name": "job_extract"})),
        llm._cache_key(RecordingProvider([]), req.model_copy(update={"prompt_version": "2"})),
        llm._cache_key(RecordingProvider([]), req.model_copy(update={"system": req.system + "!"})),
        llm._cache_key(RecordingProvider([]), req.model_copy(update={"user": req.user + "!"})),
        llm._cache_key(RecordingProvider([]), req.model_copy(update={"json_schema": {"type": "object"}})),
    ]
    assert base == llm._cache_key(RecordingProvider([]), req)  # stable
    assert len({base, *variants}) == 8


# ---------------------------------------------------------------- retry + temperature
def test_retry_is_sent_once_with_the_validation_error_and_temperature_zero(session, cache_env):
    provider = RecordingProvider(['{"facts": "not a list"}', GOOD])
    out = _extract(provider, session)
    assert out.facts[0].value == "sql" and len(provider.requests) == 2
    first, retry = provider.requests
    assert first.temperature == 0 and retry.temperature == 0
    assert retry.user.startswith(first.user)
    assert "facts: Input should be a valid list" in retry.user  # field path + message, not just "1 error"


def test_invalid_twice_raises_after_exactly_one_retry(session, cache_env):
    provider = RecordingProvider(["no json here", '{"facts": 3}', GOOD])
    with pytest.raises(LLMError, match="after 1 retry"):
        _extract(provider, session)
    assert len(provider.requests) == 2 and provider.replies == [GOOD]


# ---------------------------------------------------------------- think tags
def test_unclosed_think_at_start_is_dropped_before_parsing():
    reply = ('<think>The user wants {"facts": []} maybe. I should list skills\n'
             '{"facts": [{"kind": "skill", "value": "sql"}]}')
    assert extract_json(reply) == {"facts": [{"kind": "skill", "value": "sql"}]}
    fenced = '<think>reasoning that never closes\n```json\n{"a": 1}\n```'
    assert extract_json(fenced) == {"a": 1}
    assert strip_think('<THINK>loud</THINK>{"a": 1}') == '{"a": 1}'
    assert strip_think('cut off reasoning</think>\n{"a": 1}') == '{"a": 1}'


# ---------------------------------------------------------------- llm_calls logging
def test_every_call_is_logged_with_metadata_only(session, cache_env):
    provider = RecordingProvider(["not json", GOOD])
    _extract(provider, session)  # one invalid attempt + one ok
    _extract(provider, session)  # cache hit

    class Failing(RecordingProvider):
        def complete(self, req):
            raise LLMError("stub: HTTP 500")

    with pytest.raises(LLMError):
        _extract(Failing([]), session, cv_text=SECRET + " again")

    rows = session.scalars(select(LLMCall).order_by(LLMCall.id)).all()
    assert [(r.ok, r.cache_hit) for r in rows] == [(False, False), (True, False), (True, True), (False, False)]
    assert rows[0].error.startswith("invalid_json:") and rows[3].error == "stub: HTTP 500"
    assert all(r.prompt_name == "cv_extract" and r.provider == "stub" and r.purpose == "extract_cv" for r in rows)
    for r in rows:
        values = " ".join(str(getattr(r, c.name)) for c in LLMCall.__table__.columns)
        assert SECRET not in values and "not json" not in values


# ---------------------------------------------------------------- openai_compat over mocked HTTP
def _mock_post(monkeypatch, status: int, payload, calls: list):
    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        request = httpx.Request("POST", url)
        if isinstance(payload, str):
            return httpx.Response(status, text=payload, request=request)
        return httpx.Response(status, json=payload, request=request)

    monkeypatch.setattr(llm.httpx, "post", fake_post)


def test_openai_compat_request_body_and_reply(monkeypatch):
    calls: list = []
    _mock_post(monkeypatch, 200, {"choices": [{"message": {"content": GOOD}}],
                                  "usage": {"prompt_tokens": 120, "completion_tokens": 30}}, calls)
    provider = OpenAICompatProvider("https://api.example.test/v1/", "sk-test-not-real", "small-model", 30)
    req = build_request("cv_extract", {"cv_text": "x"}, CVExtraction)
    resp = provider.complete(req)

    sent = calls[0]
    assert sent["url"] == "https://api.example.test/v1/chat/completions" and sent["timeout"] == 30
    assert sent["headers"] == {"Authorization": "Bearer sk-test-not-real"}
    assert sent["json"] == {
        "model": "small-model",
        "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}],
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
    }
    assert resp.text == GOOD and resp.input_tokens == 120 and resp.output_tokens == 30
    assert resp.provider == "openai_compat" and resp.model == "small-model"


def test_openai_compat_without_schema_sends_no_response_format(monkeypatch):
    calls: list = []
    _mock_post(monkeypatch, 200, {"choices": [{"message": {"content": "hi"}}]}, calls)
    provider = OpenAICompatProvider("https://api.example.test/v1", "", "m", 5)
    provider.complete(LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u"))
    assert "response_format" not in calls[0]["json"]
    assert calls[0]["headers"] == {"Authorization": "Bearer none"}


@pytest.mark.parametrize("status", [429, 500])
def test_openai_compat_http_error_becomes_short_llm_error(monkeypatch, status):
    req = build_request("cv_extract", {"cv_text": SECRET}, CVExtraction)
    # Some gateways echo the request back in the error body; none of it may reach the message.
    echo = json.dumps({"error": {"message": "rate limited", "echo": req.user, "key": "sk-test-not-real"}})
    _mock_post(monkeypatch, status, echo, [])
    provider = OpenAICompatProvider("https://api.example.test/v1", "sk-test-not-real", "m", 5)
    with pytest.raises(LLMError) as err:
        provider.complete(req)
    message = str(err.value)
    assert message == f"openai_compat: HTTP {status}"
    assert SECRET not in message and "sk-test-not-real" not in message


def test_openai_compat_bad_reply_shapes_become_llm_error(monkeypatch):
    provider = OpenAICompatProvider("https://api.example.test/v1", "k", "m", 5)
    req = LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u")
    _mock_post(monkeypatch, 200, "<html>proxy page</html>", [])
    with pytest.raises(LLMError, match="reply is not JSON"):
        provider.complete(req)
    _mock_post(monkeypatch, 200, {"choices": []}, [])
    with pytest.raises(LLMError, match="unexpected reply shape"):
        provider.complete(req)


def test_openai_compat_network_error_becomes_llm_error(monkeypatch):
    def refuse(url, **kwargs):
        raise httpx.ConnectError("connection refused", request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", refuse)
    with pytest.raises(LLMError, match="openai_compat: ConnectError"):
        OpenAICompatProvider("http://localhost:1/v1", "k", "m", 5).complete(
            LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u"))


def test_ollama_adds_no_think_for_qwen3_only(monkeypatch):
    calls: list = []
    _mock_post(monkeypatch, 200, {"message": {"content": "{}"}}, calls)
    req = LLMRequest(prompt_name="p", prompt_version="1", system="sys", user="u")
    OllamaProvider("", "qwen3:1.7b", 5).complete(req)
    OllamaProvider("", "llama3.2:3b", 5).complete(req)
    assert calls[0]["url"] == "http://localhost:11434/api/chat"
    assert calls[0]["json"]["messages"][0]["content"] == "sys\n/no_think"
    assert calls[1]["json"]["messages"][0]["content"] == "sys"
    assert calls[0]["json"]["options"]["temperature"] == 0.0


@pytest.mark.parametrize("base", ["", "http://localhost:11434/v1", "http://ollama:11434/v1/", "http://ollama:11434"])
def test_ollama_uses_the_native_api_with_a_context_size(monkeypatch, base):
    """The OpenAI-compatible endpoint ignores num_ctx, so Ollama's 4096 default would cut long postings."""
    calls: list = []
    _mock_post(monkeypatch, 200, {"message": {"content": '{"a": 1}'}, "prompt_eval_count": 900,
                                  "eval_count": 12}, calls)
    req = LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u", json_schema={"type": "object"})
    out = OllamaProvider(base, "qwen3:8b", 5, num_ctx=8192).complete(req)
    assert calls[0]["url"].endswith(":11434/api/chat") and "/v1" not in calls[0]["url"]
    body = calls[0]["json"]
    assert body["options"]["num_ctx"] == 8192 and body["stream"] is False and body["format"] == "json"
    assert out.text == '{"a": 1}' and out.input_tokens == 900 and out.output_tokens == 12


@pytest.mark.parametrize(("think", "sent"), [("false", False), ("FALSE ", False), ("true", True), ("auto", None)])
def test_ollama_think_setting_is_sent_in_the_payload(monkeypatch, think, sent):
    """X12: qwen3 left on its default reasons for minutes before the JSON; think=false turns that off."""
    calls: list = []
    _mock_post(monkeypatch, 200, {"message": {"content": "{}"}}, calls)
    req = LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u", json_schema={"type": "object"})
    OllamaProvider("", "qwen3:8b", 5, think=think).complete(req)
    body = calls[0]["json"]
    if sent is None:
        assert "think" not in body
    else:
        assert body["think"] is sent


def test_ollama_think_defaults_to_false_and_make_provider_reads_the_setting(monkeypatch):
    calls: list = []
    _mock_post(monkeypatch, 200, {"message": {"content": "{}"}}, calls)
    req = LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u")
    assert type(get_settings()).model_fields["LLM_THINK"].default == "false"
    OllamaProvider("", "qwen3:8b", 5).complete(req)
    monkeypatch.setenv("LLM_THINK", "true")
    get_settings.cache_clear()
    try:
        llm.make_provider("ollama", "qwen3:8b").complete(req)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert calls[0]["json"]["think"] is False and calls[1]["json"]["think"] is True


def test_ollama_rejects_an_unknown_think_value():
    with pytest.raises(LLMError, match="LLM_THINK"):
        OllamaProvider("", "qwen3:8b", 5, think="maybe")


def test_ollama_still_strips_a_think_block_if_the_model_writes_one_anyway():
    """Fallback: an older Ollama ignores `think` and the reasoning lands in the content."""
    assert extract_json('<think>long reasoning {"x": 0}</think>\n{"a": 1}') == {"a": 1}


def test_ollama_warns_when_the_prompt_fills_the_context(monkeypatch, caplog):
    _mock_post(monkeypatch, 200, {"message": {"content": "{}"}, "prompt_eval_count": 4096}, [])
    req = LLMRequest(prompt_name="p", prompt_version="1", system="s", user="secret posting text")
    with caplog.at_level("WARNING", logger="calibrada.llm"):
        OllamaProvider("", "qwen3:8b", 5, num_ctx=4096).complete(req)
    assert "LLM_NUM_CTX" in caplog.text and "secret posting text" not in caplog.text


def test_ollama_errors_are_status_only(monkeypatch):
    _mock_post(monkeypatch, 500, {"error": "echo of the prompt"}, [])
    with pytest.raises(LLMError, match=r"^ollama: HTTP 500$"):
        OllamaProvider("", "qwen3:8b", 5).complete(LLMRequest(prompt_name="p", prompt_version="1", system="s",
                                                              user="u"))


def test_openai_compat_can_omit_json_mode_and_temperature(monkeypatch):
    """Some compatible endpoints (Anthropic's) reject response_format json_object and temperature."""
    calls: list = []
    _mock_post(monkeypatch, 200, {"choices": [{"message": {"content": '{"ok": true}'}}]}, calls)
    req = LLMRequest(prompt_name="p", prompt_version="1", system="s", user="u", json_schema={"type": "object"})
    OpenAICompatProvider("https://api.example.test/v1", "k", "m", 5).complete(req)
    OpenAICompatProvider("https://api.example.test/v1", "k", "m", 5, json_mode=False,
                         send_temperature=False).complete(req)
    assert calls[0]["json"]["response_format"] == {"type": "json_object"} and "temperature" in calls[0]["json"]
    assert "response_format" not in calls[1]["json"] and "temperature" not in calls[1]["json"]
