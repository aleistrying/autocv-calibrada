"""Feature vector for the learned scorer: the other scorers + gate and missingness flags."""

from ml.contracts import Gate, PostingView

FEATURE_NAMES = ["skill_coverage", "jaccard", "tfidf_cosine", "bm25", "dense_cosine", "maxsim", "hybrid_rrf",
                 "weighted", "coverage", "n_unknown_gates", "has_fail_gate", "no_must_skills", "salary_known"]

PLAIN = {
    "skill_coverage": "must-have skills you have", "jaccard": "overlap of skill lists",
    "tfidf_cosine": "shared keywords", "bm25": "keyword relevance", "dense_cosine": "overall similarity",
    "maxsim": "closest match per requirement", "hybrid_rrf": "combined keyword and meaning rank",
    "weighted": "category score", "coverage": "how much we know", "n_unknown_gates": "open questions",
    "has_fail_gate": "a failed requirement", "no_must_skills": "no must-have skills listed",
    "salary_known": "salary is listed",
}


def feature_dict(scorer_values: dict[str, float], gates: list[Gate], coverage: float,
                 posting: PostingView) -> dict[str, float]:
    """Feature values keyed by FEATURE_NAMES: the first 8 scorer outputs plus gate and missingness flags."""
    feats = {name: float(scorer_values.get(name, 0.0)) for name in FEATURE_NAMES[:8]}
    feats["coverage"] = coverage
    feats["n_unknown_gates"] = float(sum(g.status == "UNKNOWN" for g in gates))
    feats["has_fail_gate"] = float(any(g.status == "FAIL" for g in gates))
    feats["no_must_skills"] = float(not posting.requirements.must_skills)
    feats["salary_known"] = float(posting.salary_max is not None)
    return feats


def to_row(feats: dict[str, float]) -> list[float]:
    return [feats[name] for name in FEATURE_NAMES]
