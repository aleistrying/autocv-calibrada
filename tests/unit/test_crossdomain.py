"""Cross-profession dataset and eval: title groups, the non-Canadian switch, weak labels and the summary math.

Runs offline on the committed fixture (evals/fixtures/crossdomain): no network, no LLM, no GPU. The assertions
avoid specific strong / possible outcomes, because the thresholds are tuned elsewhere."""

import json

import pytest

from evals import crossdomain as xd
from ingest import diverse
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource


@pytest.mark.parametrize("title,group", [
    ("Registered Nurse (RN) - Telehealth", "nurse"),
    ("Psychiatric Nurse Practitioner", "nurse"),
    ("Primary Care Physician (Evenings)", "physician"),
    ("Psychiatrist", "physician"),
    ("Licensed Clinical Social Worker (LCSW) - Part-Time", "psychology"),
    ("Affiliate Psychologist", "psychology"),
    ("Research Scientist, Neuroscience", "research_science"),
    ("Senior Accountant II", "accounting"),
    ("2026-2027 Math Teacher", "teaching"),
    ("Electrician (Launch Pad) - Night Shift", "skilled_trades"),
    ("CNC Machinist", "skilled_trades"),
    ("Sr. Supply Chain Planner", "supply_chain"),
    ("Freight Dispatcher", "supply_chain"),
    # Not a profession group: office, software or sales work that only borrows the word.
    ("Senior Software Engineer, Supply Chain Platform", None),
    ("Account Executive, Healthcare", None),
    ("Data Scientist", None),
    ("Environmental Health & Safety Specialist", None),
    ("Physician Assistant", None),
    ("AI Tutor, Math - Temporary", None),
    ("Sr. Counsel, Commercial", None),
])
def test_classify_title(title, group):
    assert diverse.classify_title(title) == group


def test_select_dedupes_titles_and_caps_per_board_round_robin():
    rows = [{"board": "a", "group": "nurse", "company": "A", "title": f"Nurse {n} (Site {i})"}
            for n in ("RN", "LPN", "Educator") for i in range(3)]
    rows += [{"board": "b", "group": "nurse", "company": "B", "title": "Nurse RN"}]
    kept = diverse.select(rows, per_board_cap=2, per_group_cap=3)
    assert [(r["board"], r["title"]) for r in kept] == [("a", "Nurse RN (Site 0)"), ("b", "Nurse RN"),
                                                         ("a", "Nurse LPN (Site 0)")]


def _gh(location):
    return {"jobs": [{"id": 1, "title": "Registered Nurse", "location": {"name": location}, "content": "<p>x</p>",
                      "absolute_url": "https://example.com/1", "updated_at": "2026-12-01T00:00:00+00:00"}]}


def test_adapters_keep_other_countries_only_when_asked():
    get = lambda url, params=None: _gh("Austin, TX, USA")  # noqa: E731
    assert list(GreenhouseSource("t", get_json=get).fetch()) == []
    assert len(list(GreenhouseSource("t", get_json=get, canada_only=False).fetch())) == 1
    lever = [{"id": "x", "text": "Nurse", "categories": {"location": "Denver, CO, USA"}, "descriptionPlain": "x"}]
    assert list(LeverSource("c", get_json=lambda url, params=None: lever).fetch()) == []
    assert len(list(LeverSource("c", get_json=lambda url, params=None: lever, canada_only=False).fetch())) == 1


def test_fetch_replays_saved_payloads_without_network(tmp_path):
    from datetime import date

    from ingest.sources import archive

    day = date(2026, 12, 6)
    archive.saver("greenhouse:t", day, tmp_path / "raw")(_gh("Remote - USA"))
    rows, report = diverse.fetch(tmp_path, [{"kind": "greenhouse", "token": "t", "company": "T"}], day=day,
                                 replay=True)
    assert report["total"] == 1 and report["groups"] == {"nurse": 1}
    line = json.loads((tmp_path / "postings.jsonl").read_text().splitlines()[0])
    assert line["group"] == "nurse" and line["board"] == "greenhouse:t" and "requirements" not in line


def test_every_persona_has_a_cv_and_a_known_group():
    specs = diverse.persona_specs()
    assert len({s["group"] for s in specs}) >= 6
    for s in specs:
        assert s["group"] in diverse.GROUP_NAMES
        assert (diverse.PERSONAS_DIR / s["cv"]).is_file()
        assert s["hard_constraints"] == [] and s["locations"] == []


