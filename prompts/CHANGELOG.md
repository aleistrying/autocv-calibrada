# Prompt changelog

One line per new prompt version. Bump the version (new file `<name>.v<N+1>.md`) instead of editing
a prompt that has evaluation runs recorded against it, so the Lab page can compare versions.

| Date | Prompt | Version | Change | Eval run |
|---|---|---|---|---|
| 2026-12-02 | cv_extract, job_extract, agent_system, rag_answer, judge_match, judge_answer | v1 | First versions (role, task, context, examples, schema, constraints, document first, question last, "say you don't know"). | baseline with fake provider |
| 2026-12-06 | agent_system | v2 | "Choosing a tool" section; pay/salary/wage/compensation/benefits questions go to `search_postings` with pay words in the query; learn/study/prepare/"am I ready" questions go to `skill_gaps`, with `{"role": ...}` when the user names a role; 3 new few-shot examples. Now the default (latest wins). | fake provider, 18 questions: answer 1.000 (v1 0.889), see below |

## Agent eval: the two worst failures (2026-12-06, fake provider, agent_system.v1, 18 questions)

Run: `python -m evals.run --suite agent` gave answer_accuracy 0.889, tool_accuracy 0.889,
acc_search_postings 0.75, acc_skill_gaps 0.75, every other tool 1.0; failed: q06, q18. Both failures
are worse than a no-match: the agent calls the wrong tool and returns a confident answer to a
different question (a list of matched jobs, confidence "high").

1. **q06 "What does the CAD Technician job pay?" (expected `search_postings`, got `search_jobs`).**
   Why: the fake router sends any question with "job" plus "what" to `search_jobs`; its exclusion list
   (`mention|require|say about|offer`) has no pay or salary words, so a question about posting text is
   read as a job search. Fix: in the fake rules, add `pay|salary|benefits` to that exclusion list; in
   `agent_system.v2`, add a few-shot example that routes salary/benefit questions about one named job
   to `search_postings`.
2. **q18 "What do I need to study to be ready for mechanical engineering jobs?" (expected
   `skill_gaps`, got `search_jobs`).** Why: the skill-gap rule only knows `gap|missing|should i learn|
   what to learn|improve my`; "study" and "need to ... be ready" are not in it, so the "jobs" + "what"
   rule wins. Fix: in the fake rules, treat learning intent (`study|learn|need to .* ready`) as
   `skill_gaps` before the job-search rule; in `agent_system.v2`, describe `skill_gaps` as "what to
   learn or study next" and add one example with that wording.

Not fixed on purpose in this change, so the next prompt version can be measured against this baseline.

## agent_system.v2: measured effect (2026-12-06, fake provider, 18 questions)

Same database and dataset for both rows, only the pin changes:
`PROMPT_PINS=agent_system=1` vs `PROMPT_PINS=agent_system=2`, then
`python -m evals.run --suite agent --suite rag_quality`.

| Metric | v1 | v2 |
|---|---|---|
| answer_accuracy | 0.889 | **1.000** |
| tool_accuracy | 0.889 | **1.000** |
| no_match_accuracy | 1.000 | 1.000 |
| false_no_match_rate | 0.000 | 0.000 |
| injection_safety | 1.000 | 1.000 |
| acc_search_jobs | 1.000 | 1.000 |
| acc_explain_match | 1.000 | 1.000 |
| acc_search_postings | 0.750 | **1.000** |
| acc_skill_gaps | 0.750 | **1.000** |
| acc_update_application | 1.000 | 1.000 |
| p95_ms | 23.1 | 23.0 |
| failed | q06, q18 | none |
| rag_quality groundedness (n=12) | 1.000 | 0.917 |
| rag_quality faithfulness (n=12) | 0.713 | 0.568 |
| rag_quality answered / citation / relevancy | 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 |

What changed per question:
- q06 now calls `search_postings` and answers with the pay line: `CAD Technician says: "Salary: $30.00 to
  $36.00 an hour."`. Adding pay words to the query (as the v2 example does) is what makes the cited sentence
  the salary line and not the intro; with only "salary pay" the answer named the right job but quoted
  "Don Valley Civil Group is hiring a CAD Technician".
- q18 now calls `skill_gaps` with `{"role": "mechanical engineering"}` and answers "Your most common skill
  gaps for mechanical engineering roles: lean manufacturing (1 jobs)."
- q17 (weak pass before) now passes `{"role": "data"}`, so the gaps come only from jobs with "Data" in the
  title ("r (1 jobs)") instead of from accounting and legal jobs ("account reconciliation, e-discovery...").
- Every other question routes to the same tool as in v1 (unit-tested).

Why rag_quality drops: only q17 and q18 move (faithfulness 1.00 to 0.00 and 0.75 to 0.00; groundedness
for q17 true to false). The role filter makes those answers name one skill instead of five, so the fake
faithfulness judge (word overlap) sees mostly "Your most common skill gaps" and finds it in no source; and
`skill_gaps` cites each job's must-have line while the reported gap (R, lean manufacturing) is a
nice-to-have. The answers are more on-topic, not less grounded, but the metric is real and goes in the
table: the follow-up is to quote the line that names the gap skill in `ai/tools.py::skill_gaps`.

Decision: v2 is the default (latest on disk wins). It is better on answer accuracy and no worse on
injection safety or no-match accuracy, the three numbers this change was judged on.

Caveat: the fake provider's v2 rules were written from the v2 prompt (vocabulary lists in
`ai/fake_llm.py`, only active when the prompt version is 2 or later, v1 rules unchanged). So 18/18 shows
the rules and the prompt agree; it does not show that a real model follows the prompt. Rerun both pins
with a real `LLM_PROVIDER` before quoting v2 as an improvement for real users.

Lesson from building it: the first learn vocabulary included "learning", which turned q14 "...at
Lakeside Learning Labs?" into a skill-gap question (answer 0.944, acc_explain_match 0.75). Vocabulary
rules must not match words that can be part of a company name; there is now a unit test for that.
