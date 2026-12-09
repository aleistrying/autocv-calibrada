"""Retrieval suite: how good is the context the RAG step hands to the LLM?

Per labelled query, on the tenant-scoped vector search (top 5):
  precision_at_5     share of retrieved postings that are relevant
  recall_at_5        share of relevant postings retrieved (= context recall)
  context_precision  rank-aware precision: are the relevant ones ranked first?
  mrr, ndcg_at_5     rank of the first / all relevant hits
"""

from __future__ import annotations

import yaml

from ai.embeddings import embed_key
from ai.rag import vector_search
from backend.app.config import REPO_ROOT, get_settings
from evals.history import dataset_hash, make_run
from evals.metrics import context_precision, context_recall, mrr, ndcg_at_k, precision_at_k
from evals.sandbox import posting_ids_by_source_id, seeded_session, user_by_key

DATASET = REPO_ROOT / "evals" / "datasets" / "retrieval.yaml"


def run(run_id: str) -> list:
    queries = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    m: dict[str, list[float]] = {k: [] for k in
                                 ["precision_at_5", "recall_at_5", "context_precision", "mrr", "ndcg_at_5"]}
    with seeded_session() as session:
        ids = posting_ids_by_source_id(session)
        user = user_by_key(session, "ana")
        for q in queries:
            relevant = {ids[s] for s in q["relevant"] if s in ids}
            hits = [h.posting_id for h in vector_search(session, user.id, q["query"], k=5)]
            rel = [h in relevant for h in hits]
            m["precision_at_5"].append(precision_at_k(rel, 5))
            m["recall_at_5"].append(context_recall(set(hits), relevant))
            m["context_precision"].append(context_precision(rel))
            m["mrr"].append(mrr(rel))
            m["ndcg_at_5"].append(ndcg_at_k([float(r) for r in rel], 5))
    s = get_settings()
    model, dim = embed_key()
    variant = f"{s.EMBED_PROVIDER}:{model}" + (f":{dim}" if s.EMBED_PROVIDER == "bedrock_titan" else "")
    return [make_run("retrieval", variant, DATASET.name, dataset_hash(DATASET), len(queries),
                     {k: sum(v) / len(v) for k, v in m.items()}, run_id)]
