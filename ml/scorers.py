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
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from ai.embeddings import cosine, embed_one, l2_normalize
from backend.app.config import get_settings
from ml import direction
from ml.contracts import Gate, PostingView, ProfileView
from ml.gates import RELOCATE_MATCH, evaluate_gates, is_degree_stretch, posted_days, required_years, user_years
from ml.taxonomy import IMPLIES, canonical_set, canonicalize, with_implied

WEIGHTS = {"skills": 40, "experience": 15, "location": 15, "education": 10, "domain": 10, "preferences": 10}
RRF_K = 60
# Fact.level is 0-3 (backend/app/models.py, cv_extract prompt): 0 none, 1 basic, 2 working, 3 advanced.
# Coverage weight per level: advanced/expert 1.0, working/intermediate 0.75, basic/beginner 0.5, none 0.
# A skill with no stated level counts fully (1.0). Measured on 158 real postings rated by a user: counting it 0.5
# tied every fully covered posting with the neutral 0.5 of a posting with no known skills (Spearman 0.21 -> 0.05).
LEVEL_WEIGHT = {0: 0.0, 1: 0.5, 2: 0.75, 3: 1.0}
NO_LEVEL_WEIGHT = 1.0  # no stated level: we cannot tell, so it counts fully; only an explicit basic level is discounted
# Soft skills: shown, never scored or listed as gaps. An explicit list, not the whole "general" taxonomy category,
# because that category also holds real requirements (project management, customer service, documentation...).
SOFT_SKILLS = frozenset({
    "communication", "teamwork", "collaboration", "problem solving", "leadership", "attention to detail",
    "analytical thinking", "critical thinking", "ownership", "adaptability", "time management",
})
STRETCH_EDUCATION = 0.5  # education credit for a degree_strictness="aim_high" stretch (half of a PASS)
FRESHNESS_PENALTY = 0.05  # taken off the weighted fit when an open posting is older than the user's window
_TOKEN = re.compile(r"[a-z0-9+#&./-]+")

# Preferences category (see title_preference and salary_preference).
# Title abbreviations expanded before comparing, so "ML Engineer" and "Machine Learning Engineer" match.
TITLE_ABBREVIATIONS = {
    "ml": "machine learning", "ai": "artificial intelligence", "bi": "business intelligence",
    "nlp": "natural language processing", "qa": "quality assurance", "ux": "user experience",
    "ui": "user interface", "swe": "software engineer", "sre": "site reliability engineer",
    "dev": "developer", "eng": "engineer", "mgr": "manager", "sr": "senior", "jr": "junior",
}
# Level and filler words say how senior the job is, not what it is (the experience category covers level).
TITLE_IGNORED = frozenset({
    "senior", "junior", "lead", "principal", "staff", "intern", "internship", "co", "op", "coop", "new", "grad",
    "i", "ii", "iii", "iv", "and", "of", "the", "for", "in", "a", "an", "to", "with", "at",
})
# Embedding cosine of two titles -> 0..1. With bge-small, unrelated job titles sit around 0.55 and different
# jobs in the same field around 0.75 (ML Engineer vs Data Analyst: 0.75, vs AI Engineer: 0.87), so 0.75 or
# less counts 0 and 1.0 counts 1, linearly in between. The fake (hashing) embedder rarely passes 0.75, so with
# it the title score is in practice the word overlap alone.
TITLE_COSINE_FLOOR = 0.75
# Posting's yearly max pay / user's minimum -> 0..1: 1.0 or more counts 1, SALARY_FLOOR or less counts 0,
# linearly in between (0.8 -> 0.33, 0.9 -> 0.67).
SALARY_FLOOR = 0.7
HOURS_PER_YEAR = 2000


def per_year(amount: float, unit: str | None) -> float:
    """A pay amount per year: hourly x HOURS_PER_YEAR, anything else as stated. The one hourly->yearly rule for
    scoring (salary_preference), the feed's salary sort and the suggested pay floor."""
    return amount * (HOURS_PER_YEAR if unit == "hour" else 1)


_TITLE_WORD = re.compile(r"[a-z0-9+#]+")


# ------------------------------------------------------------------ shared helpers
def is_soft(skill: str) -> bool:
    return canonicalize(skill) in SOFT_SKILLS


def hard_set(skills: list[str]) -> set[str]:
    """Canonical skills without the soft ones (SOFT_SKILLS)."""
    return {s for s in canonical_set(skills) if not is_soft(s)}