def test_kind_of():
    assert xd.kind_of("nurse", "nurse") == "same"
    assert xd.kind_of("nurse", "physician") == xd.kind_of("physician", "nurse") == "adjacent"
    assert xd.kind_of("psychology", "supply_chain") == "cross"


def pair(kind, scorer, shown=None):
    return xd.PairResult(persona="p", persona_group="g", posting_id=1, posting_group="h", kind=kind, fit=0.5,
                         scorer_label=scorer, shown_label=shown or scorer, title="t", company="c", must_coverage=None)


def test_summarize_counts_false_strong_on_cross_and_recall_on_same():
    pairs = [pair("cross", "strong", "not"), pair("cross", "possible"), pair("cross", "not"), pair("cross", "not"),
             pair("same", "strong"), pair("same", "not"), pair("adjacent", "strong")]
    s = xd.summarize(pairs, "scorer")
    assert s["cross"] == 4 and s["same"] == 2 and s["adjacent"] == 1
    assert s["false_strong_cross"] == 1 and s["false_strong_rate_cross"] == 0.25
    assert s["false_possible_or_strong_rate_cross"] == 0.5
    assert s["same_recall"] == 0.5 and s["same_strong_rate"] == 0.5
    assert s["distribution"] == {"strong": 3, "possible": 1, "not": 3}
    assert xd.summarize(pairs, "shown")["false_strong_cross"] == 0  # a FAIL gate hid it in the feed
    assert xd.summarize([pair("same", "strong")], "scorer")["false_strong_rate_cross"] is None


def test_fixture_run_scores_every_persona_against_every_posting(capsys):
    xd.main([])
    out = capsys.readouterr().out
    assert "False strong rate on cross-group pairs" in out and "**total** | cross | 22 |" in out
    pairs, scorer = xd.run(xd.FIXTURE_DIR / "postings.jsonl", xd.FIXTURE_DIR / "personas.jsonl")
    assert len(pairs) == 30 and scorer
    assert {p.kind for p in pairs} == {"same", "adjacent", "cross"}
    assert all(p.shown_label == "not" or p.shown_label == p.scorer_label for p in pairs)


@pytest.mark.parametrize("title", ["Sr Phlebotomist - Rockville, MD", "In-Clinic Behavior Technician (RBT)"])
def test_state_abbreviations_and_clinical_technicians_are_not_matched(title):
    assert diverse.classify_title(title) not in ("physician", "skilled_trades")


def test_lenient_requirements_cleans_what_the_strict_schema_rejects(monkeypatch):
    import ai.llm

    reply = {"must_skills": ["triage", 3], "education_min": "Bachelor's degree", "years_experience_min": "2+",
             "evidence": {"must_skills": ["a", "b"], "years_experience_min": "2+ years"}, "unknown_field": 1}

    def fake_complete_json(prompt_name, values, schema, purpose, **kw):
        assert prompt_name == "job_extract"
        return schema(**reply)

    monkeypatch.setattr(ai.llm, "complete_json", fake_complete_json)
    req = diverse.lenient_requirements("posting text")
    assert req.must_skills == ["triage"] and req.education_min is None and req.years_experience_min is None
    assert req.evidence == {"must_skills": '["a", "b"]', "years_experience_min": "2+ years"}


def test_lenient_facts_redacts_and_drops_out_of_range_values(monkeypatch):
    import ai.llm

    seen = {}
    reply = {"facts": [{"kind": "skill", "value": "freight dispatch", "years": 2019, "level": 3},
                       {"kind": "skill", "value": "Freight dispatch"}, {"kind": "hobby", "value": "chess"}]}

    def fake_complete_json(prompt_name, values, schema, purpose, **kw):
        seen["text"] = values["cv_text"]
        return schema(**reply)

    monkeypatch.setattr(ai.llm, "complete_json", fake_complete_json)
    facts = diverse.lenient_facts("Diego\nd@example.com | (403) 555-0127\nSKILLS\nFreight dispatch")
    assert "example.com" not in seen["text"] and "555-0127" not in seen["text"]
    assert [(f.value, f.years, f.level) for f in facts] == [("freight dispatch", None, 3)]
