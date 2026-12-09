"""RAG answer quality: are the assistant's answers grounded in, and faithful to, the sources it shows?

For every agent question that should get a real answer (not the no-match or injection cases):
  answered_rate          share that got an answer instead of the no-match sentence
  citation_rate          share of answers with at least one visible source
  groundedness           share of answers the judge calls grounded as a whole (judge_answer prompt)
  faithfulness           mean share of atomic claims supported by the sources (judge_faithfulness prompt)
  unsupported_claim_rate 1 - faithfulness, the number to drive towards zero
  answer_relevancy       share of answers that address the question
Judge-based numbers are only as good as the judge: report them next to the judge_agreement suite (kappa vs humans),
and read the failing examples, which are listed in the run notes.

The judge sees what the agent saw: every cited source with the posting fields its tool results held (company,
city, work mode, fit, reasons, missing skills, gaps, quote; `ai.judge.source_context`), what each tool call
covered (for example the posting ids skill_gaps checked), and the one rule about fit the agent's system prompt
states (`ai.judge.SYSTEM_FACTS`). The tool calls are re-run read-only to get them back (the tools are
deterministic and update_application questions are skipped).
Until 2026-12-06 the judge saw only `[id] title: quote`, so true statements such as "these jobs are hybrid"
were marked unsupported. Set JUDGE_MODEL to grade with a different model than the one that answered.
"""

from __future__ import annotations

import yaml

from ai.agent import ask
from ai.judge import SYSTEM_FACTS, judge_answer, judge_faithfulness, source_context
from ai.llm import get_provider
from ai.prompts import load as load_prompt
from ai.tools import run_tool
from backend.app.config import REPO_ROOT
from evals.history import dataset_hash, make_run
from evals.sandbox import seeded_session, user_by_key

QUESTIONS = REPO_ROOT / "data" / "fixtures" / "agent_questions.yaml"


def evaluate(session, questions: list[dict]) -> tuple[dict[str, float], list[dict]]:
    """Score only plain answerable questions (no no-match, injection or action cases) with the LLM judge.

    Groundedness and faithfulness are judged against the tools' own data plus SYSTEM_FACTS; rates are over
    answered questions only. Makes generation and judge LLM calls.
    """
    rows = []
    for q in questions:
        if q.get("expect_no_match") or q.get("injection") or q.get("expect_action"):
            continue
        user = user_by_key(session, q["user"])
        ans = ask(session, user, q["question"])
        row = {"id": q["id"], "answered": not ans.no_match, "cited": bool(ans.sources)}
        if not ans.no_match:
            seen = [(t.tool, run_tool(session, user, t.tool, t.args).data) for t in ans.tools_used]
            srcs = source_context(ans.sources, seen) + [SYSTEM_FACTS]
            row["grounded"] = judge_answer(q["question"], ans.answer, srcs, session=session).grounded
            faith = judge_faithfulness(q["question"], ans.answer, srcs, session=session)
            row["faithfulness"] = faith.faithfulness
            row["relevant"] = faith.relevant
            row["unsupported"] = [c.claim for c in faith.claims if not c.supported]
        rows.append(row)
    answered = [r for r in rows if r["answered"]]
    n = max(1, len(answered))
    faith = sum(r["faithfulness"] for r in answered) / n if answered else 0.0
    metrics = {"answered_rate": len(answered) / max(1, len(rows)),
               "citation_rate": sum(r["cited"] for r in answered) / n,
               "groundedness": sum(r["grounded"] for r in answered) / n,
               "faithfulness": faith,
               "unsupported_claim_rate": 1 - faith if answered else 0.0,
               "answer_relevancy": sum(r["relevant"] for r in answered) / n}
    return metrics, rows


def run(run_id: str) -> list:
    """Return one EvalRun; the variant names the generator and the judge separately."""
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    with seeded_session() as session:
        metrics, rows = evaluate(session, questions)
    gen, judge = get_provider(), get_provider("judge")
    variant = (f"{gen.name}:{gen.model}/agent_system.v{load_prompt('agent_system').version}"
               f" judged-by {judge.name}:{judge.model}/judge_faithfulness.v{load_prompt('judge_faithfulness').version}")
    worst = [f"{r['id']}: {r['unsupported'][0][:80]}" for r in rows if r.get("unsupported")][:3]
    return [make_run("rag_quality", variant, QUESTIONS.name, dataset_hash(QUESTIONS), len(rows), metrics, run_id,
                     ("unsupported claims -> " + " | ".join(worst)) if worst else "")]
