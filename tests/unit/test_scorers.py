"""Unit and regression tests for matching scorers."""

from datetime import timedelta

import pytest

from ml.contracts import FactView, PostingView, ProfileView
from ml.fixture_views import REFERENCE_NOW
from ml.scorers import (
    BM25Scorer,
    HybridRRFScorer,
    MaxSimScorer,
    TfidfCosineScorer,
    fact_vectors,
    profile_text,
)


def _profile(skills: list[str]) -> ProfileView:
    return ProfileView(
        user_id=1,
        facts=[
            FactView(id=i, kind="skill", value=skill, level=2)
            for i, skill in enumerate(skills, start=1)
        ],
    )


def _posting(posting_id: int, text: str) -> PostingView:
    return PostingView(
        id=posting_id,
        title="",
        company="Example",
        description=text,
        city="Ottawa",
        province="ON",
        country="CA",
        work_mode="hybrid",
        published_at=REFERENCE_NOW - timedelta(days=2),
        status="active",
    )


@pytest.fixture
def common_term_postings():
    return [
        _posting(1, "python sql excel tableau"),
        _posting(2, "python sql excel tableau"),
        _posting(3, "python sql excel tableau"),
        _posting(4, "python sql excel tableau"),
        _posting(5, "python sql excel powerbi"),
    ]


@pytest.mark.parametrize(
    "skills",
    [
        ["python"],
        ["powerbi"],
        ["python", "powerbi"],
        ["python", "sql", "excel", "powerbi"],
        ["nursing"],
    ],
)
def test_bm25_scores_are_in_range(skills, common_term_postings):
    profile = _profile(skills)
    scorer = BM25Scorer(profile, common_term_postings)

    scores = [
        scorer.score(profile, posting)
        for posting in common_term_postings
    ]

    assert all(0.0 <= score <= 1.0 for score in scores), scores


def test_bm25_ranks_rare_matching_skill_first(common_term_postings):
    profile = _profile(["python", "powerbi"])
    scorer = BM25Scorer(profile, common_term_postings)

    scores = [
        scorer.score(profile, posting)
        for posting in common_term_postings
    ]

    assert scores[4] > max(scores[:4])


def test_bm25_returns_zero_without_overlap(common_term_postings):
    profile = _profile(["nursing"])
    scorer = BM25Scorer(profile, common_term_postings)

    assert all(
        scorer.score(profile, posting) == 0.0
        for posting in common_term_postings
    )


def test_bm25_equal_documents_receive_equal_scores(
    common_term_postings,
):
    profile = _profile(["python", "sql"])
    scorer = BM25Scorer(profile, common_term_postings)

    scores = [
        scorer.score(profile, posting)
        for posting in common_term_postings
    ]

    assert scores[:4] == pytest.approx([scores[0]] * 4)


def test_bm25_empty_candidate_set():
    profile = _profile(["python"])
    scorer = BM25Scorer(profile, [])

    assert scorer.values == {}


def test_bm25_unknown_posting_returns_zero(common_term_postings):
    profile = _profile(["python"])
    scorer = BM25Scorer(profile, common_term_postings)

    unknown = _posting(999, "python")

    assert scorer.score(profile, unknown) == 0.0


def test_bm25_is_deterministic(common_term_postings):
    profile = _profile(["python", "powerbi"])

    first = BM25Scorer(profile, common_term_postings)
    second = BM25Scorer(profile, common_term_postings)

    assert first.values == second.values


def test_bm25_common_terms_do_not_penalize_matching_documents():
    profile = _profile(["python", "powerbi"])

    postings = [
        _posting(1, "python sql excel tableau"),
        _posting(2, "python sql excel tableau"),
        _posting(3, "python sql excel tableau"),
        _posting(4, "python sql excel tableau"),
        _posting(5, "python sql excel powerbi"),
    ]

    scorer = BM25Scorer(profile, postings)

    assert all(
        scorer.score(profile, posting) >= 0.0
        for posting in postings
    )

class _FixedScorer:
    """Return controlled scores to isolate rank fusion behavior."""

    def __init__(self, values):
        self.values = values

    def score(self, profile, posting):
        return self.values.get(posting.id, 0.0)


def test_rrf_equal_scores_receive_equal_fused_scores():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Python analyst"),
        _posting(3, "Mechanical engineer"),
    ]

    bm25 = _FixedScorer({1: 0.9, 2: 0.9, 3: 0.2})
    dense = _FixedScorer({1: 0.8, 2: 0.8, 3: 0.1})

    scorer = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    assert scorer.values[1] == pytest.approx(
        scorer.values[2]
    )


def test_rrf_is_independent_of_candidate_order():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Python analyst"),
        _posting(3, "Mechanical engineer"),
    ]

    bm25 = _FixedScorer({1: 0.9, 2: 0.9, 3: 0.2})
    dense = _FixedScorer({1: 0.8, 2: 0.8, 3: 0.1})

    first = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    second = HybridRRFScorer(
        profile, list(reversed(postings)), bm25, dense
    )

    assert first.values == pytest.approx(second.values)