def user_skills(profile: ProfileView) -> set[str]:
    return with_implied(canonical_set([f.value for f in profile.facts_of("skill")
                                       if (f.level is None or f.level >= 1)]))


def held_skills(profile: ProfileView) -> set[str]:
    """Skills that are not gaps: listed at working level or above, or with no stated level (we can't tell).
    Basic (1) or none (0) still count as gaps, matching their lower weight in must_coverage."""
    return with_implied(canonical_set([f.value for f in profile.facts_of("skill")
                                       if f.level is None or f.level >= 2]))


def level_weight(level: int | None) -> float:
    return NO_LEVEL_WEIGHT if level is None else LEVEL_WEIGHT.get(min(level, 3), 0.0)


def skill_levels(profile: ProfileView) -> dict[str, float]:
    """Canonical skill -> coverage weight from its best stated level (see LEVEL_WEIGHT)."""
    out: dict[str, float] = {}
    for f in profile.facts_of("skill"):
        for name in canonical_set([f.value]):
            for held in (name, IMPLIES.get(name)):  # the skill, and the broader one it shows
                if held:
                    out[held] = max(out.get(held, 0.0), level_weight(f.level))
    return out


def must_coverage(profile: ProfileView, posting: PostingView) -> float | None:
    """Level-weighted share of the hard must-have skills the user has (aliases resolved).

    None when the posting lists no must-haves, or only soft ones (we can't judge those from a CV).
    A must-have written as a phrase ("evidence-based primary care", "inventory optimization") that the taxonomy
    can't match counts when at least half of its content words appear in the user's skill, experience, domain or
    licence facts (see phrase_weight). Exact matches never needed this; non-tech postings mostly use phrases.
    """
    weights = must_weights(profile, posting)
    return sum(weights.values()) / len(weights) if weights else None


# "Python or R", "Python or Kotlin": one must-have with alternatives, met by the best one the user holds.
OR_SPLIT = re.compile(r"\s+or\s+", re.I)


def must_weight(skill: str, levels: dict[str, float], words: dict[str, float]) -> float:
    """Coverage weight of one canonical must-have: the user's level weight for it, the best alternative of an
    "X or Y" must-have, else a phrase match on the user's words (phrase_weight)."""
    if skill in levels:
        return levels[skill]
    parts = [canonicalize(p) for p in OR_SPLIT.split(skill) if p.strip()]
    if len(parts) > 1:
        return max(must_weight(p, levels, words) for p in parts)
    return phrase_weight(skill, words)


def must_weights(profile: ProfileView, posting: PostingView) -> dict[str, float]:
    """Each hard must-have -> its coverage weight (0 = missing). The one place coverage, missing skills and
    the "You have N of M" reason are read from, so they always agree."""
    levels, words = skill_levels(profile), profile_words(profile)
    return {s: must_weight(s, levels, words) for s in sorted(hard_set(posting.requirements.must_skills))}


# Words that say how much or what kind, not which skill: ignored when matching a must-have phrase.
PHRASE_FILLER = frozenset({"and", "or", "the", "with", "for", "of", "to", "in", "on", "skills", "skill", "ability",
                           "experience", "knowledge", "strong", "excellent", "proficiency", "proficient", "working",
                           "basic", "advanced", "understanding"})
_PHRASE_WORD = re.compile(r"[a-z0-9+#]+")


def phrase_words(text: str) -> set[str]:
    """Content words of a phrase: lowercase, 3+ characters, no filler (PHRASE_FILLER)."""
    return {w for w in _PHRASE_WORD.findall(text.lower()) if len(w) > 2 and w not in PHRASE_FILLER}


def profile_words(profile: ProfileView) -> dict[str, float]:
    """Content word -> coverage weight, from skill (level-weighted), experience, domain and licence facts."""
    out: dict[str, float] = {}
    for f in profile.facts:
        if f.kind in ("skill", "experience", "domain", "licence"):
            weight = level_weight(f.level) if f.kind == "skill" else 1.0
            for w in phrase_words(f.value):
                out[w] = max(out.get(w, 0.0), weight)
    return out


def phrase_weight(skill: str, words: dict[str, float]) -> float:
    """A must-have the taxonomy didn't match: its weakest matched word's weight when at least half of its content
    words are in the user's facts, else 0. Measured on 510 non-tech postings (docs/EXPERIMENTS.md)."""
    want = phrase_words(skill)
    hits = [words[w] for w in want if w in words]
    return min(hits) if want and len(hits) * 2 >= len(want) else 0.0


