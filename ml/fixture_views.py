"""Build ProfileView / PostingView straight from data/fixtures (no database). Used by train, evals, tests."""

import json
from datetime import UTC, date, datetime
from functools import lru_cache

from ai.embeddings import embed_one
from backend.app.config import REPO_ROOT
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView

FIXTURES = REPO_ROOT / "data" / "fixtures"
REFERENCE_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)  # "now" for fixture-based evaluation


def _jsonl(name: str) -> list[dict]:
    with open(FIXTURES / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


@lru_cache
def fixture_postings() -> list[dict]:
    return _jsonl("postings.jsonl")


def posting_views(include_duplicates: bool = False) -> list[PostingView]:
    """Fixture postings as PostingView; id = position in the file (1-based)."""
    views = []
    for i, p in enumerate(fixture_postings(), start=1):
        if p.get("duplicate_of") and not include_duplicates:
            continue
        views.append(PostingView(
            id=i, title=p["title"], company=p["company"], description=p["description"], city=p["city"],
            province=p["province"], country=p["country"], location_text=p["location_text"],
            work_mode=p["work_mode"], salary_min=p["salary_min"], salary_max=p["salary_max"],
            salary_unit=p["salary_unit"], salary_currency=p["salary_currency"],
            published_at=datetime.fromisoformat(p["published_at"]),
            deadline=datetime.fromisoformat(p["deadline"]) if p.get("deadline") else None,
            status=p["status"], requirements=Requirements(**p["requirements"]), profession=p["profession"]))
    return views


def source_id_to_view_id() -> dict[str, int]:
    return {p["source_id"]: i for i, p in enumerate(fixture_postings(), start=1)}


def profile_view(user_key: str, today: date | None = None) -> ProfileView:
    """Confirmed, unexpired facts + preferences for a fixture user ("ana" or "ben")."""
    today = today or date.today()
    user = next(u for u in _jsonl("users.jsonl") if u["key"] == user_key)
    facts = []
    for i, f in enumerate(_jsonl("facts.jsonl"), start=1):
        if f["user"] != user_key or not f["confirmed"]:
            continue
        valid_until = date.fromisoformat(f["valid_until"]) if f.get("valid_until") else None
        if valid_until and valid_until < today:
            continue
        facts.append(FactView(id=i, kind=f["kind"], value=f["value"], level=f["level"], years=f["years"],
                              evidence_quote=f["evidence_quote"], valid_until=valid_until,
                              embedding=list(embed_one(f["value"]))))
    return ProfileView(user_id=1 if user_key == "ana" else 2, facts=facts, **user["preferences"])
