"""X24: the candidate-line mode of the redaction second pass (REDACT_LLM_SCOPE=lines, default cv) and the bench
arms that compare smaller name detectors. The model is a stub; no network, GPU or extra package is needed (the
spaCy test skips without it). All text is synthetic."""

import json

import pytest

from ai import redact as R
from backend.app.config import get_settings
from evals import pii_bench as B

CV = ("SENIOR DATA ANALYST\nPriya Nair\nHamilton, ON\n\nSKILLS\nPython, SQL, Kubernetes, Tableau\n\n"
      "EXPERIENCE\n- Led the dashboard rebuild in 2023\n[EMAIL] | [PHONE]\n\nPriya Nair presented the results.")


def reply(*names: str) -> str:
    return json.dumps({"pii": [{"type": "name", "text": n} for n in names]})


@pytest.fixture
def settings(monkeypatch):
    def set_env(**env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()

    yield set_env
    get_settings.cache_clear()


# ---------------------------------------------------------------- which words and lines can hold a name
@pytest.mark.parametrize("word", ["Priya", "Nair", "Okafor", "Marie-Claire", "O'Neil", "Ríos"])
def test_name_like_words_pass(word):
    assert R.maybe_name_word(word)


@pytest.mark.parametrize("word", ["Python", "Kubernetes", "Tableau", "Hamilton", "Toronto", "Ontario", "ON",
                                  "Analyst", "Senior", "Led", "March", "Inc", "python", "R", "2023", "[NAME]"])
def test_skills_cities_job_words_and_lowercase_do_not(word):
    assert not R.maybe_name_word(word)


def test_candidate_lines_keep_only_lines_that_may_hold_a_name():
    lines = R.candidate_lines(CV)
    assert lines == ["Priya Nair", "Priya Nair presented the results."]


def test_our_own_tags_never_make_a_line_a_candidate():
    assert R.candidate_lines("[NAME]\n[EMAIL] | [PHONE] | [URL]\nToronto, ON") == []


# ---------------------------------------------------------------- the second pass with scope "lines"
def test_lines_scope_sends_only_candidate_lines_and_replaces_everywhere():
    seen = []
    out, n = R.second_pass_names(CV, ask=lambda text: seen.append(text) or reply("Priya Nair"), scope="lines")
    assert seen == ["Priya Nair\nPriya Nair presented the results."]
    assert "Priya" not in out and n == 2
    assert "Hamilton, ON" in out and "Python, SQL, Kubernetes, Tableau" in out


def test_lines_scope_with_no_candidate_never_calls_the_model():
    out, n = R.second_pass_names("[NAME]\nPython, SQL\nToronto, ON", ask=lambda t: pytest.fail("called"),
                                 scope="lines")
    assert (out, n) == ("[NAME]\nPython, SQL\nToronto, ON", 0)


def test_cv_scope_is_the_default_and_sends_the_whole_text():
    seen = []
    R.second_pass_names(CV, ask=lambda text: seen.append(text) or reply())
    assert seen == [CV]


def test_lines_scope_fails_open_like_cv_scope():
    def boom(text):
        raise TimeoutError

    assert R.second_pass_names(CV, ask=boom, scope="lines") == (CV, 0)


# ---------------------------------------------------------------- the setting
def test_redact_uses_the_scope_setting(settings, monkeypatch):
    settings(REDACT_SECOND_PASS="llm", REDACT_LLM_SCOPE="lines")
    seen = []
    monkeypatch.setattr(R, "_ask_local_model", lambda text: seen.append(text) or reply("Priya Nair"))
    out, counts = R.redact(CV)
    assert len(seen) == 1 and "SKILLS" not in seen[0] and "Priya Nair" in seen[0]
    assert "Priya" not in out and counts["name"] >= 2


def test_scope_defaults_to_cv_and_an_unknown_value_is_treated_as_cv(settings, monkeypatch, caplog):
    monkeypatch.delenv("REDACT_LLM_SCOPE", raising=False)
    settings(REDACT_SECOND_PASS="off")
    assert get_settings().REDACT_LLM_SCOPE == "cv" and R._second_pass_scope() == "cv"
    settings(REDACT_LLM_SCOPE="paragraphs")
    assert R._second_pass_scope() == "cv" and "not cv or lines" in caplog.text


# ---------------------------------------------------------------- bench arms (no model is loaded here)
def test_second_pass_arm_names_parse():
    arm = B.make_arm("rules_llm@qwen2.5:0.5b-instruct-q3_K_M/lines/cpu")
    assert (arm.model, arm.scope, arm.device) == ("qwen2.5:0.5b-instruct-q3_K_M", "lines", "cpu")
    assert B.make_arm("rules_llm@qwen2.5:0.5b").scope == "cv"
    with pytest.raises(SystemExit):
        B.make_arm("rules_llm@qwen2.5:0.5b/paragraphs/cpu")


def test_filtered_name_drops_spans_with_a_skill_city_or_job_word():
    text = "Priya Nair | Julia Kubernetes | Hamilton | Dr. Grace A. Okafor | Data Analyst"
    keep = [w for w in ["Priya Nair", "Kubernetes", "Hamilton", "Dr. Grace A. Okafor", "Data Analyst"]
            if B._filtered_name(text, text.index(w), text.index(w) + len(w))]
    assert keep == ["Priya Nair", "Dr. Grace A. Okafor"]


def test_gazetteer_arm_on_tiny_lists(tmp_path, monkeypatch):
    (tmp_path / "dist.male.first").write_text("JAMES 3.3 3.3 1\n")
    (tmp_path / "dist.female.first").write_text("GRACE 0.1 0.1 1\n")
    (tmp_path / "surnames2010").mkdir()
    (tmp_path / "surnames2010" / "Names_2010Census.csv").write_text(
        "name,rank,count\nOKAFOR,1,5000\nRARE,2,10\n")
    monkeypatch.setenv("X24_GAZETTEER_DIR", str(tmp_path))
    arm = B.make_arm("gazetteer")
    arm.load()
    text = "Grace Okafor\nJames Rare\nSincerely,\nGrace\nGrace Python\nHamilton, ON"
    found = [text[s:e] for s, e, _ in arm.predict(text)]
    assert found == ["Grace Okafor", "Grace"]  # "Rare" is under min_count; "Python" is a skill


def test_spacy_person_arm_filters_skills():
    pytest.importorskip("spacy")
    pytest.importorskip("en_core_web_sm")
    arm = B.make_arm("spacy_person")
    arm.load()
    text = "Grace Okafor worked with Kubernetes in Hamilton."
    assert all(text[s:e] not in {"Kubernetes", "Hamilton"} for s, e, _ in arm.predict(text))