def nice_coverage(profile: ProfileView, posting: PostingView) -> float | None:
    """Share of hard nice-to-have skills the user lists (any level). None when there are none."""
    nice = hard_set(posting.requirements.nice_skills)
    return len(nice & user_skills(profile)) / len(nice) if nice else None

def is_scoring_fact(fact) -> bool:
    """Return whether a fact provides evidence for similarity scoring."""
    return (
        fact.kind in ("skill", "experience", "domain", "licence")
        and not (fact.kind == "skill" and fact.level == 0)
    )

def profile_text(profile: ProfileView) -> str:
    """Build profile text from target titles and valid scoring evidence."""
    parts = list(profile.target_titles)
    parts += [
        f.value
        for f in profile.facts
        if is_scoring_fact(f)
    ]
    return " ".join(parts)


def posting_text(posting: PostingView) -> str:
    return f"{posting.title}\n{posting.description}"


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def remove_stopwords() -> bool:
    """LEXICAL_STOPWORDS=remove drops English stop words in the lexical scorers (TF-IDF, BM25); default keep (X02)."""
    return get_settings().LEXICAL_STOPWORDS == "remove"


def lexical_tokens(text: str) -> list[str]:
    """BM25 tokens: `tokenize`, without sklearn's English stop words when LEXICAL_STOPWORDS=remove."""
    tokens = tokenize(text)
    return [t for t in tokens if t not in ENGLISH_STOP_WORDS] if remove_stopwords() else tokens


def title_matches(target: str, title: str) -> bool:
    """A target title matches when it shares at least two words with the job title (or all, if shorter)."""
    want, have = set(tokenize(target)), set(tokenize(title))
    return len(want & have) >= min(2, len(want))


def title_words(title: str) -> list[str]:
    """Role words of a job title: lowercase, abbreviations expanded (ML -> machine learning), level and
    filler words dropped (senior, intern, of...), a plural "s" removed (engineers -> engineer)."""
    words: list[str] = []
    for raw in _TITLE_WORD.findall(title.lower()):
        for w in TITLE_ABBREVIATIONS.get(raw, raw).split():
            if w in TITLE_IGNORED:
                continue
            if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
            words.append(w)
    return words


def title_cosine(target: str, title: str) -> float | None:
    """Embedding cosine of the two titles' role words mapped to 0..1 (see TITLE_COSINE_FLOOR).
    None when no embedder is available (e.g. fastembed configured but not installed)."""
    a, b = " ".join(title_words(target)), " ".join(title_words(title))
    if not a or not b:
        return None
    try:
        c = cosine(embed_one(a), embed_one(b))
    except Exception:  # noqa: BLE001 - any embedder failure means "no embeddings": fall back to word overlap
        return None
    return max(0.0, min(1.0, (c - TITLE_COSINE_FLOOR) / (1.0 - TITLE_COSINE_FLOOR)))


def title_similarity(target: str, title: str) -> float:
    """0..1: the share of the target's role words found in the job title (1.0 = every word, a text match),
    or the titles' embedding similarity when that is higher."""
    want, have = set(title_words(target)), set(title_words(title))
    if not want:
        return 0.0
    overlap = len(want & have) / len(want)
    if overlap == 1.0:
        return 1.0
    meaning = title_cosine(target, title)
    return max(overlap, meaning or 0.0)


def title_preference(profile: ProfileView, posting: PostingView) -> tuple[float, str] | None:
    """Best target title for this job: (0..1 similarity, plain words). None when the user set no targets."""
    if not profile.target_titles:
        return None
    best, target = max(((title_similarity(t, posting.title), t) for t in profile.target_titles),
                       key=lambda pair: pair[0])
    if best >= 1.0:
        return best, f"title matches your target '{target}'"
    if best >= 0.5:
        return best, f"title close to your target '{target}'"
    if best > 0:
        return best, f"title partly like your target '{target}'"
    return best, "title unlike your target titles"


