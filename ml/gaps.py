"""Skill gaps across a set of postings: which must/nice skills the user lacks, and in how many jobs."""

from ml.contracts import PostingView, ProfileView
from ml.scorers import hard_set, held_skills


def skill_gaps(profile: ProfileView, postings: list[PostingView]) -> list[dict]:
    """Rows sorted by job_count, then required_count: {skill, job_count, required_count, nice_count, posting_ids}."""
    have = held_skills(profile)  # basic-level skills still count as gaps; soft skills are never gaps
    rows: dict[str, dict] = {}
    for p in postings:
        must = hard_set(p.requirements.must_skills)
        nice = hard_set(p.requirements.nice_skills) - must
        for skill, kind in [(s, "required") for s in must] + [(s, "nice") for s in nice]:
            if skill in have:
                continue
            row = rows.setdefault(skill, {"skill": skill, "job_count": 0, "required_count": 0, "nice_count": 0,
                                          "posting_ids": []})
            row["job_count"] += 1
            row[f"{kind}_count"] += 1
            row["posting_ids"].append(p.id)
    return sorted(rows.values(), key=lambda r: (-r["job_count"], -r["required_count"], r["skill"]))