def test_rrf_consensus_top_candidate_scores_one():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Mechanical engineer"),
    ]

    bm25 = _FixedScorer({1: 0.9, 2: 0.2})
    dense = _FixedScorer({1: 0.8, 2: 0.1})

    scorer = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    assert scorer.values[1] == pytest.approx(1.0)
    assert scorer.values[1] > scorer.values[2]


def test_rrf_scores_are_in_range():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Data analyst"),
        _posting(3, "Mechanical engineer"),
    ]

    bm25 = _FixedScorer({1: 0.9, 2: 0.5, 3: 0.1})
    dense = _FixedScorer({1: 0.5, 2: 0.9, 3: 0.1})

    scorer = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    assert all(
        0.0 <= value <= 1.0
        for value in scorer.values.values()
    )


def test_rrf_empty_candidate_set():
    profile = _profile(["python"])
    empty = _FixedScorer({})

    scorer = HybridRRFScorer(
        profile, [], empty, empty
    )

    assert scorer.values == {}


def test_rrf_unknown_posting_returns_zero():
    profile = _profile(["python"])

    postings = [_posting(1, "Python developer")]
    fixed = _FixedScorer({1: 0.9})

    scorer = HybridRRFScorer(
        profile, postings, fixed, fixed
    )

    unknown = _posting(999, "Unknown posting")

    assert scorer.score(profile, unknown) == 0.0

def test_rrf_all_candidates_tied():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Python analyst"),
        _posting(3, "Python engineer"),
    ]

    bm25 = _FixedScorer({1: 0.5, 2: 0.5, 3: 0.5})
    dense = _FixedScorer({1: 0.5, 2: 0.5, 3: 0.5})

    scorer = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    expected = 61 / 62

    assert scorer.values == pytest.approx({
        1: expected,
        2: expected,
        3: expected,
    })


def test_rrf_ties_in_middle_positions():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Data analyst"),
        _posting(3, "Data engineer"),
        _posting(4, "Mechanical engineer"),
    ]

    scores = {1: 0.9, 2: 0.5, 3: 0.5, 4: 0.1}

    bm25 = _FixedScorer(scores)
    dense = _FixedScorer(scores)

    scorer = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    assert scorer.values == pytest.approx({
        1: 1.0,
        2: 61 / 62.5,
        3: 61 / 62.5,
        4: 61 / 64,
    })


def test_rrf_one_scorer_can_break_a_tie():
    profile = _profile(["python"])

    postings = [
        _posting(1, "Python developer"),
        _posting(2, "Python analyst"),
    ]

    bm25 = _FixedScorer({1: 0.8, 2: 0.8})
    dense = _FixedScorer({1: 0.9, 2: 0.4})

    scorer = HybridRRFScorer(
        profile, postings, bm25, dense
    )

    assert scorer.values[1] > scorer.values[2]

@pytest.fixture
def tfidf_postings():
    return [
        _posting(1, "python sql pandas"),
        _posting(2, "autocad solidworks"),
        _posting(3, "nursing patient care"),
    ]

def test_tfidf_handles_different_profiles(tfidf_postings):
    first_profile = _profile(["python", "sql"])
    second_profile = _profile(["autocad", "solidworks"])

    second_profile.user_id = 2

    scorer = TfidfCosineScorer(tfidf_postings)

    first_scores = [
        scorer.score(first_profile, posting)
        for posting in tfidf_postings
    ]

    second_scores = [
        scorer.score(second_profile, posting)
        for posting in tfidf_postings
    ]

    assert first_scores[0] > first_scores[1]
    assert second_scores[1] > second_scores[0]

def test_tfidf_handles_updated_profile(tfidf_postings):
    profile = _profile(["python", "sql"])

    scorer = TfidfCosineScorer(tfidf_postings)

    original_score = scorer.score(
        profile, tfidf_postings[1]
    )

    profile.facts = _profile(
        ["autocad", "solidworks"]
    ).facts

    updated_score = scorer.score(
        profile, tfidf_postings[1]
    )

    assert updated_score > original_score

def test_tfidf_handles_empty_vocabulary():
    profile = _profile(["python"])

    postings = [
        _posting(1, "!!!"),
        _posting(2, "???"),
    ]

    scorer = TfidfCosineScorer(postings)

    assert scorer.score(profile, postings[0]) == 0.0
    assert scorer.score(profile, postings[1]) == 0.0

def test_tfidf_handles_empty_candidates():
    profile = _profile(["python"])
    posting = _posting(1, "python developer")

    scorer = TfidfCosineScorer([])

    assert scorer.score(profile, posting) == 0.0

@pytest.mark.parametrize(
    "skills",
    [
        ["python"],
        ["python", "sql"],
        ["autocad", "solidworks"],
        ["nursing"],
        ["unrelatedskill"],
        [],
    ],
)
def test_tfidf_scores_are_in_range(
    skills, tfidf_postings
):
    profile = _profile(skills)
    scorer = TfidfCosineScorer(tfidf_postings)

    scores = [
        scorer.score(profile, posting)
        for posting in tfidf_postings
    ]

    assert all(
        0.0 <= score <= 1.0
        for score in scores
    )

