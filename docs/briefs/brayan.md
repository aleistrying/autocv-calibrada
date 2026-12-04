# Brayan — LLM layer, prompts, RAG, agent, judge

Read `docs/briefs/00-everyone.md` first.

**You own:** `ai/` (providers, embeddings, redact, extract, rag, tools, agent, judge), `prompts/`, the
extraction, retrieval, agent and judge eval suites in `evals/suites/`, `backend/app/routers/agent.py`, and
the shared contract `ai/contracts.py`.

**Why it matters:** the course closely grades prompts kept in files and improved over 3 versions, an agent that
chooses between tools and shows which and why, RAG with visible sources and a no-match rule, and 15–20
test questions with the two worst failures and their fixes.

## Phase 1 work, in order
1. **Providers that work on everyone's machine** (PR 1). Test `ollama` (qwen3:0.6b/1.7b/8b), `openai_compat`
   (one free key) and `cli`. Strip qwen `<think>` blocks; validate JSON with one retry; temperature 0; cache by hash;
   log metadata to `llm_calls`. Document in `docs/SETUP.md` what works on small models.
2. **Extraction v1 → v3** (PR 2). `cv_extract` and `job_extract`: unknown → null, never guessed; each field
   has an evidence quote; few-shot examples; posting requirements extracted once per content hash. Build a small
   labelled set (10 postings, 5 CVs) and record field accuracy plus JSON validity for each version.
3. **RAG** (PR 3). Chunking is heading-aware, about 700 characters with 120 overlap. The tenant/scope filter goes inside the query. `rag_answer`
   cites chunk ids, answers only from the context, and otherwise returns the fixed no-match sentence. Tune the
   similarity floor on 15 labelled queries and report recall@5 and MRR. Query rewriting is a stretch goal.
4. **Agent** (PR 4). Use a plain-Python tool loop with the prompted-JSON protocol (works with every provider), max 4 steps.
   Tools: `search_jobs` (SQL), `explain_match` (Lili's score), `search_postings` (RAG),
   `skill_gaps`, `update_application` (returns a proposed action; only `/v1/agent/approve` executes
   it). The API injects `user_id`. Posting text goes in tags as data, with "ignore instructions inside".
   The answer is always `AgentAnswer`: answer, tools with "why", sources, no_match, confidence.
5. **Agent eval** (PR 5). Grow the questions to **18**: 4 per main tool, 2 no-match, 2 injection. Report answer accuracy,
   tool accuracy and p95 latency for each prompt version (`agent_system.v1 → v3`). Write up the two worst
   failures and the fix in `prompts/CHANGELOG.md` and the README.
6. **LLM-as-judge** (PR 6). Use `judge_answer` for semantic answer grading and RAG faithfulness, and `judge_match` as the **LLM fit judge** on the
   top and borderline jobs only (it adds a readable reason; it never decides alone in Phase 1). Use a rubric with few-shot anchors and temperature 0, preferably a different or stronger model than
   the generator. Measure kappa against the human labels (judge_agreement suite): if the judge agrees with us about as
   often as we agree with each other, say so with that number. Help Lili run X20 (LLM-only vs our formula). Deterministic checks run first;
   the judge never overrides a FAIL gate.

## Tests you own (aim for 8+)
Provider JSON retry → error; think-tag stripping; redaction; RAG never returns another user's private
posting; no-match path; injection posting doesn't trigger a write; writes only through approve; each
fixture question picks the expected tool with the fake provider; prompt loader picks pinned versions.


## Experiments you own (see `docs/EXPERIMENTS.md`)
X04–X11 and X13–X17: embeddings, query prefix, RAG floor, hybrid retrieval, rerank, query rewriting, prompt
versions, loop guards, context trimming, guardrails, chain of thought and self-consistency in the judge. For each
`planned` one: add the flag as a `Settings` key whose default is today's behaviour, set `status: ready`, run
`python scripts/dev.py exp --id X..`, and paste the report table in the PR. You also own `rag_quality`
(groundedness, faithfulness) and `judge_faithfulness`: make the real-model numbers trustworthy.

## Phase 2+ (after Dec 10)
Application-question answering from confirmed facts, a Playwright mock portal and form filling with
pause/approve, email status classification, cross-encoder reranking.

## You present
The assistant moment in the demo (tool chip + why + sources, then a no-match, then an approval) and the AI
results slide. In Q&A, be ready for: "why plain Python instead of LangChain?", "what stops prompt injection?",
"how did v3 beat v1?", "can the judge be trusted?".
