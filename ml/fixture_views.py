"""Build ProfileView / PostingView straight from data/fixtures (no database). Used by train, evals, tests."""

import json
from datetime import UTC, date, datetime
from functools import lru_cache

from ai.embeddings import embed_one
from backend.app.config import REPO_ROOT
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView

FIXTURES = REPO_ROOT / "data" / "fixtures"
LABEL_PROFILES = REPO_ROOT / "data" / "labels"  # the 50 synthetic profiles of the team's blind labels (#5)
REFERENCE_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)  # "now" for fixture-based evaluation


def _jsonl(name: str, folder=FIXTURES) -> list[dict]:
    with open(folder / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _profile_source(user_key: str) -> tuple:
    """(folder, user id) of a profile: Ana and Ben (ids 1, 2) live in data/fixtures; the annotation profiles
    (data_01, nursing_03, ...) in data/labels, with ids from 101 in file order so they never collide."""
    if any(u["key"] == user_key for u in _jsonl("users.jsonl")):
        return FIXTURES, 1 if user_key == "ana" else 2
    keys = [u["key"] for u in _jsonl("users.jsonl", LABEL_PROFILES)]
    if user_key not in keys:
        raise KeyError(f"unknown profile {user_key!r}: not in data/fixtures/users.jsonl or data/labels/users.jsonl")
    return LABEL_PROFILES, 101 + keys.index(user_key)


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
    """Confirmed, unexpired facts + preferences for a fixture user ("ana", "ben") or an annotation profile."""
    today = today or date.today()
    folder, user_id = _profile_source(user_key)
    user = next(u for u in _jsonl("users.jsonl", folder) if u["key"] == user_key)
    facts = []
    for i, f in enumerate(_jsonl("facts.jsonl", folder), start=1):
        if f["user"] != user_key or not f["confirmed"]:
            continue
        valid_until = date.fromisoformat(f["valid_until"]) if f.get("valid_until") else None
        if valid_until and valid_until < today:
            continue
        facts.append(FactView(id=i, kind=f["kind"], value=f["value"], level=f["level"], years=f["years"],
                              evidence_quote=f["evidence_quote"], valid_until=valid_until,
                              embedding=list(embed_one(f["value"]))))
    return ProfileView(user_id=user_id, facts=facts, **user["preferences"])