def salary_preference(profile: ProfileView, posting: PostingView) -> tuple[float, str] | None:
    """Posting's yearly max pay vs the user's minimum: (0..1, plain words), see SALARY_FLOOR.
    None when either side is unknown."""
    if not (profile.min_salary_cad and posting.salary_max and posting.salary_unit != "unknown"):
        return None
    yearly = per_year(posting.salary_max, posting.salary_unit)
    ratio = yearly / profile.min_salary_cad
    value = max(0.0, min(1.0, (ratio - SALARY_FLOOR) / (1.0 - SALARY_FLOOR)))
    if ratio >= 1.0:
        return value, "pay meets your minimum"
    return value, f"pay tops out at {ratio:.0%} of your minimum"


def preference_breakdown(profile: ProfileView, posting: PostingView) -> tuple[float | None, str]:
    """Preferences category: mean of the title and salary scores we can compute (None if neither),
    and what matched in plain words, e.g. "title close to your target 'ML Engineer'; pay meets your minimum"."""
    parts = [p for p in (title_preference(profile, posting), salary_preference(profile, posting)) if p]
    if not parts:
        return None, ""
    return sum(v for v, _ in parts) / len(parts), "; ".join(text for _, text in parts)


def posting_vector(posting: PostingView) -> list[float]:
    """Mean of chunk embeddings when stored, else an embedding of title + description."""
    if posting.chunk_embeddings:
        return l2_normalize(list(np.mean(np.array(posting.chunk_embeddings), axis=0)))
    return list(embed_one(posting_text(posting)[:4000]))


def fact_vectors(profile: ProfileView) -> list[list[float]]:
    """Return embeddings from valid scoring evidence."""
    return [
        f.embedding or list(embed_one(f.value))
        for f in profile.facts
        if is_scoring_fact(f)
    ]


def embedding_texts(profile: ProfileView, postings: list[PostingView]) -> list[str]:
    """Every text the embedding scorers below will ask `embed_one` for when scoring `postings` for `profile`, so a
    service can fetch them in one batch (from the persistent cache, embedding only the misses) before scoring.
    Must follow posting_vector, fact_vectors, DenseCosineScorer, MaxSimScorer and title_cosine; a text missed here
    is still embedded on demand, one call at a time."""
    texts = [profile_text(profile)]
    texts += [f.value for f in profile.facts if is_scoring_fact(f) and not f.embedding]
    targets = [" ".join(title_words(t)) for t in profile.target_titles]
    for p in postings:
        if not p.chunk_embeddings:
            texts.append(posting_text(p)[:4000])
        reqs = ([s for s in p.requirements.must_skills if not is_soft(s)]
                or [s for s in p.requirements.nice_skills if not is_soft(s)])
        texts += [r.lower() for r in reqs]
        if targets:
            texts.append(" ".join(title_words(p.title)))
    texts += targets
    return [t for t in dict.fromkeys(texts) if t]


# ------------------------------------------------------------------ simple scorers
class SkillCoverageScorer:
    """Must-have coverage with taxonomy aliases (0..1). No must skills listed -> nice coverage, else 0.5."""

    name = "skill_coverage"

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        cov = must_coverage(profile, posting)
        if cov is not None:
            return cov
        nice = nice_coverage(profile, posting)
        return nice if nice is not None else 0.5


class JaccardScorer:
    """|user skills ∩ posting skills| / |user skills ∪ posting skills| (0..1)."""

    name = "jaccard"

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        a = {s for s in user_skills(profile) if not is_soft(s)}
        b = hard_set(posting.requirements.must_skills + posting.requirements.nice_skills)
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
        reqs = ([s for s in posting.requirements.must_skills if not is_soft(s)]
                or [s for s in posting.requirements.nice_skills if not is_soft(s)])
        facts = fact_vectors(profile)
        if not reqs or not facts:
            return 0.5 if not reqs else 0.0
        sims = [max(cosine(embed_one(r.lower()), f) for f in facts) for r in reqs]
        return max(0.0, min(1.0, sum(sims) / len(sims)))


