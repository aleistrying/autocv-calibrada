"""Persistent embedding cache: hits and misses, model/size isolation, and scoring that reuses stored vectors."""

import pytest
from sqlalchemy import select, text

from ai import embedding_cache, embeddings
from ai.embedding_cache import embed_cached
from ai.embeddings import FakeEmbedder, clear_memo, text_key
from backend.app.config import get_settings
from backend.app.models import EmbeddingCacheEntry, Posting, User
from backend.app.services.demo_data import seed
from backend.app.services.jobs import posting_view, rescore_user
from ml.scorers import posting_text


class Counting:
    """A tiny embedder that records every text it is asked to embed."""

    name = "counting"

    def __init__(self, model="count-model", dim=4):
        self.model, self.dim, self.seen = model, dim, []

    def embed(self, texts):
        self.seen.extend(texts)
        return [[float(len(t) % 7 + 1)] + [0.5] * (self.dim - 1) for t in texts]


class Spy(FakeEmbedder):
    """The fake embedder (same model id and size, so it reads the same cache rows), recording what it embeds."""

    name = "spy"

    def __init__(self):
        self.seen = []

    def embed(self, texts):
        self.seen.extend(texts)
        return super().embed(texts)


@pytest.fixture(autouse=True)
def _fresh_memo():
    clear_memo()
    yield
    clear_memo()


@pytest.fixture
def cache_on(monkeypatch):
    monkeypatch.setenv("EMBED_CACHE", "on")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("EMBED_CACHE")
    get_settings.cache_clear()


def rows(session):
    return session.execute(select(EmbeddingCacheEntry.embed_model, EmbeddingCacheEntry.embed_dim,
                                  EmbeddingCacheEntry.text_sha256)).all()


def test_miss_then_hit_from_the_table(session):
    e = Counting()
    first = embed_cached(session, ["python developer", "sql", "python developer"], e)
    assert e.seen == ["python developer", "sql"]  # deduplicated, one batch
    assert len(rows(session)) == 2
    clear_memo()  # a new process: only the table remembers
    second = embed_cached(session, ["sql", "  python developer\r\n", "kubernetes"], e)
    assert e.seen[2:] == ["kubernetes"]  # the two known texts came from the table (whitespace is normalized)
    assert second[0] == first[1] and second[1] == first[0]
    assert len(rows(session)) == 3


def test_auto_mode_skips_the_table_for_the_fake_embedder(session):
    assert not embedding_cache.cache_enabled(FakeEmbedder())
    assert embedding_cache.cache_enabled(Counting())
    embed_cached(session, ["anything"], FakeEmbedder())
    assert rows(session) == []


def test_models_and_sizes_never_mix(session):
    small, titan = Counting("BAAI/bge-small-en-v1.5", 384), Counting("amazon.titan-embed-text-v2:0", 1024)
    a = embed_cached(session, ["data analyst"], small)[0]
    b = embed_cached(session, ["data analyst"], titan)[0]
    assert (len(a), len(b)) == (384, 1024)
    assert titan.seen == ["data analyst"]  # the 384-dim row was not a hit for Titan
    key = text_key("data analyst")
    assert set(rows(session)) == {("BAAI/bge-small-en-v1.5", 384, key), ("amazon.titan-embed-text-v2:0", 1024, key)}
    clear_memo()
    embed_cached(session, ["data analyst"], small)
    embed_cached(session, ["data analyst"], titan)
    assert small.seen == titan.seen == ["data analyst"]  # each found its own row


def test_a_stored_vector_of_the_wrong_size_is_not_used(session):
    e = Counting(dim=4)
    store = embedding_cache.DbVectorStore(session)
    store.put_many(e.model, e.dim, {text_key("odd"): [1.0, 0.0]})  # corrupt row: 2 values under dim 4
    assert len(embed_cached(session, ["odd"], e)[0]) == 4
    assert e.seen == ["odd"]


def test_a_database_without_the_table_still_embeds(session):
    session.execute(text("DROP TABLE embedding_cache"))
    e = Counting()
    assert len(embed_cached(session, ["still works"], e)) == 1
    assert e.seen == ["still works"]
    session.rollback()


def test_scoring_reads_cached_posting_vectors_instead_of_embedding(session, cache_on, monkeypatch):
    seed(session)  # ingest + rescore with the cache on: chunks, facts and every scoring text are stored
    session.commit()
    stored = len(rows(session))
    assert stored > 0
    postings = session.scalars(select(Posting)).all()
    clear_memo()  # as after a restart, or on the demo server after the database was copied over
    spy = Spy()
    monkeypatch.setattr(embeddings, "get_embedder", lambda: spy)
    monkeypatch.setattr(embedding_cache, "get_embedder", lambda: spy)
    for user in session.scalars(select(User)).all():
        assert rescore_user(session, user, force=True) > 0
    assert not {posting_text(posting_view(p))[:4000] for p in postings} & set(spy.seen)
    assert spy.seen == []  # everything the scorers needed was already in the table
    assert len(rows(session)) == stored


def test_cosine_equals_the_plain_python_sum():
    """cosine() uses math.sumprod for speed (the Radar's ranking calls it millions of times); same value."""
    import random

    from ai.embeddings import cosine

    rng = random.Random(7)
    for _ in range(50):
        a = [rng.uniform(-1, 1) for _ in range(384)]
        b = [rng.uniform(-1, 1) for _ in range(384)]
        assert abs(cosine(a, b) - float(sum(x * y for x, y in zip(a, b, strict=False)))) < 1e-12
