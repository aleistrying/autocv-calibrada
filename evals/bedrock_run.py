"""`python -m evals.run` plus the token and cost totals of the run, for comparing Bedrock models.

    AWS_PROFILE=<profile> LLM_PROVIDER=bedrock LLM_MODEL=<id> BEDROCK_REGION=<region> \
      python -m evals.bedrock_run OUT_DIR --suite agent --suite rag_quality

Every other argument goes to `evals.run`. After it finishes, OUT_DIR/usage.json holds ai.llm.call_stats() (calls,
errors, input/output tokens, cost in USD from the price table) plus the Titan embedding calls and tokens. The
totals are process-wide, so they include the judge calls of rag_quality and the retries that `complete_json` makes.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from ai.embeddings import TITAN_PRICE_PER_M, embed_stats
from ai.llm import call_stats
from evals import run as eval_run


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    sys.argv = ["evals.run", *sys.argv[2:]]
    start = time.time()
    code = 0
    try:
        eval_run.main()
    except SystemExit as e:
        code = int(e.code or 0)
    embed = {"embed_calls": embed_stats["calls"], "embed_input_tokens": embed_stats["input_tokens"],
             "embed_cost_usd": embed_stats["input_tokens"] * TITAN_PRICE_PER_M / 1_000_000}
    (out / "usage.json").write_text(json.dumps({**call_stats(), **embed, "wall_seconds": round(time.time() - start)},
                                               indent=2))
    sys.exit(code)


if __name__ == "__main__":
    main()