# ------------------------------------------------------------------ corpus scorers
class TfidfCosineScorer:
    """TF-IDF cosine with profile-aware caching and empty vocabulary handling."""

    name = "tfidf_cosine"

    def __init__(self, candidates: list[PostingView]):
        self.vectorizer = TfidfVectorizer(
            token_pattern=r"[A-Za-z0-9+#&./-]+",
            lowercase=True,
            ngram_range=(1, 2),
            sublinear_tf=True,
            stop_words="english" if remove_stopwords() else None,
        )

        self._profile_vec = None
        self._cached_profile_text: str | None = None

        documents = [
            posting_text(p) for p in candidates
        ]

        analyzer = self.vectorizer.build_analyzer()

        # Check whether the corpus contains valid tokens.
        self._has_vocabulary = any(
            analyzer(document) for document in documents
        )

        if self._has_vocabulary:
            self.vectorizer.fit(documents)

    def score(
        self,
        profile: ProfileView,
        posting: PostingView,
    ) -> float:
        if not self._has_vocabulary:
            return 0.0

        current_text = profile_text(profile)

        # Refresh the cached vector when profile content changes.
        if (
            self._profile_vec is None
            or self._cached_profile_text != current_text
        ):
            self._profile_vec = self.vectorizer.transform(
                [current_text]
            )
            self._cached_profile_text = current_text

        doc = self.vectorizer.transform(
            [posting_text(posting)]
        )

        similarity = (
            self._profile_vec @ doc.T
        ).toarray()[0, 0]

        return float(
            max(0.0, min(1.0, similarity))
        )


class BM25Scorer:
    """BM25 with non-negative IDF and candidate-relative scores in 0..1."""

    name = "bm25"

    def __init__(
        self,
        profile: ProfileView,
        candidates: list[PostingView],
    ):
        self.ids = [p.id for p in candidates]

        docs = [
            lexical_tokens(posting_text(p)) or ["empty"]
            for p in candidates
        ] or [["empty"]]

        self.bm25 = BM25Okapi(docs)

        # Frequent terms must not negatively affect matching documents.
        self.bm25.idf = {
            term: max(0.0, float(value))
            for term, value in self.bm25.idf.items()
        }

        raw = (
            self.bm25.get_scores(lexical_tokens(profile_text(profile)))
            if candidates
            else []
        )

        top = float(max(raw)) if len(raw) else 0.0

        self.values = {
            pid: (
                max(0.0, min(1.0, float(score) / top))
                if top > 0
                else 0.0
            )
            for pid, score in zip(self.ids, raw, strict=True)
        }

    def score(
        self,
        profile: ProfileView,
        posting: PostingView,
    ) -> float:
        return self.values.get(posting.id, 0.0)


class HybridRRFScorer:
    """Reciprocal rank fusion of BM25 and dense cosine, with average ranks for tied scores, scaled so the best
    possible fusion (first on both) is 1.0.

    Ranks alone say nothing when there is nothing to rank against, so (QA review, Dec 7):
    - an empty profile (no target titles and no scoring facts) gives 0.0 for every posting;
    - a posting with no evidence on either side (BM25 0 and dense cosine 0) gives 0.0 instead of a tied rank;
    - a single candidate gives NEUTRAL (0.5): it is first by default, which is not a fit.
    """

    name = "hybrid_rrf"
    NEUTRAL = 0.5

    def __init__(
        self,
        profile: ProfileView,
        candidates: list[PostingView],
        bm25: BM25Scorer,
        dense: DenseCosineScorer,
    ):
        def ranks(values: dict[int, float]) -> dict[int, float]:
            """1-based ranks by descending value; ties share the average of the positions they occupy."""
            order = sorted(
                values,
                key=lambda pid: -values[pid],
            )

            result: dict[int, float] = {}
            i = 0

            while i < len(order):
                j = i + 1

                # Find all candidates with the same score.
                while (
                    j < len(order)
                    and values[order[j]] == values[order[i]]
                ):
                    j += 1

                # Average the positions occupied by tied candidates.
                average_rank = (i + 1 + j) / 2.0

                for pid in order[i:j]:
                    result[pid] = average_rank

                i = j

            return result

        if not profile_text(profile).strip():
            self.values = {p.id: 0.0 for p in candidates}
            return

        v_bm25 = {p.id: bm25.score(profile, p) for p in candidates}
        v_dense = {p.id: dense.score(profile, p) for p in candidates}

        if len(candidates) == 1:
            self.values = {p.id: self.NEUTRAL if v_bm25[p.id] > 0 or v_dense[p.id] > 0 else 0.0
                           for p in candidates}
            return

        r_bm25 = ranks(v_bm25)
        r_dense = ranks(v_dense)

        best = 2 / (RRF_K + 1)

        self.values = {
            pid: (
                1 / (RRF_K + r_bm25[pid])
                + 1 / (RRF_K + r_dense[pid])
            ) / best
            if v_bm25[pid] > 0 or v_dense[pid] > 0 else 0.0
            for pid in r_bm25
        }

    def score(
        self,
        profile: ProfileView,
        posting: PostingView,
    ) -> float:
        return self.values.get(posting.id, 0.0)


