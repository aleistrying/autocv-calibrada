"""Embedders: `fake` (deterministic hashing, 384 dims, no downloads) and `fastembed` (bge-small, ONNX)."""

import hashlib
import math
import re
from functools import lru_cache

from backend.app.config import get_settings

DIM = 384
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

        from fastembed import TextEmbedding  # optional dependency: pip install -r requirements-extras.txt

        # FASTEMBED_CACHE_PATH lets the Docker image ship the model (downloaded at build time).
        self.model = TextEmbedding(model_name=model_name, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"))

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [l2_normalize([float(x) for x in v]) for v in self.model.embed(texts)]


@lru_cache
def get_embedder():
    """The configured embedder (cached per process)."""
    s = get_settings()
    if s.EMBED_PROVIDER == "fastembed":
        return FastEmbedEmbedder(s.EMBED_MODEL)
    if s.EMBED_PROVIDER != "fake":
        raise ValueError(f"Unknown EMBED_PROVIDER={s.EMBED_PROVIDER!r} (use fake or fastembed)")
    return FakeEmbedder()


@lru_cache(maxsize=4096)
def embed_one(text: str) -> tuple[float, ...]:
    """Cached single-text embedding (skills and short phrases are embedded many times)."""
    return tuple(get_embedder().embed([text])[0])


def cosine(a, b) -> float:
    """Cosine of two L2-normalized vectors (= dot product)."""
    return float(sum(x * y for x, y in zip(a, b, strict=False)))
