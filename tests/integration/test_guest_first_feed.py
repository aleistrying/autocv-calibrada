"""Regression: a brand-new guest (no facts, no preferences) loads the feed with an embedder that refuses blank text,
as Amazon Titan does. Before the fix the empty profile text reached the embedder and GET /v1/jobs/feed was a 500."""

import pytest

from ai import embedding_cache, embeddings, rag
from tests.unit.test_empty_embed_text import StrictEmbedder


@pytest.fixture
def strict_embedder(monkeypatch):
    e = StrictEmbedder()
    for module in (embeddings, embedding_cache, rag):
        monkeypatch.setattr(module, "get_embedder", lambda: e)
    embeddings.clear_memo()
    yield e
    embeddings.clear_memo()


def test_new_guest_first_feed_is_200_with_a_titan_like_embedder(client, strict_embedder):
    r = client.post("/v1/auth/demo", json={"user": "new"})
    assert r.status_code == 200, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    feed = client.get("/v1/jobs/feed", headers=headers)
    assert feed.status_code == 200, feed.text
    # No confirmed fact yet: the feed is empty (#202) and returns before anything is embedded; whatever was embedded
    # on the way (nothing, today) must never be blank text.
    assert feed.json()["items"] == []
    assert all(t.strip() for t in strict_embedder.seen)


def test_blank_rag_query_finds_nothing(seeded, strict_embedder):
    from evals.sandbox import user_by_key

    user = user_by_key(seeded, "ana")
    assert rag.vector_search(seeded, user.id, "   ") == []
