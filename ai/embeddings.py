"""Embedders: `fake` (deterministic hashing, 384 dims, no downloads), `fastembed` (bge-small, ONNX, 384 dims) and
`bedrock_titan` (Amazon Titan Text Embeddings V2 through Bedrock, 256/512/1024 dims, default 1024).

Every embedder has a `model` id and a `dim`. Stored vectors carry both (`embed_model`, `embed_dim` on the row), and
vectors from different models or sizes are never compared: `check_same_space` / `cosine` raise
`EmbeddingMismatch`, and searches only read rows of the active (model, dim). Switching embedders is explicit:
`python scripts/dev.py reembed`.
"""

import hashlib
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from backend.app.config import get_settings

DIM = 384
TITAN_DIMS = (256, 512, 1024)
TITAN_DEFAULT_DIM = 1024
# USD per 1M input tokens, Titan Text Embeddings V2 (ca-central-1, 2026-12).
TITAN_PRICE_PER_M = 0.10
_TITAN_RETRYABLE = {"ThrottlingException", "ServiceUnavailableException", "InternalServerException",
                    "ModelTimeoutException"}


class EmbeddingMismatch(ValueError):
    """Two vectors (or a vector and the active embedder) come from different models or sizes."""


# Process-wide totals of what Titan was asked, so an eval run can report tokens and cost.
embed_stats = {"calls": 0, "input_tokens": 0}
_TOKEN = re.compile(r"[a-z0-9+#&]+(?:[./-][a-z0-9+#&]+)*")
STOPWORDS = set("""a an and are as at be by can could did do does for from has have how i in is it its me my of on
or our please should tell that the their them there these this to us was we what when where which who why will with
would you your any about job jobs posting postings role roles""".split())


def _bucket(feature: str) -> tuple[int, float]:
    h = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    idx = int.from_bytes(h[:4], "little") % DIM
    sign = 1.0 if h[4] & 1 else -1.0
    return idx, sign


def l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0 else vec


class FakeEmbedder:
    """Hashing-trick embedder: word unigrams + bigrams + character trigrams. Deterministic and fast.

    It captures word overlap, not meaning ("nurse" and "RN" are unrelated to it). Good enough to
    exercise every code path; switch to fastembed for real semantic similarity.
    """

    name = "fake"
    model = "hash"
    dim = DIM

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    @staticmethod
    def _one(text: str) -> list[float]:
        counts: dict[str, float] = {}
        words = [w for w in _TOKEN.findall(text.lower()) if w not in STOPWORDS]
        for i, w in enumerate(words):
            feats = [(f"w:{w}", 1.0)]
            if i + 1 < len(words):
                feats.append((f"b:{w} {words[i + 1]}", 0.5))
            padded = f"#{w}#"
            feats += [(f"c:{padded[j:j + 3]}", 0.15) for j in range(len(padded) - 2)]
            for feat, weight in feats:
                counts[feat] = counts.get(feat, 0.0) + weight
        vec = [0.0] * DIM
        for feat, weight in counts.items():
            idx, sign = _bucket(feat)
            vec[idx] += sign * (1.0 + math.log(weight) if weight > 1 else weight)  # sublinear term frequency
        return l2_normalize(vec)


