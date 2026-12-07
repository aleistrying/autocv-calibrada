# Brayan — AI assistant, AI validation and metrics

Read `docs/briefs/00-everyone.md` first.

**What is still pending (Dec 7), with acceptance criteria, eval commands and the loop your agents run:**
`docs/briefs/brayan-pending.md`. Read it before starting work.

**You own:**
- **The AI assistant:** `ai/agent.py`, `ai/tools.py`, `ai/rag.py` (RAG for the assistant),
  `prompts/agent_system.*`, `prompts/rag_answer.*`, `backend/app/routers/agent.py`, the assistant's safety
  rules (`docs/CONTRACTS.md` §8) and the tool and `AgentAnswer` parts of the shared contract `ai/contracts.py`.
- **AI validation and metrics:** `ai/judge.py`, `prompts/judge_*`, the extraction, retrieval, rag_quality,
  agent and judge_agreement suites in `evals/suites/`, and reporting the AI numbers (README, slides 7 and 8).

**Scope change (Dec 6).** Your area is now the assistant plus validation and metrics. The other LLM items in
the first version of this brief moved to Alejandro, who had already merged most of them; see
`docs/briefs/alejandro.md`:
- LLM providers that work on everyone's machine (#20, #27, #33);
- extraction prompts `cv_extract`/`job_extract` v1 → v3, plus `cv_extract` v4 (#24, #34);
- redaction (`ai/redact.py`), embeddings (`ai/embeddings.py`) and the prompt loader (`ai/prompts.py`).

**Why it matters:** the course closely grades an agent that chooses between tools and shows which and why,
RAG with visible sources and a no-match rule, prompts kept in files and improved over 3 versions, and 15–20
test questions with the two worst failures and their fixes.

## Already merged in your area (your starting point)
- Agent eval grown to 18 questions with per-tool accuracy (#19).
- `agent_system` v2 and v3: pay and study routing, tag names, answer from sources when steps run out, write
  guard needs the job and the status (#21, #26).
- Agent hardening: safe answer on provider errors, tag-safe tool names, no argument values in logs, 26 safety
  tests (#23).

Read those PR bodies and `prompts/CHANGELOG.md` before you change anything; you will be asked about them.

## Phase 1 work, in order
1. **RAG for the assistant.** Chunking is heading-aware, about 700 characters with 120 overlap. The
   tenant/scope filter goes inside the query. `rag_answer` cites chunk ids, answers only from the context, and
   otherwise returns the fixed no-match sentence. Tune the similarity floor on 15 labelled queries and report
   recall@5 and MRR. Query rewriting is a stretch goal.
2. **Assistant safety and the open guard gap.** The write guard is still word matching (see
   `docs/KNOWN_ISSUES.md`); nothing is written without `/v1/agent/approve`. Keep every safety rule in
   `CONTRACTS.md` §8 backed by a test.
3. **Agent eval on a real model.** Run on Dec 6 with Claude Haiku and Sonnet (Haiku kept): answer accuracy
   0.778 → 0.833 → 0.889 for v1 → v3, tool accuracy 1.000, p95 about 7 s (`docs/EXPERIMENTS.md` X12,
   `prompts/CHANGELOG.md`). **Still yours:** write up the two worst real-model failures (2 of 18 questions fail
   on v3) and the fix, and the low groundedness: only about a third of the claims are backed by a source
   (`docs/KNOWN_ISSUES.md`).
4. **LLM-as-judge.** Use `judge_answer` for semantic answer grading and RAG faithfulness, and `judge_match` as
   the **LLM fit judge** on the top and borderline jobs only (it adds a readable reason; it never decides alone
   in Phase 1). Use a rubric with few-shot anchors and temperature 0, preferably a different or stronger model
   than the generator. Measure kappa against the human labels (judge_agreement suite): if the judge agrees with
   us about as often as we agree with each other, say so with that number. Help Lili run X20 (LLM-only vs our
   formula). Deterministic checks run first; the judge never overrides a FAIL gate.
5. **AI metrics.** Real-model numbers now exist for the extraction, agent and rag_quality suites (Haiku and
   Sonnet, in `docs/EXPERIMENTS.md`). Make them trustworthy: the judge was the same model as the generator, so
   rerun rag_quality with a different `JUDGE_PROVIDER`; run retrieval with real embeddings and judge_agreement
   with a real judge; then own slides 7 and 8.

## Due Tue Dec 8: your part of the final presentation

Your GitHub issue lists it: at least 2 merged PRs of your own from `feat/<area>-<thing>` branches, a short
write-up of what you built, and answers to the hardest-problem questions. The contributions slide is checked
against the Git history, so only merged work counts. Issue: **#47**.

## Tests you own (aim for 8+)
RAG never returns another user's private posting; no-match path; injection posting doesn't trigger a write;
writes only through approve; each fixture question picks the expected tool with the fake provider; the agent
prompt pinned version is the one loaded; judge output parsing; judge never overrides a FAIL gate.

## Experiments you own (see `docs/EXPERIMENTS.md`)
X06–X09 (RAG floor, hybrid retrieval, rerank, query rewriting), X11 (agent prompt versions), X13–X17 (loop
guards, context trimming, guardrails, chain of thought and self-consistency in the judge). For each `planned`
one: add the flag as a `Settings` key whose default is today's behaviour, set `status: ready`, run
`python scripts/dev.py exp --id X..`, and paste the report table in the PR. You also own `rag_quality`
(groundedness, faithfulness) and `judge_faithfulness`. X04, X05 (embeddings) and X10 (extraction prompts)
moved to Alejandro with the scope change.

## Phase 2+ (after Dec 10)
The assistant suggesting interest chips from a short chat, always as suggestions the user taps (`docs/PLAN.md`,
"Skills or direction"), cross-encoder reranking, and the evals for any new AI feature.

## You present
The assistant moment in the demo (tool chip + why + sources, then a no-match, then an approval), slide 7
(assistant) and slide 8 (AI results). In Q&A, be ready for: "why plain Python instead of LangChain?", "what
stops prompt injection?", "how did v3 beat v1?", "can the judge be trusted?".
