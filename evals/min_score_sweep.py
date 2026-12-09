"""Where should the RAG no-match floor sit for the active embedder? (X06's method, for any EMBED_PROVIDER)

    EMBED_PROVIDER=bedrock_titan AWS_PROFILE=<profile> python -m evals.min_score_sweep [--json OUT]

Top-hit cosine of `ai.rag.vector_search` on the demo postings for (a) queries that should find something: the 10
retrieval-eval queries and the answerable search_postings questions, and (b) queries that should not: the
assistant's no-match questions plus a few off-topic ones written for this sweep (synthetic). It prints each score
and the gap between the lowest answerable score and the highest no-match score; the floor belongs inside that gap.
It reports a candidate (the gap's midpoint, rounded down to 0.05), not a verdict: the gap rests on few queries.
"""

from __future__ import annotations

import argparse
import json

import yaml

from ai.embeddings import embed_key
from ai.rag import min_score, vector_search
from backend.app.config import REPO_ROOT, get_settings
from evals.sandbox import seeded_session, user_by_key

OFF_TOPIC = [  # synthetic: nothing in the demo postings is about these
    "parental leave policy at NASA", "best sourdough starter recipe", "how do I repair a bicycle chain",
    "football world cup schedule", "symptoms of the common cold", "history of the Roman aqueducts",
    "what is the weather in Lisbon this weekend", "chess opening for beginners",
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args()
    questions = yaml.safe_load((REPO_ROOT / "data" / "fixtures" / "agent_questions.yaml").read_text("utf-8"))
    retrieval = yaml.safe_load((REPO_ROOT / "evals" / "datasets" / "retrieval.yaml").read_text("utf-8"))
    positives = [q["query"] for q in retrieval] + [q["question"] for q in questions
                                                   if q["expected_tool"] == "search_postings"
                                                   and not q.get("expect_no_match") and not q.get("injection")]
    negatives = [q["question"] for q in questions
                 if q.get("expect_no_match") and q["expected_tool"] == "search_postings"]
    negatives += OFF_TOPIC
    with seeded_session() as session:
        user = user_by_key(session, "ana")

        def top(query: str) -> float:
            hits = vector_search(session, user.id, query, k=1)
            return hits[0].score if hits else 0.0

        pos = {q: top(q) for q in positives}
        neg = {q: top(q) for q in negatives}
    low_pos, high_neg = min(pos.values()), max(neg.values())
    mid = (low_pos + high_neg) / 2
    out = {"embedder": get_settings().EMBED_PROVIDER, "key": list(embed_key()), "current_floor": min_score(),
           "lowest_answerable": round(low_pos, 3), "highest_no_match": round(high_neg, 3),
           "gap_midpoint": round(mid, 3), "candidate_floor": int(mid * 20) / 20,
           "answerable": {k: round(v, 3) for k, v in pos.items()}, "no_match": {k: round(v, 3) for k, v in neg.items()}}
    print(json.dumps(out, indent=2))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