class FastEmbedEmbedder:
    """BAAI/bge-small-en-v1.5 via fastembed (ONNX runtime, no torch). Downloads the model once."""

    name = "fastembed"
    dim = DIM

    def __init__(self, model_name: str):
        import os

        self.model = model_name

        from fastembed import TextEmbedding  # optional dependency: pip install -r requirements-extras.txt

        # FASTEMBED_CACHE_PATH lets the Docker image ship the model (downloaded at build time).
        self._engine = TextEmbedding(model_name=model_name, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"))

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [l2_normalize([float(x) for x in v]) for v in self._engine.embed(texts)]


class TitanEmbedder:
    """Amazon Titan Text Embeddings V2 via bedrock-runtime `invoke_model`, one text per call (the API takes one).

    `dim` is 256, 512 or 1024 (EMBED_DIM; default 1024); vectors come back L2-normalized (`normalize: true`).
    Credentials from the standard AWS chain, as for the bedrock LLM provider. Throttling is retried with backoff.
    """

    name = "bedrock_titan"

    def __init__(self, model_id: str, region: str, dim: int = 0, max_retries: int = 5, client=None):
        dim = dim or TITAN_DEFAULT_DIM
        if dim not in TITAN_DIMS:
            raise ValueError(f"bedrock_titan: EMBED_DIM must be one of {TITAN_DIMS}, not {dim}")
        self.model = model_id
        self.dim = dim
        self.max_retries = max_retries
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client("bedrock-runtime", region_name=region,
                                  config=Config(read_timeout=60, connect_timeout=10,
                                                retries={"max_attempts": 1, "mode": "standard"}))
        self.client = client

    def _one(self, text: str) -> list[float]:
        from botocore.exceptions import ClientError

        body = json.dumps({"inputText": text[:50_000], "dimensions": self.dim, "normalize": True})
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.client.invoke_model(modelId=self.model, body=body, accept="application/json",
                                                contentType="application/json")
                break
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "ClientError")
                if code in _TITAN_RETRYABLE and attempt < self.max_retries:
                    time.sleep(min(30.0, 1.0 * 2 ** attempt))
                    continue
                raise RuntimeError(f"bedrock_titan: {code}") from e  # the code only, never the message
        data = json.loads(resp["body"].read())
        vec = data["embedding"]
        if len(vec) != self.dim:
            raise EmbeddingMismatch(f"bedrock_titan returned {len(vec)} dims, expected {self.dim}")
        embed_stats["calls"] += 1
        embed_stats["input_tokens"] += int(data.get("inputTextTokenCount") or 0)
        return l2_normalize([float(x) for x in vec])

    def embed(self, texts: list[str]) -> list[list[float]]:
        if len(texts) <= 1:
            return [self._one(t) for t in texts]
        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(self._one, texts))


def embed_key(embedder=None) -> tuple[str, int]:
    """(model, dim) of an embedder: the identity stored beside every vector."""
    e = embedder or get_embedder()
    return e.model, e.dim


def check_same_space(a: tuple[str, int], b: tuple[str, int]) -> None:
    if a != b:
        raise EmbeddingMismatch(f"vectors from different embedders cannot be compared: {a[0]} ({a[1]} dims) vs "
                                f"{b[0]} ({b[1]} dims). Run `python scripts/dev.py reembed` after switching.")


@lru_cache
def get_embedder():
    """The configured embedder (cached per process)."""
    s = get_settings()
    if s.EMBED_PROVIDER == "fastembed":
        return FastEmbedEmbedder(s.EMBED_MODEL)
    if s.EMBED_PROVIDER == "bedrock_titan":
        return TitanEmbedder(s.BEDROCK_EMBED_MODEL, s.BEDROCK_EMBED_REGION, s.EMBED_DIM)
    if s.EMBED_PROVIDER != "fake":
        raise ValueError(f"Unknown EMBED_PROVIDER={s.EMBED_PROVIDER!r} (use fake, fastembed or bedrock_titan)")
    return FakeEmbedder()


@lru_cache(maxsize=4096)
def embed_one(text: str) -> tuple[float, ...]:
    """Cached single-text embedding (skills and short phrases are embedded many times)."""
    return tuple(get_embedder().embed([text])[0])


def cosine(a, b) -> float:
    """Cosine of two L2-normalized vectors (= dot product). Vectors of different sizes cannot be compared."""
    if len(a) != len(b):
        raise EmbeddingMismatch(f"cannot compare a {len(a)}-dim vector with a {len(b)}-dim one")
    return float(sum(x * y for x, y in zip(a, b, strict=False)))
