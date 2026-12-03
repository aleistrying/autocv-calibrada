"""Retrieval suite: recall@5 and MRR of the scoped vector search on labelled queries."""

from __future__ import annotations

import yaml

from ai.rag import vector_search
from backend.app.config import REPO_ROOT, get_settings
from evals.history import dataset_hash, make_run
from evals.metrics import mrr
from evals.sandbox import posting_ids_by_source_id, seeded_session, user_by_key

DATASET = REPO_ROOT / "evals" / "datasets" / "retrieval.yaml"


def run(run_id: str) -> list:
    queries = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    recalls, rrs = [], []
    with seeded_session() as session:
        ids = posting_ids_by_source_id(session)
        user = user_by_key(session, "ana")
        for q in queries:
            relevant = {ids[s] for s in q["relevant"] if s in ids}
            hits = [h.posting_id for h in vector_search(session, user.id, q["query"], k=5)]
            recalls.append(len(relevant & set(hits)) / len(relevant))
            rrs.append(mrr([h in relevant for h in hits]))
    s = get_settings()
    variant = f"{s.EMBED_PROVIDER}:{s.EMBED_MODEL if s.EMBED_PROVIDER != 'fake' else 'hash384'}"
    return [make_run("retrieval", variant, DATASET.name, dataset_hash(DATASET), len(queries),
                     {"recall_at_5": sum(recalls) / len(recalls), "mrr": sum(rrs) / len(rrs)}, run_id)]
