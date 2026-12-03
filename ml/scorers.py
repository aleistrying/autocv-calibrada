"""All scorers. Every one returns 0..1 (higher = better fit) and all are reported in MatchResult.scorers.

Corpus-based scorers (tfidf_cosine, bm25, hybrid_rrf) are fitted on the CANDIDATE SET for one
profile, so their values are relative to the other jobs being ranked (documented in each class).
Build them with `build_scorers(profile, candidates)`; each keeps the `Scorer` protocol
`score(profile, posting) -> float`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer

from ai.embeddings import cosine, embed_one, l2_normalize
from ml.contracts import Gate, PostingView, ProfileView
from ml.gates import evaluate_gates, user_years
from ml.taxonomy import canonical_set

WEIGHTS = {"skills": 40, "experience": 15, "location": 15, "education": 10, "domain": 10, "preferences": 10}
RRF_K = 60
_TOKEN = re.compile(r"[a-z0-9+#&./-]+")


# ------------------------------------------------------------------ shared helpers
def user_skills(profile: ProfileView) -> set[str]:
    return canonical_set([f.value for f in profile.facts_of("skill") if (f.level is None or f.level >= 1)])


def skill_levels(profile: ProfileView) -> dict[str, float]:
    """Canonical skill -> weight: basic (level 1) counts half, level 0 not at all, unknown level fully."""
    out: dict[str, float] = {}
    for f in profile.facts_of("skill"):
        weight = 1.0 if f.level is None or f.level >= 2 else 0.5 if f.level == 1 else 0.0
        for name in canonical_set([f.value]):
            out[name] = max(out.get(name, 0.0), weight)
    return out


def must_coverage(profile: ProfileView, posting: PostingView) -> float | None:
    """Level-weighted share of must-have skills the user has (aliases resolved). None if none are listed."""
    must = canonical_set(posting.requirements.must_skills)
    if not must:
        return None
    levels = skill_levels(profile)
    return sum(levels.get(s, 0.0) for s in must) / len(must)


def profile_text(profile: ProfileView) -> str:
    parts = list(profile.target_titles)
    parts += [f.value for f in profile.facts if f.kind in ("skill", "experience", "domain", "licence")]
    return " ".join(parts)


def posting_text(posting: PostingView) -> str:
    return f"{posting.title}\n{posting.description}"


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def title_matches(target: str, title: str) -> bool:
    """A target title matches when it shares at least two words with the job title (or all, if shorter)."""
    want, have = set(tokenize(target)), set(tokenize(title))
    return len(want & have) >= min(2, len(want))


def posting_vector(posting: PostingView) -> list[float]:
    """Mean of chunk embeddings when stored, else an embedding of title + description."""
    if posting.chunk_embeddings:
        return l2_normalize(list(np.mean(np.array(posting.chunk_embeddings), axis=0)))
    return list(embed_one(posting_text(posting)[:4000]))


def fact_vectors(profile: ProfileView) -> list[list[float]]:
    return [f.embedding or list(embed_one(f.value)) for f in profile.facts if f.kind in ("skill", "experience",
                                                                                          "licence", "domain")]


# ------------------------------------------------------------------ simple scorers
class SkillCoverageScorer:
    """Must-have coverage with taxonomy aliases (0..1). No must skills listed -> nice coverage, else 0.5."""

    name = "skill_coverage"

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        cov = must_coverage(profile, posting)
        if cov is not None:
            return cov
        nice = canonical_set(posting.requirements.nice_skills)
        return len(nice & user_skills(profile)) / len(nice) if nice else 0.5


class JaccardScorer:
    """|user skills ∩ posting skills| / |user skills ∪ posting skills| (0..1)."""

    name = "jaccard"

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        a = user_skills(profile)
        b = canonical_set(posting.requirements.must_skills + posting.requirements.nice_skills)
        return len(a & b) / len(a | b) if (a | b) else 0.0


class DenseCosineScorer:
    """Cosine of the whole-profile embedding and the whole-posting embedding, clipped to 0..1."""

    name = "dense_cosine"

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        return max(0.0, min(1.0, cosine(embed_one(profile_text(profile)), posting_vector(posting))))


class MaxSimScorer:
    """ColBERT-style late interaction: for each must-have skill, best cosine to any fact embedding; averaged."""

    name = "maxsim"

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        reqs = posting.requirements.must_skills or posting.requirements.nice_skills
        facts = fact_vectors(profile)
        if not reqs or not facts:
            return 0.5 if not reqs else 0.0
        sims = [max(cosine(embed_one(r.lower()), f) for f in facts) for r in reqs]
        return max(0.0, min(1.0, sum(sims) / len(sims)))


# ------------------------------------------------------------------ corpus scorers
class TfidfCosineScorer:
    """TF-IDF cosine between profile text and posting text; IDF fitted on the candidate set (0..1)."""

    name = "tfidf_cosine"

    def __init__(self, candidates: list[PostingView]):
        self.vectorizer = TfidfVectorizer(token_pattern=r"[A-Za-z0-9+#&./-]+", lowercase=True, ngram_range=(1, 2),
                                          sublinear_tf=True)
        self.vectorizer.fit([posting_text(p) for p in candidates] or ["empty"])
        self._profile_vec = None

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        if self._profile_vec is None:
            self._profile_vec = self.vectorizer.transform([profile_text(profile)])
        doc = self.vectorizer.transform([posting_text(posting)])
        return float(max(0.0, min(1.0, (self._profile_vec @ doc.T).toarray()[0, 0])))


class BM25Scorer:
    """BM25 (rank-bm25) of the profile as a query; divided by the best score in the candidate set (0..1)."""

    name = "bm25"

    def __init__(self, profile: ProfileView, candidates: list[PostingView]):
        self.ids = [p.id for p in candidates]
        docs = [tokenize(posting_text(p)) or ["empty"] for p in candidates] or [["empty"]]
        self.bm25 = BM25Okapi(docs)
        raw = self.bm25.get_scores(tokenize(profile_text(profile))) if candidates else []
        top = max(raw) if len(raw) else 0.0
        self.values = {pid: (float(s) / top if top > 0 else 0.0) for pid, s in zip(self.ids, raw, strict=False)}

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        return self.values.get(posting.id, 0.0)


class HybridRRFScorer:
    """Reciprocal rank fusion of bm25 and dense_cosine ranks in the candidate set, scaled to 0..1."""

    name = "hybrid_rrf"

    def __init__(self, profile: ProfileView, candidates: list[PostingView], bm25: BM25Scorer,
                 dense: DenseCosineScorer):
        def ranks(values: dict[int, float]) -> dict[int, int]:
            order = sorted(values, key=lambda pid: -values[pid])
            return {pid: i + 1 for i, pid in enumerate(order)}

        r_bm25 = ranks({p.id: bm25.score(profile, p) for p in candidates})
        r_dense = ranks({p.id: dense.score(profile, p) for p in candidates})
        best = 2 / (RRF_K + 1)
        self.values = {pid: (1 / (RRF_K + r_bm25[pid]) + 1 / (RRF_K + r_dense[pid])) / best for pid in r_bm25}

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        return self.values.get(posting.id, 0.0)


# ------------------------------------------------------------------ weighted
class WeightedScorer:
    """Category weights (skills 40, experience 15, location 15, education 10, domain 10, preferences 10),
    renormalized over the categories we actually know. `breakdown` also returns coverage."""

    name = "weighted"

    def __init__(self, now: datetime | None = None):
        self.now = now or datetime.now(UTC)

    def breakdown(self, profile: ProfileView, posting: PostingView,
                  gates: list[Gate] | None = None) -> tuple[float, float, dict[str, float | None]]:
        gates = gates or evaluate_gates(profile, posting, self.now)
        g = {x.name: x.status for x in gates}
        req = posting.requirements
        cats: dict[str, float | None] = {}

        cov = must_coverage(profile, posting)
        nice = canonical_set(req.nice_skills)
        nice_cov = len(nice & user_skills(profile)) / len(nice) if nice else None
        if cov is None and nice_cov is None:
            cats["skills"] = None
        else:
            cats["skills"] = (cov if cov is not None else nice_cov) * 0.85 + (nice_cov or 0.0) * 0.15

        years = user_years(profile)
        if not req.years_experience_min:
            cats["experience"] = 1.0 if cov is None or cov > 0 else 0.5
        elif years is None:
            cats["experience"] = None
        else:
            relevant = 1.0 if cov is None else 0.3 + 0.7 * cov  # years in another field count less
            cats["experience"] = min(1.0, years / req.years_experience_min) * relevant

        loc = [g.get("location"), g.get("work_mode")]
        if "UNKNOWN" in loc:
            cats["location"] = None
        else:
            in_city = any(x.name == "location" and ("one of your cities" in x.reason or "Remote" in x.reason
                                                   or "haven't limited" in x.reason) for x in gates)
            mode_ok = not profile.work_modes or posting.work_mode in profile.work_modes
            cats["location"] = (0.6 if in_city else 0.0) + (0.4 if mode_ok else 0.0)

        cats["education"] = {"PASS": 1.0, "FAIL": 0.0}.get(g.get("education", "UNKNOWN"))

        user_domains = {f.value.lower() for f in profile.facts_of("domain")}
        cats["domain"] = (len(user_domains & {d.lower() for d in req.domain}) / len(req.domain)
                          if req.domain and user_domains else None)

        prefs: list[float] = []
        if profile.min_salary_cad and posting.salary_max and posting.salary_unit != "unknown":
            yearly = posting.salary_max * (2000 if posting.salary_unit == "hour" else 1)
            prefs.append(1.0 if yearly >= profile.min_salary_cad else 0.0)
        if profile.target_titles:
            prefs.append(1.0 if any(title_matches(t, posting.title) for t in profile.target_titles) else 0.0)
        cats["preferences"] = sum(prefs) / len(prefs) if prefs else None

        known = {k: v for k, v in cats.items() if v is not None}
        known_weight = sum(WEIGHTS[k] for k in known)
        value = sum(WEIGHTS[k] * v for k, v in known.items()) / known_weight if known_weight else 0.0
        return value, known_weight / 100, cats

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        return self.breakdown(profile, posting)[0]


def build_scorers(profile: ProfileView, candidates: list[PostingView], now: datetime | None = None) -> list:
    """All base scorers for one profile and candidate set (the learned scorer wraps these, see ml/score.py)."""
    dense = DenseCosineScorer()
    bm25 = BM25Scorer(profile, candidates)
    return [SkillCoverageScorer(), JaccardScorer(), TfidfCosineScorer(candidates), bm25, dense, MaxSimScorer(),
            HybridRRFScorer(profile, candidates, bm25, dense), WeightedScorer(now)]


BASE_SCORER_NAMES = ["skill_coverage", "jaccard", "tfidf_cosine", "bm25", "dense_cosine", "maxsim", "hybrid_rrf",
                     "weighted"]
