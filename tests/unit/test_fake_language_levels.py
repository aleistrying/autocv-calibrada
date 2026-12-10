"""The fake CV extractor reads language levels: proficiency words (incl. professional) and CEFR codes."""

from ai.fake_llm import cv_extract, language_level


def _levels(text: str) -> dict[str, int]:
    return {f["value"]: f["level"] for f in cv_extract(text, 4)["facts"] if f["kind"] == "language"}


def test_professional_native_and_cefr_in_one_line():
    assert _levels("Spanish (native) · English (professional) · French (basic, A2)") == {
        "spanish": 3, "english": 3, "french": 1}


def test_bare_cefr_code_after_the_language():
    assert _levels("English C1") == {"english": 3}


def test_language_level_words_and_codes():
    assert [language_level(x) for x in ("full professional", "bilingual", "proficient", "B2", "a1", "C2", "")] == [
        3, 3, 3, 2, 1, 3, 2]


def _domains(text: str) -> set[str]:
    return {f["value"] for f in cv_extract(text, 4)["facts"] if f["kind"] == "domain"}


def test_machine_learning_is_not_manufacturing():
    assert "manufacturing" not in _domains("Machine Learning & Software Developer")
    assert "manufacturing" in _domains("Operated CNC machining centres in a manufacturing plant")
    assert "manufacturing" in _domains("CNC machining")