# ------------------------------------------------------------------ weighted
class WeightedScorer:
    """Category weights (skills 40, experience 15, location 15, education 10, domain 10, preferences 10),
    renormalized over the categories we actually know, then blended with direction when the user has target
    titles (ml/direction.py). `breakdown` also returns coverage."""

    name = "weighted"

    def __init__(self, now: datetime | None = None):
        self.now = now or datetime.now(UTC)

    def breakdown(self, profile: ProfileView, posting: PostingView, gates: list[Gate] | None = None,
                  with_direction: bool = True) -> tuple[float, float, dict[str, float | None]]:
        """(fit, coverage, categories). With target titles the fit is blended with direction
        (ml/direction.py); `with_direction=False` returns the skill-side fit alone."""
        gates = gates or evaluate_gates(profile, posting, self.now)
        g = {x.name: x.status for x in gates}
        req = posting.requirements
        cats: dict[str, float | None] = {}

        cov = must_coverage(profile, posting)
        nice_cov = nice_coverage(profile, posting)
        if cov is None and nice_cov is None:
            cats["skills"] = None
        else:
            cats["skills"] = (cov if cov is not None else nice_cov) * 0.85 + (nice_cov or 0.0) * 0.15

        years = user_years(profile)
        need, _ = required_years(posting)  # stated years, else what a mid/senior title implies; entry: None
        if not need:
            cats["experience"] = 1.0 if cov is None or cov > 0 else 0.5
        elif years is None:
            cats["experience"] = None
        else:
            relevant = 1.0 if cov is None else 0.3 + 0.7 * cov  # years in another field count less
            cats["experience"] = min(1.0, years / need) * relevant

        loc = [g.get("location"), g.get("work_mode")]
        if "UNKNOWN" in loc:
            cats["location"] = None
        else:
            in_city = any(x.name == "location" and ("one of your cities" in x.reason or "Remote" in x.reason
                                                   or RELOCATE_MATCH in x.reason
                                                   or "haven't limited" in x.reason) for x in gates)
            mode_ok = not profile.work_modes or posting.work_mode in profile.work_modes
            cats["location"] = (0.6 if in_city else 0.0) + (0.4 if mode_ok else 0.0)

        cats["education"] = {"PASS": 1.0, "FAIL": 0.0}.get(g.get("education", "UNKNOWN"))
        if is_degree_stretch(gates):
            cats["education"] = STRETCH_EDUCATION  # aim_high: a master's job with a bachelor's sits lower

        user_domains = {f.value.lower() for f in profile.facts_of("domain")}
        cats["domain"] = (len(user_domains & {d.lower() for d in req.domain}) / len(req.domain)
                          if req.domain and user_domains else None)

        cats["preferences"] = preference_breakdown(profile, posting)[0]  # graded title + salary, 0..1

        known = {k: v for k, v in cats.items() if v is not None}
        known_weight = sum(WEIGHTS[k] for k in known)
        value = sum(WEIGHTS[k] * v for k, v in known.items()) / known_weight if known_weight else 0.0
        if is_stale(profile, posting, self.now):
            value = max(0.0, value - FRESHNESS_PENALTY)
        if with_direction:
            value = direction.blend(profile, posting, value)
        return value, known_weight / 100, cats

    def score(self, profile: ProfileView, posting: PostingView) -> float:
        return self.breakdown(profile, posting)[0]


def is_stale(profile: ProfileView, posting: PostingView, now: datetime) -> bool:
    """Older than the user's posted window but still open (the posted_window gate PASSes it)."""
    days = posted_days(posting, now)
    return days is not None and days > profile.posted_within_days and posting.status == "active"


def build_scorers(profile: ProfileView, candidates: list[PostingView], now: datetime | None = None) -> list:
    """All base scorers for one profile and candidate set (the learned scorer wraps these, see ml/score.py)."""
    dense = DenseCosineScorer()
    bm25 = BM25Scorer(profile, candidates)
    return [SkillCoverageScorer(), JaccardScorer(), TfidfCosineScorer(candidates), bm25, dense, MaxSimScorer(),
            HybridRRFScorer(profile, candidates, bm25, dense), WeightedScorer(now)]


BASE_SCORER_NAMES = ["skill_coverage", "jaccard", "tfidf_cosine", "bm25", "dense_cosine", "maxsim", "hybrid_rrf",
                     "weighted"]
