"""Extraction suite: job_extract output vs the gold `requirements` of labelled fixture postings."""

from __future__ import annotations

import yaml

from ai.extract import extract_requirements
from ai.llm import get_provider
from ai.prompts import load as load_prompt
from backend.app.config import REPO_ROOT
from evals.history import dataset_hash, make_run
from ml.fixture_views import fixture_postings
from ml.taxonomy import canonical_set

DATASET = REPO_ROOT / "evals" / "datasets" / "extraction.yaml"
EXACT_FIELDS = ["education_min", "education_equivalent_experience", "years_experience_min"]
SET_FIELDS = ["languages_required", "languages_preferred", "licences_required"]


def _f1(pred: set, gold: set) -> float:
    if not pred and not gold:
        return 1.0
    tp = len(pred & gold)
    return 2 * tp / (len(pred) + len(gold)) if (pred or gold) else 0.0


def run(run_id: str) -> list:
    ids = yaml.safe_load(DATASET.read_text(encoding="utf-8"))["postings"]
    by_id = {p["source_id"]: p for p in fixture_postings()}
    scores: dict[str, list[float]] = {k: [] for k in ["must_skills_f1", "nice_skills_f1", *EXACT_FIELDS, *SET_FIELDS]}
    for sid in ids:
        gold = by_id[sid]["requirements"]
        pred = extract_requirements(by_id[sid]["description"]).model_dump()
        scores["must_skills_f1"].append(_f1(canonical_set(pred["must_skills"]), canonical_set(gold["must_skills"])))
        scores["nice_skills_f1"].append(_f1(canonical_set(pred["nice_skills"]), canonical_set(gold["nice_skills"])))
        for f in EXACT_FIELDS:
            g, p = gold[f], pred[f]
            if f == "education_equivalent_experience":
                g, p = bool(g), bool(p)
            scores[f].append(float(g == p))
        for f in SET_FIELDS:
            norm = lambda xs: {x.lower().strip() for x in xs if x.lower().strip() != "english"}  # noqa: E731
            scores[f].append(float(norm(pred[f]) == norm(gold[f])))
    metrics = {k: sum(v) / len(v) for k, v in scores.items()}
    metrics["field_accuracy"] = sum(metrics.values()) / len(metrics)
    provider = get_provider()
    variant = f"{provider.name}:{provider.model}/job_extract.v{load_prompt('job_extract').version}"
    return [make_run("extraction", variant, DATASET.name, dataset_hash(DATASET), len(ids), metrics, run_id)]
