"""Demo users (Ana, Ben, guests) and the fixture catalog. Used by scripts/seed.py, demo login and tests."""

from __future__ import annotations

import secrets
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.app.config import REPO_ROOT
from backend.app.models import Fact, Posting, Preferences, User
from backend.app.services.fact_dates import fill_missing
from backend.app.services.profile import embed_fact
from backend.app.shared import read_jsonl

FIXTURES = REPO_ROOT / "data" / "fixtures"


def _jsonl(name: str) -> list[dict]:
    return read_jsonl(FIXTURES / name)


def ensure_demo_user(session: Session, key: str) -> User:
    """Create the demo user with preferences and confirmed facts if missing (idempotent)."""
    spec = next(u for u in _jsonl("users.jsonl") if u["key"] == key)
    user = session.scalar(select(User).where(User.email == spec["email"]))
    if user is not None:
        return user
    user = User(email=spec["email"], display_name=spec["display_name"], auth_provider="demo", is_demo=True)
    session.add(user)
    session.flush()
    session.add(Preferences(user_id=user.id, **spec["preferences"]))
    for f in (f for f in _jsonl("facts.jsonl") if f["user"] == key):
        fields = {"evidence_quote": f["evidence_quote"],
                  "valid_until": date.fromisoformat(f["valid_until"]) if f.get("valid_until") else None}
        fields = fill_missing(fields, f["kind"])  # dates the quote states, e.g. Ana's graduation year
        fact = Fact(user_id=user.id, kind=f["kind"], value=f["value"], level=f["level"], years=f["years"],
                    source=f["source"], confirmed=f["confirmed"], **fields)
        session.add(fact)
        session.flush()
        embed_fact(session, fact)
    session.commit()
    return user


GUEST_TTL = timedelta(hours=24)


def create_guest_user(session: Session) -> User:
    """"New user (demo)": a fresh synthetic account with no CV, facts or preferences, so the first-run path
    (empty Radar, CV upload, onboarding, tour) can be shown. Guests older than GUEST_TTL are deleted first (with
    everything they own, by the foreign keys' ON DELETE CASCADE), so the demo cleans up after itself."""
    session.execute(delete(User).where(User.auth_provider == "guest",
                                       User.created_at < datetime.now(UTC) - GUEST_TTL))
    user = User(email=f"guest-{secrets.token_hex(4)}.demo@example.com", display_name="New user (demo)",
                auth_provider="guest", is_demo=True)
    session.add(user)
    session.commit()
    return user


def seed(session: Session, with_catalog: bool = True) -> dict:
    """Demo users + fixture postings (through the real ingest pipeline) + matches."""
    users = [ensure_demo_user(session, k) for k in ("ana", "ben")]
    runs = []
    if with_catalog and not session.scalar(select(func.count()).select_from(Posting)):
        from ingest.pipeline import run_ingest
        from ingest.sources.fixture import FixtureSource

        runs = run_ingest(session, [FixtureSource()])
    else:
        from backend.app.services.jobs import rescore_all

        rescore_all(session)
        session.commit()
    return {"users": [u.email for u in users], "ingest_runs": [(r.source, r.status, r.counts) for r in runs],
            "postings": session.scalar(select(func.count()).select_from(Posting))}


def render_pdf(text: str) -> bytes:
    """Render plain text to a simple PDF (fpdf2, core font: Latin-1 only)."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in text.splitlines():
        safe = line.encode("latin-1", "replace").decode("latin-1")
        pdf.multi_cell(0, 5, safe if safe.strip() else " ", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def render_docx(text: str) -> bytes:
    """Render plain text to a DOCX, one paragraph per line."""
    import io

    from docx import Document

    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def write_sample_cvs(out_dir) -> list[str]:
    """var/samples/cv_{ana,ben}.{pdf,docx} for manual upload tests."""
    from pathlib import Path

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for key in ("ana", "ben"):
        text = (FIXTURES / f"cv_{key}.txt").read_text(encoding="utf-8")
        (out / f"cv_{key}.pdf").write_bytes(render_pdf(text))
        (out / f"cv_{key}.docx").write_bytes(render_docx(text))
        written += [f"cv_{key}.pdf", f"cv_{key}.docx"]
    return written
