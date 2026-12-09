"""Embedder identity: Titan request mapping (Stubber, no network), per-row model + dim, no mixing, explicit re-embed."""

import io
import json

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber
from sqlalchemy import select

from ai import embeddings, rag
from ai.embeddings import EmbeddingMismatch, TitanEmbedder, cosine, embed_key
from backend.app.models import Posting, PostingChunk
from backend.app.services.demo_data import seed
from evals.sandbox import user_by_key


def _titan(dim=1024, **kw):
    client = boto3.client("bedrock-runtime", region_name="ca-central-1", aws_access_key_id="x",
                          aws_secret_access_key="y")
    return TitanEmbedder("amazon.titan-embed-text-v2:0", "ca-central-1", dim, client=client, **kw), Stubber(client)


def _body(dim, tokens=7):
    raw = json.dumps({"embedding": [3.0] + [0.0] * (dim - 1), "inputTextTokenCount": tokens}).encode()
    return {"body": StreamingBody(io.BytesIO(raw), len(raw)), "contentType": "application/json"}


@pytest.mark.parametrize("dim", [256, 512, 1024])
def test_titan_sends_dimensions_and_normalizes(dim):
    t, stub = _titan(dim)
    expected = {"modelId": "amazon.titan-embed-text-v2:0", "accept": "application/json",
                "contentType": "application/json",
                "body": json.dumps({"inputText": "hello", "dimensions": dim, "normalize": True})}
    stub.add_response("invoke_model", _body(dim), expected)
    embeddings.embed_stats.update(calls=0, input_tokens=0)
    with stub:
        (vec,) = t.embed(["hello"])
    assert len(vec) == dim and vec[0] == pytest.approx(1.0)  # L2-normalized on our side too
    assert embed_key(t) == ("amazon.titan-embed-text-v2:0", dim)
    assert embeddings.embed_stats == {"calls": 1, "input_tokens": 7}


def test_titan_refuses_unsupported_dimension():
    with pytest.raises(ValueError, match="256, 512, 1024"):
        _titan(384)


def test_titan_default_is_1024():
    assert _titan(0)[0].dim == 1024


def test_titan_retries_throttling(monkeypatch):
    monkeypatch.setattr(embeddings.time, "sleep", lambda s: None)
    t, stub = _titan(256)
    stub.add_client_error("invoke_model", "ThrottlingException", "slow down", 429)
    stub.add_response("invoke_model", _body(256))
    with stub:
        assert len(t.embed(["x"])[0]) == 256


def test_cosine_refuses_different_sizes():
    assert cosine([1.0, 0.0], [1.0, 0.0]) == 1.0
    with pytest.raises(EmbeddingMismatch):
        cosine([1.0] * 384, [1.0] * 1024)


def test_check_same_space():
    embeddings.check_same_space(("m", 384), ("m", 384))
    with pytest.raises(EmbeddingMismatch, match="reembed"):
        embeddings.check_same_space(("bge", 384), ("titan", 1024))


class _Wide:
    """A stand-in 1024-dim embedder (no network): same hashing as the fake, spread over 1024 buckets."""

    name = "bedrock_titan"
    model = "amazon.titan-embed-text-v2:0"
    dim = 1024

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * 1024
            for w in t.lower().split():
                v[hash(w) % 1024] += 1.0
            out.append(embeddings.l2_normalize(v))
        return out


def test_rows_record_model_and_dim_and_models_do_not_mix(monkeypatch, session):
    if True:  # one block, as before
        seed(session)
        user = user_by_key(session, "ana")
        rows = session.execute(select(PostingChunk.embed_model, PostingChunk.embed_dim).distinct()).all()
        assert rows == [("hash", 384)]
        assert rag.vector_search(session, user.id, "python data analyst")

        # Switch the active embedder without re-embedding: refused, not silently compared.
        monkeypatch.setattr(rag, "get_embedder", lambda: _Wide())
        with pytest.raises(EmbeddingMismatch, match="reembed"):
            rag.vector_search(session, user.id, "python data analyst")

        # Re-embed one posting explicitly: the two sizes now coexist, and each search sees only its own.
        first = session.scalars(select(Posting).order_by(Posting.id)).first()
        assert rag.index_posting(session, first) > 0
        kinds = set(session.execute(select(PostingChunk.embed_model, PostingChunk.embed_dim)).all())
        assert kinds == {("hash", 384), ("amazon.titan-embed-text-v2:0", 1024)}
        hits = rag.vector_search(session, user.id, first.title)
        assert {h.posting_id for h in hits} == {first.id}  # only the 1024-dim chunks were searched


def test_titan_has_its_own_no_match_floor():
    assert rag.DEFAULT_MIN_SCORE["bedrock_titan"] != rag.DEFAULT_MIN_SCORE["fastembed"]
