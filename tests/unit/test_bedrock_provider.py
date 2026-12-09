"""BedrockProvider with botocore's Stubber: no network, no AWS credentials, no sleeping."""

import boto3
import pytest
from botocore.stub import Stubber

from ai import llm
from ai.contracts import LLMError, LLMRequest
from ai.extract import CVExtraction
from ai.llm import BedrockProvider, complete_json, make_provider
from backend.app.config import get_settings

GOOD = '{"facts": [{"kind": "skill", "value": "sql"}]}'


def _reply(blocks, in_tok=100, out_tok=40, stop="end_turn"):
    return {"output": {"message": {"role": "assistant", "content": blocks}}, "stopReason": stop,
            "usage": {"inputTokens": in_tok, "outputTokens": out_tok, "totalTokens": in_tok + out_tok},
            "metrics": {"latencyMs": 5}}


def _provider(monkeypatch, model="amazon.nova-micro-v1:0", **kw):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    client = boto3.client("bedrock-runtime", region_name="us-east-1", aws_access_key_id="x",
                          aws_secret_access_key="y")
    stub = Stubber(client)
    return BedrockProvider(model, "us-east-1", 30, client=client, **kw), stub


def _req(**kw):
    return LLMRequest(prompt_name="t", prompt_version="1", system="SYS", user="hello", **kw)


def test_text_reply_maps_request_and_usage(monkeypatch):
    p, stub = _provider(monkeypatch)
    expected = {"modelId": "amazon.nova-micro-v1:0", "system": [{"text": "SYS"}],
                "messages": [{"role": "user", "content": [{"text": "hello"}]}],
                "inferenceConfig": {"maxTokens": 8192, "temperature": 0.0}}
    stub.add_response("converse", _reply([{"text": "hi there"}], 1_000_000, 1_000_000), expected)
    with stub:
        r = p.complete(_req(temperature=0.0))
    assert (r.text, r.provider, r.input_tokens, r.output_tokens) == ("hi there", "bedrock", 1_000_000, 1_000_000)
    assert r.cost_usd == pytest.approx(0.035 + 0.14)


def test_cache_tokens_count_as_input(monkeypatch):
    p, stub = _provider(monkeypatch, model="global.amazon.ergo-1.0")
    reply = _reply([{"text": "ok"}], 4, 69)
    reply["usage"].update({"cacheReadInputTokens": 10, "cacheWriteInputTokens": 3037})
    stub.add_response("converse", reply)
    with stub:
        r = p.complete(_req())
    assert (r.input_tokens, r.output_tokens) == (3051, 69)


def test_json_instruction_reaches_the_model(monkeypatch):
    p, _ = _provider(monkeypatch)
    seen = {}

    class C:
        def converse(self, **kw):
            seen.update(kw)
            return _reply([{"text": GOOD}])

    p.client = C()
    p.complete(_req(json_schema={"type": "object"}))
    assert "one JSON object only" in seen["messages"][0]["content"][0]["text"]


def test_ergo_gets_no_temperature(monkeypatch):
    p, _ = _provider(monkeypatch, model="global.amazon.ergo-1.0")
    seen = {}

    class C:
        def converse(self, **kw):
            seen.update(kw)
            return _reply([{"text": "ok"}])

    p.client = C()
    p.complete(_req(temperature=0.0))
    assert "temperature" not in seen["inferenceConfig"] and seen["inferenceConfig"]["maxTokens"] == 8192


def test_reasoning_blocks_are_skipped(monkeypatch):
    p, stub = _provider(monkeypatch, model="global.amazon.ergo-1.0")
    stub.add_response("converse", _reply([
        {"reasoningContent": {"reasoningText": {"text": "thinking about it", "signature": "s"}}},
        {"text": "the answer"}]))
    with stub:
        r = p.complete(_req())
    assert r.text == "the answer" and "thinking" not in r.text


def test_only_reasoning_and_max_tokens_is_an_error(monkeypatch):
    p, stub = _provider(monkeypatch, model="global.amazon.ergo-1.0")
    stub.add_response("converse", _reply([{"reasoningContent": {"reasoningText": {"text": "..."}}}],
                                         stop="max_tokens"))
    with stub, pytest.raises(LLMError, match="max_tokens"):
        p.complete(_req())


def test_throttling_is_retried_with_backoff(monkeypatch):
    p, stub = _provider(monkeypatch)
    sleeps = []
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    stub.add_client_error("converse", "ThrottlingException", "Too many requests", 429)
    stub.add_client_error("converse", "ThrottlingException", "Too many requests", 429)
    stub.add_response("converse", _reply([{"text": "ok"}]))
    with stub:
        assert p.complete(_req()).text == "ok"
    assert sleeps == [1.0, 2.0]


def test_throttling_gives_up_after_max_retries(monkeypatch):
    p, stub = _provider(monkeypatch, max_retries=1)
    for _ in range(2):
        stub.add_client_error("converse", "ThrottlingException", "secret detail", 429)
    with stub, pytest.raises(LLMError) as e:
        p.complete(_req())
    assert str(e.value) == "bedrock: ThrottlingException"  # the code only, never the message


def test_other_client_errors_are_not_retried(monkeypatch):
    p, stub = _provider(monkeypatch)
    stub.add_client_error("converse", "ValidationException", "bad model", 400)
    with stub, pytest.raises(LLMError, match="ValidationException"):
        p.complete(_req())


def test_unknown_model_has_no_cost_unless_priced(monkeypatch):
    p, stub = _provider(monkeypatch, model="some.other-model")
    stub.add_response("converse", _reply([{"text": "x"}]))
    with stub:
        assert p.complete(_req()).cost_usd is None
    p2, _ = _provider(monkeypatch, model="some.other-model", price_in=2.0, price_out=10.0)
    assert p2._cost(1_000_000, 100_000) == pytest.approx(3.0)  # noqa: SLF001


def test_complete_json_logs_tokens_and_cost(monkeypatch, session):
    from sqlalchemy import select

    from backend.app.models import LLMCall

    monkeypatch.setenv("LLM_CACHE", "off")
    get_settings.cache_clear()
    llm.reset_call_stats()
    p, stub = _provider(monkeypatch, model="global.amazon.ergo-1.0")
    stub.add_response("converse", _reply([{"text": GOOD}], 2000, 500))
    with stub:
        out = complete_json("cv_extract", {"cv_text": "x"}, CVExtraction, purpose="extract_cv",
                            session=session, provider=p)
    assert out.facts[0].value == "sql"
    row = session.scalars(select(LLMCall)).one()
    assert (row.provider, row.model, row.input_tokens, row.output_tokens, row.ok) == \
        ("bedrock", "global.amazon.ergo-1.0", 2000, 500, True)
    stats = llm.call_stats()
    assert stats["cost_usd"] == pytest.approx((2000 * 1.0 + 500 * 3.0) / 1e6)
    get_settings.cache_clear()


def test_make_provider_reads_settings(monkeypatch):
    monkeypatch.setenv("BEDROCK_REGION", "us-east-1")
    monkeypatch.setenv("LLM_MODEL", "amazon.nova-micro-v1:0")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "y")
    get_settings.cache_clear()
    try:
        p = make_provider("bedrock")
        assert (p.name, p.model, p.region) == ("bedrock", "amazon.nova-micro-v1:0", "us-east-1")
        with pytest.raises(LLMError, match="LLM_MODEL"):
            BedrockProvider("", "us-east-1", 30, client=object())
    finally:
        get_settings.cache_clear()
