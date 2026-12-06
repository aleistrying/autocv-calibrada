# Prompt changelog

One line per new prompt version. Bump the version (new file `<name>.v<N+1>.md`) instead of editing
a prompt that has evaluation runs recorded against it, so the Lab page can compare versions.

| Date | Prompt | Version | Change | Eval run |
|---|---|---|---|---|
| 2026-12-02 | cv_extract, job_extract, agent_system, rag_answer, judge_match, judge_answer | v1 | First versions (role, task, context, examples, schema, constraints, document first, question last, "say you don't know"). | baseline with fake provider |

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
