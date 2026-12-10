"""Blank text is never sent to an embedder: Titan rejects empty input with a ValidationException, which made a
brand-new guest's first feed load (no facts, no preferences, so an empty profile text) return 500 on EC2."""

import pytest

from ai import embeddings
from ai.embeddings import FakeEmbedder, TitanEmbedder, embed_one, embed_texts


class StrictEmbedder:
    """Behaves like Titan on blank input (refuses it); hashes everything else like the fake embedder."""

    name = "strict"
    model = "hash"
    dim = embeddings.DIM

    def __init__(self):
        self.seen: list[str] = []

    def embed(self, texts):
        for t in texts:
            if not t.strip():
                raise RuntimeError("bedrock_titan: ValidationException")
        self.seen += texts
        return FakeEmbedder().embed(texts)


class _Store:
    def __init__(self):
        self.puts: dict[str, list[float]] = {}
        self.asked: list[str] = []

    def get_many(self, model, dim, keys):
        self.asked += keys
        return {}

    def put_many(self, model, dim, vectors):
        self.puts.update(vectors)


@pytest.fixture(autouse=True)
def _fresh_memo():
    embeddings.clear_memo()
    yield
    embeddings.clear_memo()


@pytest.mark.parametrize("blank", ["", "   ", "\n\t ", "\r\n"])
def test_blank_text_is_the_zero_vector_and_never_embedded_or_cached(blank):
    e, store = StrictEmbedder(), _Store()
    out = embed_texts([blank, "python developer", blank], embedder=e, store=store)
    assert out[0] == out[2] == [0.0] * e.dim
    assert any(out[1]) and e.seen == ["python developer"]
    blank_key = embeddings.text_key(blank)
    assert blank_key not in store.puts and blank_key not in store.asked  # the store never sees it either


def test_embed_one_of_blank_text_has_cosine_zero(monkeypatch):
    monkeypatch.setattr(embeddings, "get_embedder", lambda: StrictEmbedder())
    vec = embed_one("  ")
    assert embeddings.cosine(vec, embed_one("python")) == 0.0


def test_titan_embedder_never_calls_bedrock_for_blank_text():
    class _NoCalls:
        def invoke_model(self, **kw):
            raise AssertionError("Titan was called with blank text")

    t = TitanEmbedder("amazon.titan-embed-text-v2:0", "ca-central-1", 256, client=_NoCalls())
    assert t.embed([""]) == [[0.0] * 256]
    assert t.embed([" ", "\n"]) == [[0.0] * 256, [0.0] * 256]
