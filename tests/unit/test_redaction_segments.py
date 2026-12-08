"""ai.redact.redaction_segments: line the redacted text up with the original, for the upload's privacy animation.

Every CV here is synthetic (evals/datasets/pii/cvs.jsonl and invented strings)."""

import json
from pathlib import Path

import pytest

from ai.redact import redact, redaction_segments

ROOT = Path(__file__).resolve().parents[2]


def _rebuild(segments):
    return ("".join(t for t, _ in segments), "".join(f"[{g.upper()}]" if g else t for t, g in segments))


def test_a_phone_a_space_and_an_email_split_where_they_really_do():
    """The literal between the two tags is one space, and the phone has spaces in it too: the phone must take
    all of its digits, not stop at its first space."""
    text = "Jane Q. Doe\n+1 416 555 0100 jane.doe@example.com\nlinkedin.com/in/janedoe | 12 Main Street, Toronto"
    redacted, _ = redact(text)
    segs = redaction_segments(text, redacted)
    assert segs is not None
    removed = [(t, g) for t, g in segs if g]
    assert ("+1 416 555 0100", "phone") in removed
    assert ("jane.doe@example.com", "email") in removed
    assert ("linkedin.com/in/janedoe", "url") in removed
    assert ("Jane Q. Doe", "name") in removed
    assert _rebuild(segs) == (text, redacted)


def test_nothing_removed_is_one_plain_segment():
    text = "SKILLS\nPython, SQL"
    assert redaction_segments(text, redact(text)[0]) == [(text, None)]


def test_texts_that_do_not_line_up_give_none():
    """A CV that already holds one of our tags, or a redacted text from another CV: never a made-up alignment."""
    assert redaction_segments("Contact: [EMAIL] please", "Contact: [EMAIL] [EMAIL]") is None
    assert redaction_segments("one text", "another [NAME]") is None


@pytest.mark.parametrize("row", [json.loads(line) for line in
                                 (ROOT / "evals/datasets/pii/cvs.jsonl").read_text(encoding="utf-8").splitlines()][:50],
                         ids=lambda r: r["id"])
def test_every_synthetic_pii_cv_lines_up_exactly(row):
    text = row["text"]
    redacted, counts = redact(text)
    segs = redaction_segments(text, redacted)
    assert segs is not None
    assert _rebuild(segs) == (text, redacted)
    assert sum(1 for _, g in segs if g) == sum(counts.values())
