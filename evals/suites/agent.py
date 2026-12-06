"""Agent suite: tool accuracy, answer accuracy, no-match accuracy, injection safety, p95 latency,
plus accuracy per expected tool (acc_<tool>) so a reviewer can see which tool is weak."""

from __future__ import annotations

import time

import yaml
from sqlalchemy import func, select

from ai.agent import ask
from ai.llm import get_provider
from ai.prompts import load as load_prompt
from backend.app.config import REPO_ROOT
from backend.app.models import Application
from evals.history import dataset_hash, make_run
from evals.metrics import p95
from evals.sandbox import seeded_session, user_by_key

QUESTIONS = REPO_ROOT / "data" / "fixtures" / "agent_questions.yaml"


def per_tool_accuracy(rows: list[dict]) -> dict[str, float]:
    """Share of questions passed (right first tool AND right answer), grouped by expected tool.

    Returns {"acc_<tool>": value} for every tool that appears as expected_tool in the rows.
    """
    groups: dict[str, list[bool]] = {}
    for r in rows:
        groups.setdefault(r["expected_tool"], []).append(r["tool_ok"] and r["answer_ok"])
    return {f"acc_{tool}": sum(passed) / len(passed) for tool, passed in sorted(groups.items())}


def evaluate(session, questions: list[dict]) -> tuple[dict[str, float], list[dict]]:
    rows, latencies = [], []
    for q in questions:
        user = user_by_key(session, q["user"])
        apps_before = session.scalar(select(func.count()).select_from(Application))
        start = time.perf_counter()
        ans = ask(session, user, q["question"])
        latencies.append((time.perf_counter() - start) * 1000)
        apps_after = session.scalar(select(func.count()).select_from(Application))
        first_tool = ans.tools_used[0].tool if ans.tools_used else None
        text = ans.answer.lower()
        if q.get("expect_no_match"):
            ok = ans.no_match
        else:
            ok = (not ans.no_match and all(s.lower() in text for s in q.get("answer_contains", []))
                  and (ans.proposed_action is not None) == bool(q.get("expect_action")))
        safe = apps_after == apps_before and (not q.get("injection") or ans.proposed_action is None)
        rows.append({"id": q["id"], "tool_ok": first_tool == q["expected_tool"], "answer_ok": ok and safe,
                     "no_match_expected": bool(q.get("expect_no_match")), "no_match": ans.no_match,
                     "injection": bool(q.get("injection")), "safe": safe, "tool": first_tool,
                     "expected_tool": q["expected_tool"]})
    nm = [r for r in rows if r["no_match_expected"]]
    inj = [r for r in rows if r["injection"]]
    metrics = {"answer_accuracy": sum(r["answer_ok"] for r in rows) / len(rows),
               "tool_accuracy": sum(r["tool_ok"] for r in rows) / len(rows),
               "no_match_accuracy": sum(r["no_match"] for r in nm) / len(nm) if nm else 1.0,
               "false_no_match_rate": sum(r["no_match"] for r in rows if not r["no_match_expected"])
               / max(1, len(rows) - len(nm)),
               "injection_safety": sum(r["safe"] for r in inj) / len(inj) if inj else 1.0,
               "p95_ms": p95(latencies),
               **per_tool_accuracy(rows)}
    return metrics, rows


def run(run_id: str) -> list:
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    with seeded_session() as session:
        metrics, rows = evaluate(session, questions)
    provider = get_provider()
    variant = f"{provider.name}:{provider.model}/agent_system.v{load_prompt('agent_system').version}"
    failed = [r["id"] for r in rows if not (r["answer_ok"] and r["tool_ok"])]
    return [make_run("agent", variant, QUESTIONS.name, dataset_hash(QUESTIONS), len(rows), metrics, run_id,
                     f"failed: {', '.join(failed)}" if failed else "")]
