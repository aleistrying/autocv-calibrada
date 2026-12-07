"""The PII bench scorer (span matching, Wilson interval, rules spans) and the synthetic set's own consistency.

No extra package is needed: the Presidio, GLiNER and LLM arms are run by hand (docs/EXPERIMENTS.md, X23).
"""

import pytest

from ai.redact import parse_pii_json
from evals.datasets.pii.generate import generate
from evals.pii_bench import (
    caught,
    coverage,
    damaged,
    find_all,
    fixture_check,
    merge,
    score,
    spans_from_redaction,
    wilson,
)

TEXT = "Ana Demo | (613) 555-0142 | Toronto, ON | SQL"  # name 0-8, phone 11-25, city 28-39, skill 42-45


def test_a_span_is_caught_only_when_every_letter_and_digit_is_covered():
    phone = {"start": 11, "end": 25}
    assert caught(TEXT, phone, coverage(TEXT, [(11, 25, "phone")]))
    assert caught(TEXT, phone, coverage(TEXT, [(12, 25, "phone")]))  # the "(" decides nothing
    assert not caught(TEXT, phone, coverage(TEXT, [(11, 21, "phone")]))  # the last 4 digits leak
    name = {"start": 0, "end": 8}
    assert not caught(TEXT, name, coverage(TEXT, [(0, 3, "name")]))  # "Demo" is left behind
    assert caught(TEXT, name, coverage(TEXT, [(0, 3, "x"), (4, 8, "y")]))  # two pieces cover it


def test_a_must_keep_span_is_damaged_by_any_covered_letter():
    city = {"start": 28, "end": 39}
    assert not damaged(TEXT, city, coverage(TEXT, [(11, 25, "phone")]))
    assert damaged(TEXT, city, coverage(TEXT, [(28, 35, "address")]))
    assert not damaged(TEXT, city, coverage(TEXT, [(26, 28, "x")]))  # "| " only: no letter touched


def test_merge_joins_overlapping_and_touching_spans():
    assert merge([(5, 9, "a"), (0, 3, "b"), (3, 4, "c"), (8, 12, "d")]) == [(0, 4, "b"), (5, 12, "a")]


def test_score_counts_recall_damage_and_precision():
    row = {"id": "x", "text": TEXT,
           "pii": [{"start": 0, "end": 8, "label": "name", "variant": "header", "form": "plain"},
                   {"start": 11, "end": 25, "label": "phone"}],
           "keep": [{"start": 28, "end": 39, "kind": "city"}, {"start": 42, "end": 45, "kind": "skill"}]}
    s = score([row], {"x": [(0, 8, "name"), (28, 35, "address")]})
    assert s["recall"]["name"] == (1, 1) and s["recall"]["phone"] == (0, 1)
    assert s["recall_all"] == (1, 2)
    assert s["keep_damaged"]["city"] == (1, 1) and s["keep_damaged"]["skill"] == (0, 1)
    assert s["precision"] == (1, 2)  # one hit on the name, one on the city
    assert s["name_variants"]["header"] == (1, 1) and s["name_variants"]["form:plain"] == (1, 1)
    assert s["leaks"] == ["x phone/"]


def test_wilson_interval():
    lo, hi = wilson(45, 45)
    assert hi == 1.0 and 0.91 < lo < 0.93
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and 0.27 < hi < 0.29
    assert wilson(0, 0) == (0.0, 1.0)


def test_rules_spans_come_from_the_redacted_text():
    original = "Ana Demo\nana@example.com | Phone: 613 555 0142 | Ottawa, ON"
    redacted = "[NAME]\n[EMAIL] | Phone: [PHONE] | Ottawa, ON"
    spans = spans_from_redaction(original, redacted)
    assert [original[s:e] for s, e, _ in spans] == ["Ana Demo", "ana@example.com", "613 555 0142"]


def test_llm_reply_parsing_and_string_search():
    fenced = '```json\n{"pii": [{"type": "name", "text": "Ana"}]}\n```'
    assert parse_pii_json(fenced) == [{"type": "name", "text": "Ana"}]
    assert parse_pii_json('[{"type": "email", "text": "a@b.co"}]') == [{"type": "email", "text": "a@b.co"}]
    assert parse_pii_json("<think>x</think> none found") is None
    assert parse_pii_json('{"pii": [') is None
    assert find_all("Rust, R, Ruby", "R") == [(6, 7)]  # whole words only
    assert find_all("ANA DEMO", "Ana Demo") == [(0, 8)]  # any case when the exact case is missing


def test_fixture_check_finds_a_lost_skill():
    cv = {"id": "c", "text": "Ana Demo\nData Analyst | Ottawa, ON\nSKILLS\nSQL, Python\n",
          "facts": [["skill", "sql", None, None], ["skill", "python", None, None],
                    ["education", "bachelor", None, None]]}
    kept, total, lost = fixture_check([cv], {"c": [(0, 8, "name")]})
    assert (kept, total, lost) == (3, 3, [])
    kept, total, lost = fixture_check([cv], {"c": [(46, 52, "name")]})
    assert (kept, total) == (2, 3) and lost == ["c:python"]


@pytest.fixture(scope="module")
def dataset():
    return generate()


def test_every_planted_span_points_at_its_text(dataset):
    assert 40 <= len(dataset) <= 60
    for row in dataset:
        for span in row["pii"] + row["keep"]:
            assert row["text"][span["start"]:span["end"]] == span["text"], (row["id"], span)


def test_every_category_and_layout_is_planted(dataset):
    labels = {s["label"] for row in dataset for s in row["pii"]}
    assert labels == {"name", "email", "phone", "url", "handle", "address", "postal_code", "dob", "id_number"}
    assert {row["layout"] for row in dataset} == {"one_column", "two_column", "bullet_heavy", "compact",
                                                  "cover_letter"}


def test_committed_set_matches_the_generator(dataset):
    from evals.pii_bench import load_rows

    assert load_rows() == dataset
