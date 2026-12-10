"""Job-extraction eval for one Bedrock model, logged to MLflow with latency, cost and failure rates.

    AWS_PROFILE=<profile> LLM_PROVIDER=bedrock LLM_MODEL=amazon.nova-lite-v1:0 BEDROCK_REGION=us-east-1 \
      LLM_CACHE=off python -m evals.nova_extraction --code main [--prompt-version 3] [--repeat 1]

It runs the same `evals.suites.extraction` job pass (10 labelled postings, same metrics as the Haiku, Sonnet and
local runs in "calibrada-extraction") and adds what that suite does not record: the share of first answers that were
not schema-valid, latency p50/p95 per provider call, tokens and cost. `--code` labels which code produced the run
(main, pr194, ...) so runs from different branches sit side by side. Nothing is written to runs.jsonl.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics

import ai.llm as llm
from ai.llm import get_provider, price_per_m
from ai.prompts import load as load_prompt
from backend.app.config import get_settings
from evals.history import dataset_hash, git_sha, run_settings
from evals.suites import extraction
from evals.tracking import log_run


def percentile(values: list[float], q: float) -> float:
    xs = sorted(values)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else 0.0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--code", required=True, help="label of the code under test, e.g. main or pr194")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--prompt-version", help="pin job_extract to this version (default: latest)")
    args = ap.parse_args()
    if args.prompt_version:
        os.environ["PROMPT_PINS"] = f"job_extract={args.prompt_version}"
        get_settings.cache_clear()
    calls: list[dict] = []
    real_log_call = llm.log_call

    def spy(session, purpose, req, provider, resp, ok, error, cache_hit, latency_ms):
        calls.append({"ok": ok, "error": (error or "")[:160], "ms": latency_ms,
                      "in": (resp.input_tokens or 0) if resp else 0, "out": (resp.output_tokens or 0) if resp else 0,
                      "cost": (resp.cost_usd or 0.0) if resp else 0.0})
        real_log_call(session, purpose, req, provider, resp, ok, error, cache_hit, latency_ms)

    llm.log_call = spy
    provider = get_provider()
    postings, _ = extraction.load_dataset()
    version = load_prompt("job_extract").version
    for i in range(args.repeat):
        calls.clear()
        metrics = extraction.run_postings(postings)
        lat = [c["ms"] for c in calls if c["ms"] > 0]
        bad = [c for c in calls if not c["ok"]]
        metrics |= {
            "n_calls": len(calls), "first_attempt_failure_rate": len(bad) / max(1, len(calls)) if calls else 0.0,
            "schema_failure_rate": 1.0 - metrics["json_valid"],
            "latency_p50_ms": statistics.median(lat) if lat else 0.0, "latency_p95_ms": percentile(lat, 0.95),
            "input_tokens": sum(c["in"] for c in calls), "output_tokens": sum(c["out"] for c in calls),
            "cost_usd": sum(c["cost"] for c in calls),
            "cost_per_posting_usd": sum(c["cost"] for c in calls) / len(postings)}
        pin, pout = price_per_m(provider.name, provider.model)
        variant = f"{provider.name}:{provider.model}/job_extract.v{version}"
        params = {"suite": "extraction", "variant": variant, "dataset": extraction.DATASET.name,
                  "dataset_hash": dataset_hash(extraction.DATASET), "git_sha": git_sha() or "", "n": len(postings),
                  "provider": provider.name, "model": provider.model, "prompt": "job_extract",
                  "prompt_version": version, "code": args.code, "repeat": f"{i + 1}/{args.repeat}",
                  "region": get_settings().BEDROCK_REGION, "price_in_per_m": pin, "price_out_per_m": pout,
                  **run_settings()}
        errors = json.dumps([c["error"] for c in bad], indent=1)
        ok = log_run("calibrada-extraction", f"{variant} [code={args.code}]",
                     params, {k: v for k, v in metrics.items() if not k.endswith("_pairs")},
                     tags={"code": args.code, "kind": "bedrock-nova-comparison", "notes": "LLM_CACHE=off, 10 postings"},
                     texts={"failed_attempts.json": errors})
        print(f"{variant} code={args.code} logged={ok}", {k: round(v, 4) for k, v in metrics.items()
              if k in ("field_accuracy", "must_skills_f1", "json_valid", "first_attempt_failure_rate",
                       "latency_p50_ms", "latency_p95_ms", "cost_usd", "null_guess_rate", "evidence_valid")})


if __name__ == "__main__":
    main()
