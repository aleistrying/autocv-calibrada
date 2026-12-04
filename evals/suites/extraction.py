"""Extraction suite: job_extract output vs the gold `requirements` of labelled fixture postings."""

from __future__ import annotations

import yaml

from ai.extract import extract_requirements
from ai.llm import get_provider
from ai.prompts import load as load_prompt
from backend.app.config import REPO_ROOT
from evals.history import dataset_hash, make_run
from evals.metrics import set_prf
from ml.fixture_views import fixture_postings
from ml.taxonomy import canonical_set

DATASET = REPO_ROOT / "evals" / "datasets" / "extraction.yaml"
EXACT_FIELDS = ["education_min", "education_equivalent_experience", "years_experience_min"]
SET_FIELDS = ["languages_required", "languages_preferred", "licences_required"]




def run(run_id: str) -> list:
    ids = yaml.safe_load(DATASET.read_text(encoding="utf-8"))["postings"]
    by_id = {p["source_id"]: p for p in fixture_postings()}
    skill_keys = [f"{f}_{m}" for f in ("must_skills", "nice_skills") for m in ("precision", "recall", "f1")]
    scores: dict[str, list[float]] = {k: [] for k in [*skill_keys, *EXACT_FIELDS, *SET_FIELDS]}
    for sid in ids:
        gold = by_id[sid]["requirements"]
        pred = extract_requirements(by_id[sid]["description"]).model_dump()
        for field in ("must_skills", "nice_skills"):
            p, r, f1 = set_prf(canonical_set(pred[field]), canonical_set(gold[field]))
            scores[f"{field}_precision"].append(p)
            scores[f"{field}_recall"].append(r)
            scores[f"{field}_f1"].append(f1)
        for f in EXACT_FIELDS:
            g, p = gold[f], pred[f]
            if f == "education_equivalent_experience":
                g, p = bool(g), bool(p)
            scores[f].append(float(g == p))
        for f in SET_FIELDS:
            norm = lambda xs: {x.lower().strip() for x in xs if x.lower().strip() != "english"}  # noqa: E731
            scores[f].append(float(norm(pred[f]) == norm(gold[f])))
    metrics = {k: sum(v) / len(v) for k, v in scores.items()}
    acc_keys = ["must_skills_f1", "nice_skills_f1", *EXACT_FIELDS, *SET_FIELDS]
    metrics["field_accuracy"] = sum(metrics[k] for k in acc_keys) / len(acc_keys)
    provider = get_provider()
    variant = f"{provider.name}:{provider.model}/job_extract.v{load_prompt('job_extract').version}"
    return [make_run("extraction", variant, DATASET.name, dataset_hash(DATASET), len(ids), metrics, run_id)]
