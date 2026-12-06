"""Redaction, LLM JSON validation/retry, think-tag stripping, prompt files, embeddings."""

import pytest

from ai.contracts import LLMError
from ai.embeddings import FakeEmbedder
from ai.extract import CVExtraction
from ai.llm import FakeProvider, complete_json, extract_json, strip_think
from ai.prompts import available, load
from ai.redact import redact


def test_redact_removes_contact_details():
    text = ("Ana Demo\nana.demo@example.com | (613) 555-0142 | 123 Example Street, Ottawa, ON K1A 0B1\n"
            "Call +1 416-555-0199. Lives at Unit 4, 45 Sample Avenue West. SQL and Python.")
    out, counts = redact(text)
    assert "ana.demo@example.com" not in out and "555-0142" not in out and "416-555-0199" not in out
    assert "123 Example Street" not in out and "45 Sample Avenue" not in out and "K1A 0B1" not in out
    assert counts["email"] == 1 and counts["phone"] == 2 and counts["address"] == 2
    assert "SQL and Python" in out  # content survives


def test_invalid_json_retries_once_then_raises(session):
    provider = FakeProvider(script=["this is not json", '{"facts": "still wrong type"}'])
    with pytest.raises(LLMError, match="after 1 retry"):
        complete_json("cv_extract", {"cv_text": "x"}, CVExtraction, purpose="extract_cv", session=session,
                      provider=provider)
    assert provider.script == []  # exactly two attempts


def test_invalid_json_then_valid_on_retry(session):
    provider = FakeProvider(script=["oops", '{"facts": [{"kind": "skill", "value": "sql"}]}'])
    out = complete_json("cv_extract", {"cv_text": "x"}, CVExtraction, purpose="extract_cv", session=session,
                        provider=provider)
    assert out.facts[0].value == "sql"


def test_qwen_think_tags_are_stripped(session):
    reply = ('<think>The user wants JSON {"facts": []}... let me think</think>\n'
             '```json\n{"facts": [{"kind": "skill", "value": "python"}]}\n```')
    out = complete_json("cv_extract", {"cv_text": "x"}, CVExtraction, purpose="extract_cv", session=session,
                        provider=FakeProvider(script=[reply]))
    assert [f.value for f in out.facts] == ["python"]
    assert strip_think("leftover reasoning</think>{\"a\": 1}") == '{"a": 1}'
    assert extract_json('Sure! {"a": {"b": 2}} hope that helps') == {"a": {"b": 2}}


def test_every_prompt_family_loads_with_header_and_dont_know_rule():
    for name in ["cv_extract", "job_extract", "agent_system", "rag_answer", "judge_match", "judge_answer"]:
        p = load(name)  # latest version on disk (agent_system is at v2)
        assert p.version == str(available(name)[-1]) and p.header["name"] == name and "output_schema" in p.header
        assert "know" in p.system.lower()  # every prompt tells the model to say it doesn't know / not guess
        assert p.user_template.strip().endswith("only.")  # question/instruction last, after the document


def test_fake_embedder_is_deterministic_normalized_and_384d():
    e = FakeEmbedder()
    a, b = e.embed(["SQL and Power BI dashboards", "SQL and Power BI dashboards"])
    assert len(a) == 384 and a == b
    assert abs(sum(x * x for x in a) - 1.0) < 1e-6
