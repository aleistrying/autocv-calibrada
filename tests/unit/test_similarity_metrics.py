"""Verify similarity equivalence for L2-normalized vectors."""

import numpy as np
import pytest

from ai.embeddings import FakeEmbedder, cosine, l2_normalize


def test_l2_normalize_produces_unit_vector():
    vector = l2_normalize([3.0, 4.0])

    assert np.linalg.norm(vector) == pytest.approx(1.0)
    assert vector == pytest.approx([0.6, 0.8])


def test_l2_normalize_preserves_zero_vector():
    vector = l2_normalize([0.0, 0.0, 0.0])

    assert vector == [0.0, 0.0, 0.0]


@pytest.mark.parametrize(
    "a,b",
    [
        ([1.0, 0.0], [1.0, 0.0]),
        ([1.0, 0.0], [0.0, 1.0]),
        ([1.0, 0.0], [-1.0, 0.0]),
        ([3.0, 4.0], [4.0, 3.0]),
        ([1.0, 2.0, 3.0], [3.0, 2.0, 1.0]),
    ],
)
def test_cosine_equals_dot_product(a, b):
    u = l2_normalize(a)
    v = l2_normalize(b)

    expected = np.dot(u, v)

    assert cosine(u, v) == pytest.approx(expected)


@pytest.mark.parametrize(
    "a,b",
    [
        ([1.0, 0.0], [1.0, 0.0]),
        ([1.0, 0.0], [0.0, 1.0]),
        ([1.0, 0.0], [-1.0, 0.0]),
        ([3.0, 4.0], [4.0, 3.0]),
        ([1.0, 2.0, 3.0], [3.0, 2.0, 1.0]),
    ],
)
def test_euclidean_cosine_relationship(a, b):
    u = np.array(l2_normalize(a))
    v = np.array(l2_normalize(b))

    distance_squared = np.linalg.norm(u - v) ** 2
    expected = 2 - 2 * cosine(u, v)

    assert distance_squared == pytest.approx(expected)


def test_normalized_vectors_produce_identical_rankings():
    query = np.array(l2_normalize([1.0, 0.0]))

    candidates = np.array(
        [
            l2_normalize([1.0, 0.0]),
            l2_normalize([3.0, 4.0]),
            l2_normalize([0.0, 1.0]),
            l2_normalize([-3.0, 4.0]),
            l2_normalize([-1.0, 0.0]),
        ]
    )

    cosine_scores = np.array(
        [cosine(query, candidate) for candidate in candidates]
    )
    dot_scores = candidates @ query
    distances = np.linalg.norm(candidates - query, axis=1)

    cosine_ranking = np.argsort(-cosine_scores)
    dot_ranking = np.argsort(-dot_scores)
    euclidean_ranking = np.argsort(distances)

    np.testing.assert_array_equal(cosine_ranking, dot_ranking)
    np.testing.assert_array_equal(cosine_ranking, euclidean_ranking)


def test_fake_embeddings_are_normalized():
    embedder = FakeEmbedder()

    vectors = embedder.embed(
        [
            "Python SQL data analysis",
            "Mechanical engineering AutoCAD",
            "Nursing patient assessment",
        ]
    )

    for vector in vectors:
        assert len(vector) == 384
        assert np.linalg.norm(vector) == pytest.approx(1.0)


def test_fake_embedding_rankings_are_equivalent():
    embedder = FakeEmbedder()

    query = np.array(
        embedder.embed(["Python SQL data analyst"])[0]
    )

    candidates = np.array(
        embedder.embed(
            [
                "Python SQL data analyst",
                "SQL reporting and dashboards",
                "Mechanical engineering AutoCAD",
                "Nursing patient assessment",
                "Accounting financial reporting",
            ]
        )
    )

    cosine_scores = np.array(
        [cosine(query, candidate) for candidate in candidates]
    )
    dot_scores = candidates @ query
    distances = np.linalg.norm(candidates - query, axis=1)

    cosine_ranking = np.argsort(-cosine_scores)
    dot_ranking = np.argsort(-dot_scores)
    euclidean_ranking = np.argsort(distances)

    np.testing.assert_array_equal(cosine_ranking, dot_ranking)
    np.testing.assert_array_equal(cosine_ranking, euclidean_ranking)


def test_clipping_negative_similarity_introduces_ties():
    query = [1.0, 0.0]

    a = l2_normalize([-1.0, 1.0])
    b = l2_normalize([-1.0, 0.0])

    raw_a = cosine(query, a)
    raw_b = cosine(query, b)

    assert raw_a > raw_b
    assert max(0.0, raw_a) == max(0.0, raw_b)