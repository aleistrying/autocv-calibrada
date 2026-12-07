"""Unit tests for scripts/contrast_audit.py: the WCAG contrast ratio and the proposal helper."""

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "contrast_audit.py"
_SPEC = importlib.util.spec_from_file_location("contrast_audit", _PATH)
audit = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(audit)


def test_black_on_white_is_21():
    assert audit.contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0)


def test_ratio_is_symmetric_and_one_for_equal_colours():
    assert audit.contrast_ratio("#FFFFFF", "#000000") == pytest.approx(21.0)
    assert audit.contrast_ratio("#4A5568", "#4A5568") == pytest.approx(1.0)


def test_777777_on_white_just_fails_text():
    ratio = audit.contrast_ratio("#777777", "#FFFFFF")
    assert ratio == pytest.approx(4.48, abs=0.01)
    assert ratio < 4.5


def test_darken_until_keeps_hue_and_passes():
    proposal = audit.darken_until("#B7791F", "#FFFFFF", 4.5)
    assert audit.contrast_ratio(proposal, "#FFFFFF") >= 4.5
    r, g, b = audit.hex_to_rgb(proposal)
    assert r > g > b  # still an amber: red highest, blue lowest


def test_audit_rows_have_a_proposal_exactly_when_they_fail():
    for row in audit.audit():
        assert (row["result"] == "FAIL") == bool(row["proposal"])


def test_current_tokens_have_no_contrast_failures():
    failing = [row["pair"] for row in audit.audit() if row["result"] == "FAIL"]
    assert failing == []


def test_tokens_are_read_from_index_css_for_both_themes():
    light, dark = audit.THEMES["light"], audit.THEMES["dark"]
    for name in ("bg", "card", "ink", "mute", "acc", "focus", "ok", "warn", "bad"):
        assert light[name].startswith("#") and dark[name].startswith("#")
    assert light["bg"] != dark["bg"]  # the dark block really overrides the light one


def test_load_tokens_lets_dark_inherit_what_it_does_not_set():
    css = (":root {\n  --bg: #ffffff;\n  --ink: #000000;\n}\n"
           "@media (prefers-color-scheme: dark) {\n  :root {\n    --bg: #000000;\n  }\n}")
    themes = audit.load_tokens(css)
    assert themes["light"] == {"bg": "#FFFFFF", "ink": "#000000"}
    assert themes["dark"] == {"bg": "#000000", "ink": "#000000"}
