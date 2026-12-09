"""X19: does the LLM response cache save calls and time without changing a single answer?

    python -m evals.x19_cache                       # fake provider with 50 ms per call, agent + extraction
    python -m evals.x19_cache --latency-ms 200 --suite agent

It runs the same suites three times in one process, with a fresh, empty cache folder:

  1. no-cache    LLM_CACHE=off: every prompt goes to the provider (the baseline)
  2. cache-cold  LLM_CACHE=on, empty cache: every prompt still goes to the provider and is stored
  3. cache-warm  LLM_CACHE=on, same folder, in-memory cache cleared (as after a restart): answered from disk

For each phase it prints provider calls, cache hits, wall time, the agent suite's p95 latency, and whether
every quality metric is identical to the no-cache run (latency metrics are left out of that check).

The fake provider is normally never cached; `--latency-ms` sets LLM_FAKE_LATENCY_MS, which makes it sleep
like a slow model and lets the cache store it. With a real LLM_PROVIDER in .env, pass `--latency-ms 0`
and the real model is timed instead. The runs are not written to the eval history: this is a timing
check of the cache, not a new quality result.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import os
import tempfile
import time
from pathlib import Path

from ai import llm
from backend.app.config import get_settings
from backend.app.db import Base, get_engine, reset_engine
from evals.history import run_settings
from evals.tracking import log_run

PHASES = [("no-cache", "off"), ("cache-cold", "on"), ("cache-warm", "on")]


def _apply_env(values: dict[str, str]) -> None:
    """Set environment overrides and drop every cached object that read the old settings."""
    os.environ.update(values)
    get_settings.cache_clear()
    llm.get_provider.cache_clear()


def quality(metrics: dict[str, float]) -> dict[str, float]:
    """Metrics that must not change when answers come from the cache (latency is expected to change)."""
    return {k: v for k, v in metrics.items() if not k.endswith("_ms")}


def run_phase(name: str, suites: list[str]) -> dict:
    """Run the suites once under the current cache settings; return call stats, wall time and quality outputs."""
    llm.reset_call_stats()
    start = time.perf_counter()
    runs = []
    for suite in suites:
        runs += list(importlib.import_module(f"evals.suites.{suite}").run(f"x19-{name}"))
    wall_s = time.perf_counter() - start
    agent = next((r for r in runs if r.suite == "agent"), None)
    return {"phase": name, **llm.call_stats(), "wall_s": round(wall_s, 2),
            "agent_p95_ms": agent.metrics.get("p95_ms") if agent else None,
            "outputs": [(r.suite, r.variant, quality(r.metrics), r.notes) for r in runs]}


def run_x19(latency_ms: int, suites: list[str]) -> list[dict]:
    """Run the three phases on a throwaway DB and cache folder; restore env, engine and cache afterwards."""
    keys = ["DATABASE_URL", "LLM_CACHE_DIR", "LLM_FAKE_LATENCY_MS", "LLM_CACHE"]
    saved = {k: os.environ.get(k) for k in keys}
    try:
        return _run_phases(latency_ms, suites)
    finally:  # put the caller's settings back (tests and the CLI share this process)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _apply_env({})
        reset_engine()
        llm.clear_cache()


def _run_phases(latency_ms: int, suites: list[str]) -> list[dict]:
    with tempfile.TemporaryDirectory(prefix="x19-") as tmp:
        # A throwaway database, so calls logged without a session land in llm_calls somewhere harmless.
        _apply_env({"DATABASE_URL": f"sqlite:///{Path(tmp) / 'x19.db'}", "LLM_CACHE_DIR": str(Path(tmp) / "cache"),
                    "LLM_FAKE_LATENCY_MS": str(latency_ms)})
        reset_engine()
        import backend.app.models  # noqa: F401 - registers the tables, llm_calls included

        Base.metadata.create_all(get_engine())
        llm.clear_cache()
        for suite in suites:  # import before timing, so the first phase does not pay for module loading
            importlib.import_module(f"evals.suites.{suite}")
        results = []
        for name, cache in PHASES:
            _apply_env({"LLM_CACHE": cache})
            llm.clear_cache()  # the disk cache survives, as it would between two processes
            results.append(run_phase(name, suites))
        reset_engine()
    baseline = results[0]["outputs"]
    for r in results:
        r["identical"] = r.pop("outputs") == baseline
    return results


def table(results: list[dict]) -> str:
    lines = ["| phase | provider calls | cache hits | wall time (s) | agent p95 (ms) | quality identical |",
             "|---|---:|---:|---:|---:|---|"]
    for r in results:
        p95 = "-" if r["agent_p95_ms"] is None else f"{r['agent_p95_ms']:.0f}"
        lines.append(f"| {r['phase']} | {r['provider_calls']} | {r['cache_hits']} | {r['wall_s']:.2f} | {p95} | "
                     f"{'yes' if r['identical'] else 'NO'} |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--latency-ms", type=int, default=50, help="fake provider sleep per call (0 = real timing)")
    ap.add_argument("--suite", action="append", choices=["agent", "extraction", "rag_quality", "judge_agreement"],
                    help="repeatable; default: agent and extraction")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    s = get_settings()
    print(f"X19 with {s.LLM_PROVIDER}:{s.LLM_MODEL or 'default'}, simulated latency {args.latency_ms} ms\n")
    suites = args.suite or ["agent", "extraction"]
    results = run_x19(args.latency_ms, suites)
    text = table(results)
    print(text)
    log_x19(results, args.latency_ms, suites, text)


def log_x19(results: list[dict], latency_ms: int, suites: list[str], text: str) -> bool:
    """One MLflow run in "calibrada-x19-cache"; metrics are "<phase>.<number>" for every number in the table."""
    metrics = {}
    for r in results:
        for k in ("provider_calls", "cache_hits", "wall_s", "agent_p95_ms"):
            if r.get(k) is not None:
                metrics[f"{r['phase']}.{k}"] = r[k]
        metrics[f"{r['phase']}.quality_identical"] = float(r["identical"])
    params = {"latency_ms": latency_ms, "suites": ",".join(suites), **run_settings()}
    return log_run("calibrada-x19-cache", "X19", params, metrics, texts={"x19_cache.md": text})


if __name__ == "__main__":
    main()
