"""`python -m ai.redact <file>`: check a CV on your own laptop, nothing uploaded, no model called."""

import subprocess
import sys

from backend.app.config import REPO_ROOT


def _run(path):
    return subprocess.run([sys.executable, "-m", "ai.redact", str(path)], cwd=REPO_ROOT, capture_output=True,
                          text=True, timeout=120)


def test_cli_prints_redacted_text_and_counts_for_a_txt(tmp_path):
    cv = tmp_path / "cv.txt"
    cv.write_text("Jordan Blake\nData Analyst | Toronto, ON\njordan.blake@example.com\n\nSKILLS\nSQL\n")
    r = _run(cv)
    assert r.returncode == 0, r.stderr
    assert "Blake" not in r.stdout and "jordan.blake@example.com" not in r.stdout
    assert "[NAME]\nData Analyst | Toronto, ON\n[EMAIL]" in r.stdout
    assert "name: 1" in r.stdout and "email: 1" in r.stdout


def test_cli_reads_docx_and_pdf(tmp_path):
    from backend.app.services.demo_data import render_docx, render_pdf

    text = "Jordan Blake\nData Analyst | Toronto, ON\n\nSKILLS\nSQL\n"
    for name, data in [("cv.docx", render_docx(text)), ("cv.pdf", render_pdf(text))]:
        (tmp_path / name).write_bytes(data)
        r = _run(tmp_path / name)
        assert r.returncode == 0, r.stderr
        assert "Blake" not in r.stdout and "SQL" in r.stdout and "name: 1" in r.stdout


def test_cli_without_a_file_prints_usage():
    r = _run("")
    assert r.returncode == 2 and "usage" in r.stderr.lower()