def test_tfidf_returns_zero_without_overlap(
    tfidf_postings
):
    profile = _profile(["unrelatedskill"])

    scorer = TfidfCosineScorer(tfidf_postings)

    scores = [
        scorer.score(profile, posting)
        for posting in tfidf_postings
    ]

    assert scores == pytest.approx(
        [0.0, 0.0, 0.0]
    )

def test_profile_text_excludes_level_zero_skills():
    profile = _profile(["python", "docker"])
    profile.facts[1].level = 0

    result = profile_text(profile)

    assert "python" in result
    assert "docker" not in result

@pytest.mark.parametrize("level", [1, 2, 3, None])
def test_profile_text_preserves_positive_skill_evidence(level):
    profile = _profile(["python"])
    profile.facts[0].level = level

    assert "python" in profile_text(profile)

@pytest.mark.parametrize(
    "kind",
    ["experience", "domain", "licence"],
)
def test_profile_text_preserves_non_skill_facts(kind):
    profile = ProfileView(
        user_id=1,
        facts=[
            FactView(
                id=1,
                kind=kind,
                value="example evidence",
                level=0,
            )
        ],
    )

    assert "example evidence" in profile_text(profile)

def test_fact_vectors_excludes_level_zero_skills():
    profile = _profile(["python", "docker"])

    profile.facts[0].embedding = [1.0, 0.0]
    profile.facts[1].embedding = [0.0, 1.0]
    profile.facts[1].level = 0

    result = fact_vectors(profile)

    assert result == [[1.0, 0.0]]

@pytest.mark.parametrize("level", [1, 2, 3, None])
def test_fact_vectors_preserves_positive_skill_evidence(level):
    profile = _profile(["python"])
    profile.facts[0].level = level
    profile.facts[0].embedding = [1.0, 0.0]

    assert fact_vectors(profile) == [[1.0, 0.0]]

@pytest.mark.parametrize(
    "kind",
    ["experience", "domain", "licence"],
)
def test_fact_vectors_preserves_non_skill_facts(kind):
    profile = ProfileView(
        user_id=1,
        facts=[
            FactView(
                id=1,
                kind=kind,
                value="example evidence",
                level=0,
                embedding=[1.0, 0.0],
            )
        ],
    )

    assert fact_vectors(profile) == [[1.0, 0.0]]

def test_maxsim_returns_zero_for_level_zero_skill(monkeypatch):
    profile = _profile(["python"])
    profile.facts[0].level = 0
    profile.facts[0].embedding = [1.0, 0.0]

    posting = _posting(1, "Python developer")
    posting.requirements.must_skills = ["python"]

    monkeypatch.setattr(
        "ml.scorers.embed_one",
        lambda text: [1.0, 0.0],
    )

    scorer = MaxSimScorer()

    assert scorer.score(profile, posting) == 0.0

@pytest.mark.parametrize("level", [1, 2, 3, None])
def test_maxsim_preserves_positive_skill_evidence(
    level, monkeypatch
):
    profile = _profile(["python"])
    profile.facts[0].level = level
    profile.facts[0].embedding = [1.0, 0.0]

    posting = _posting(1, "Python developer")
    posting.requirements.must_skills = ["python"]

    monkeypatch.setattr(
        "ml.scorers.embed_one",
        lambda text: [1.0, 0.0],
    )

    scorer = MaxSimScorer()

    assert scorer.score(profile, posting) == pytest.approx(1.0)

def test_rrf_empty_profile_scores_zero():
    """QA review: rank-only fusion gave the first posting 1.0 even for a profile with nothing in it."""
    postings = [_posting(1, "Python developer"), _posting(2, "Mechanical engineer")]
    bm25 = _FixedScorer({1: 0.0, 2: 0.0})
    dense = _FixedScorer({1: 0.0, 2: 0.0})

    scorer = HybridRRFScorer(ProfileView(user_id=1), postings, bm25, dense)

    assert scorer.values == {1: 0.0, 2: 0.0}


def test_rrf_single_candidate_is_neutral_not_a_perfect_fit():
    postings = [_posting(1, "Python developer")]

    scorer = HybridRRFScorer(_profile(["python"]), postings, _FixedScorer({1: 0.3}), _FixedScorer({1: 0.2}))

    assert scorer.values[1] == HybridRRFScorer.NEUTRAL == 0.5


def test_rrf_posting_with_no_evidence_on_either_side_scores_zero():
    postings = [_posting(1, "Python developer"), _posting(2, "Mechanical engineer")]

    scorer = HybridRRFScorer(_profile(["python"]), postings, _FixedScorer({1: 0.9, 2: 0.0}),
                             _FixedScorer({1: 0.8, 2: 0.0}))

    assert scorer.values[1] == pytest.approx(1.0) and scorer.values[2] == 0.0
