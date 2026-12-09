"""Run registered experiments and compare every candidate with its baseline.

    python -m evals.experiments --list
    python -m evals.experiments --id X01 [--id X04]
    python -m evals.experiments --ready          # every experiment with status: ready

The registry is evals/experiments.yaml. Each variant runs the normal eval suites (as a subprocess, so its
environment overrides apply cleanly), every run is recorded in the history like any other, and a comparison
table is printed and written to evals/reports/<id>.md.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from backend.app.config import REPO_ROOT
from evals.contracts import EvalRun
from evals.history import load_runs, new_run_id, run_settings
from evals.tracking import log_run

REGISTRY = REPO_ROOT / "evals" / "experiments.yaml"
REPORTS = REPO_ROOT / "evals" / "reports"
LOWER_IS_BETTER = {"p95_ms", "unsupported_claim_rate", "false_no_match_rate", "false_exclusion_rate"}


class Variant(BaseModel):
    name: str
    env: dict[str, str] = Field(default_factory=dict)


class Experiment(BaseModel):
    id: str
    title: str
    owner: str
    status: Literal["ready", "planned", "manual"]
    suites: list[str]
    mode: Literal["within_run", "env"]
    baseline: str | Variant
    candidates: list[str | Variant]
    primary_metric: str
    metrics: list[str]
    flag: str = ""
    notes: str = ""
    # env mode only: compare these suite variants one by one (e.g. the lexical scorers in X02). Empty = the first
    # run that reports the metric, which is right when each suite run has one variant.
    variants: list[str] = Field(default_factory=list)


def load_registry() -> list[Experiment]:
    return [Experiment(**e) for e in yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))]


def _run_suites(exp: Experiment, run_id: str, tag: str, env: dict[str, str]) -> list[EvalRun]:
    cmd = [sys.executable, "-m", "evals.run", "--run-id", run_id, "--tag", tag]
    for s in exp.suites:
        cmd += ["--suite", s]
    subprocess.run(cmd, cwd=REPO_ROOT, check=True, env={**os.environ, **{k: str(v) for k, v in env.items()}})
    return [r for r in load_runs() if r.run_id == run_id]


def delta_table(exp: Experiment, baseline: list[EvalRun], candidates: dict[str, list[EvalRun]]) -> list[dict]:
    """One row per (candidate, metric): baseline value, candidate value, delta, and whether it is better."""
    rows = []

    def value(runs: list[EvalRun], metric: str) -> float | None:
        return next((r.metrics[metric] for r in runs if metric in r.metrics), None)

    for name, runs in candidates.items():
        for metric in exp.metrics:
            b, c = value(baseline, metric), value(runs, metric)
            if b is None or c is None:
                continue
            d = c - b
            better = d < 0 if metric in LOWER_IS_BETTER else d > 0
            rows.append({"candidate": name, "metric": metric, "baseline": b, "value": c, "delta": d,
                         "verdict": "better" if better and abs(d) > 1e-9 else "same" if abs(d) <= 1e-9 else "worse",
                         "primary": metric == exp.primary_metric})
    return rows


def per_variant_rows(exp: Experiment, baseline: list[EvalRun], candidates: dict[str, list[EvalRun]]) -> list[dict]:
    """delta_table once per listed variant; the candidate column reads "<candidate>/<variant>"."""
    rows = []
    for v in exp.variants:
        only = {f"{name}/{v}": [r for r in runs if r.variant == v] for name, runs in candidates.items()}
        rows += delta_table(exp, [r for r in baseline if r.variant == v], only)
    return rows


def run_experiment(exp: Experiment) -> list[dict]:
    """Run one registry experiment and return its delta rows.

    Shells out to `python -m evals.run` per variant (within_run: one run holds all variants; env: one run per
    variant with its env overrides), then writes reports/<id>.md and logs to MLflow. Planned experiments exit.
    """
    if exp.status == "planned":
        raise SystemExit(f"{exp.id} is planned: implement {exp.flag or 'its flag'} first, then set status: ready")
    base_id = new_run_id()
    if exp.mode == "within_run":
        runs = _run_suites(exp, f"{base_id}-{exp.id}", exp.id, {})
        by_variant = {r.variant: [r] for r in runs}
        baseline = by_variant.get(str(exp.baseline), [])
        candidates = {str(c): by_variant.get(str(c), []) for c in exp.candidates}
        baseline_name = str(exp.baseline)
    else:
        assert isinstance(exp.baseline, Variant)
        baseline_name = exp.baseline.name
        baseline = _run_suites(exp, f"{base_id}-{exp.id}-{baseline_name}", f"{exp.id}:{baseline_name}",
                               exp.baseline.env)
        candidates = {}
        for c in exp.candidates:
            assert isinstance(c, Variant)
            candidates[c.name] = _run_suites(exp, f"{base_id}-{exp.id}-{c.name}", f"{exp.id}:{c.name}", c.env)
    rows = per_variant_rows(exp, baseline, candidates) if exp.variants else delta_table(exp, baseline, candidates)
    report = write_report(exp, baseline_name, rows)
    log_experiment(exp, baseline_name, base_id, rows, report)
    return rows


def log_experiment(exp: Experiment, baseline_name: str, base_id: str, rows: list[dict], report: str) -> bool:
    """One MLflow run per experiment in "calibrada-experiments": every baseline/candidate value and delta of
    the table as metrics ("<candidate>.<metric>"), the report as an artifact. Each variant's own suite runs
    are already in MLflow under "calibrada-<suite>" through record_run."""
    metrics: dict[str, float] = {}
    for r in rows:
        metrics[f"{baseline_name}.{r['metric']}"] = r["baseline"]
        metrics[f"{r['candidate']}.{r['metric']}"] = r["value"]
        metrics[f"{r['candidate']}.{r['metric']}.delta"] = r["delta"]
    params = {"experiment": exp.id, "title": exp.title, "owner": exp.owner, "mode": exp.mode,
              "suites": ",".join(exp.suites), "baseline": baseline_name,
              "candidates": ",".join(c if isinstance(c, str) else c.name for c in exp.candidates),
              "primary_metric": exp.primary_metric, "run_id": base_id, **run_settings()}
    wins = sorted({r["candidate"] for r in rows if r["primary"] and r["verdict"] == "better"})
    return log_run("calibrada-experiments", exp.id, params, metrics, tags={"primary_winners": ",".join(wins)},
                   texts={f"{exp.id}.md": report})


def write_report(exp: Experiment, baseline_name: str, rows: list[dict]) -> str:
    """Render the delta table as markdown, write it to REPORTS/<id>.md, print it and return the text."""
    lines = [f"# {exp.id} — {exp.title}", "", f"Owner: {exp.owner} · baseline: **{baseline_name}** · "
             f"primary metric: **{exp.primary_metric}** · suites: {', '.join(exp.suites)}", ""]
    if exp.notes:
        lines += [f"> {exp.notes}", ""]
    lines += ["| candidate | metric | baseline | candidate | delta | verdict |", "|---|---|---:|---:|---:|---|"]
    for r in rows:
        metric = f"**{r['metric']}**" if r["primary"] else r["metric"]
        lines.append(f"| {r['candidate']} | {metric} | {r['baseline']:.3f} | {r['value']:.3f} | "
                     f"{r['delta']:+.3f} | {r['verdict']} |")
    text = "\n".join(lines) + "\n"
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{exp.id}.md").write_text(text, encoding="utf-8")
    print(text)
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id", action="append", help="experiment id, repeatable")
    ap.add_argument("--list", action="store_true", help="list experiments and their status")
    ap.add_argument("--ready", action="store_true", help="run every experiment with status: ready")
    args = ap.parse_args()
    registry = load_registry()
    if args.list or not (args.id or args.ready):
        for e in registry:
            extra = f"  needs: {e.flag}" if e.status == "planned" and e.flag else ""
            print(f"{e.id}  {e.status:<8} {e.owner:<9} {e.title}{extra}")
        return
    chosen = [e for e in registry if (args.id and e.id in args.id) or (args.ready and e.status == "ready")]
    for exp in chosen:
        run_experiment(exp)


if __name__ == "__main__":
    main()
