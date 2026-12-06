# Prompt changelog

One line per new prompt version. Bump the version (new file `<name>.v<N+1>.md`) instead of editing
a prompt that has evaluation runs recorded against it, so the Lab page can compare versions.

| Date | Prompt | Version | Change | Eval run |
|---|---|---|---|---|
| 2026-12-02 | cv_extract, job_extract, agent_system, rag_answer, judge_match, judge_answer | v1 | First versions (role, task, context, examples, schema, constraints, document first, question last, "say you don't know"). | baseline with fake provider |
| 2026-12-06 | agent_system | v2 | "Choosing a tool" section; pay/salary/wage/compensation/benefits questions go to `search_postings` with pay words in the query; learn/study/prepare/"am I ready" questions go to `skill_gaps`, with `{"role": ...}` when the user names a role; 3 new few-shot examples. Now the default (latest wins). | fake provider, 18 questions: answer 1.000 (v1 0.889), rag faithfulness 0.818 (v1 0.797), groundedness 1.000 both; see below |
| 2026-12-06 | cv_extract, job_extract | v2 | "When you don't know: use null" section (CV: level only from a proficiency word on that skill's own item, years only when tied to that skill, overall years on the experience fact, no in-progress/candidate/expired licences, domain only from one line that names it; posting: equivalent experience null unless stated, responsibilities are not requirements, domain only when named) and an "Evidence" section (a quote for every filled field, copied from one line). The posting example now shows `education_equivalent_experience: null` instead of `false`. | fake provider, 10 postings + 5 CVs: null-vs-guess errors 38 to 0; field accuracy postings 0.930 to 0.945, CVs 0.801 to 0.962; see below |
| 2026-12-06 | cv_extract, job_extract | v3 | v2 + three fictional few-shot examples each, with the full JSON and a one-line "Why". CV: overall years vs skill years, a level stated in the skills list applies to a skill first seen in a bullet, an in-progress licence left out. Posting: an asset line inside "Requirements" is nice-to-have, "3 to 5 years" means 3, a posting with no requirements heading. Now the default (latest wins). | fake provider: field accuracy postings 1.000, CVs 0.995, 0 guesses; see below |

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

Same dataset, fresh SQLite DB (alembic first), only the pin changes: `PROMPT_PINS=agent_system=1` or
`=2`, then `python -m evals.run --suite agent --suite rag_quality --suite retrieval`. Three columns:
origin/main (v1 only), this branch pinned to v1, this branch pinned to v2. The branch also fixes the
`skill_gaps` tool (quote) and the skill-gap answer wording for every version, so "branch v1" is v1's
prompt and routing with the tool fix; "main v1" is the recorded baseline.

| Metric | main v1 | branch v1 | branch v2 |
|---|---|---|---|
| answer_accuracy | 0.889 | 0.889 | **1.000** |
| tool_accuracy | 0.889 | 0.889 | **1.000** |
| no_match_accuracy | 1.000 | 1.000 | 1.000 |
| false_no_match_rate | 0.000 | 0.000 | 0.000 |
| injection_safety | 1.000 | 1.000 | 1.000 |
| acc_search_jobs | 1.000 | 1.000 | 1.000 |
| acc_explain_match | 1.000 | 1.000 | 1.000 |
| acc_search_postings | 0.750 | 0.750 | **1.000** |
| acc_skill_gaps | 0.750 | 0.750 | **1.000** |
| acc_update_application | 1.000 | 1.000 | 1.000 |
| p95_ms (see note) | 24.9 | 24.9 to 28.2 | 40.9 to 47.3 |
| failed | q06, q18 | q06, q18 | none |
| rag_quality groundedness (n=12) | 1.000 | 1.000 | 1.000 |
| rag_quality faithfulness | 0.713 | 0.797 | **0.818** |
| rag_quality unsupported_claim_rate | 0.287 | 0.203 | **0.182** |
| rag_quality answered / citation / relevancy | 1 / 1 / 1 | 1 / 1 / 1 | 1 / 1 / 1 |
| retrieval P@5 / R@5 / context precision / MRR / nDCG@5 (n=10) | 0.22 / 1 / 1 / 1 / 1 | same | same |

What changed per question (v2):
- q06 calls `search_postings` and answers with the pay line: `CAD Technician says: "Salary: $30.00 to
  $36.00 an hour."`. The pay words in the query (as the v2 example does) make the cited sentence the
  salary line; with only "salary pay" it quoted "Don Valley Civil Group is hiring a CAD Technician".
- q18 calls `skill_gaps` with `{"role": "mechanical engineering"}`: "Skill gaps for mechanical engineering
  roles in 1 job: lean manufacturing (Mechanical Engineer)."
- q17 (weak pass before) passes `{"role": "data"}`: "Skill gaps for data roles in 1 job: r (Data Analyst,
  Public Health)." v1 answers it with accounting and legal gaps (account reconciliation, e-discovery...).
- Every other question routes to the same tool as in v1 (unit-tested).

Grounding fix (first v2 run had groundedness 0.917 and faithfulness 0.568, a guard-metric fail):
- Bug: `skill_gaps` cited each job's must-have evidence line, even when the gap was a nice-to-have
  skill (R, lean manufacturing), so the quote did not support the claim. Now each source quotes the
  posting line(s) that name that job's gap skills (`ai.tools.lines_naming`), and the quote is empty
  when no line names them, never a wrong line.
- The skill-gap answer is now built from the tool result only: each skill next to the titles of the
  jobs (the cited sources) that ask for it, e.g. "Skill gaps in 2 jobs: civil 3d (CAD Technician);
  lean manufacturing (Mechanical Engineer); revit (CAD Technician)." The old "Your most common skill
  gaps: ... (1 jobs)" sentence had no source for "most common". This is the fake provider's answer
  for every prompt version, so it also moves v1: q08 faithfulness 0.00 to 1.00.
- The remaining unsupported claims (q03, q04, q15, q16) are `explain_match` and `search_jobs` answer
  text, the same in every column.

p95 note: the fake provider answers in microseconds, so p95 over 18 questions is set by one-time
warm-ups (first rescoring, first taxonomy scan), which land on different questions depending on
which tools ran before. Repeated runs: branch v1 24.9 to 34.1, branch v2 40.9 to 53.4. Summed over
the 18 questions, v2 took less time than v1 in the same profiling run (243 ms vs 268 ms). The tool's
line scan first cost about 10 ms on v1's p95; it now checks lines that spell the skill first, which
brought v1 back to its baseline. With a real model, latency is the model call.

Decision: v2 stays the default (latest on disk wins). It is at least as good as v1 on every guard:
answer accuracy (1.000 vs 0.889), no-match accuracy (1.000 both), injection safety (1.000 both),
rag_quality groundedness (1.000 both) and faithfulness (0.818 vs 0.797).

Caveat: the fake provider's v2 rules were written from the v2 prompt (vocabulary lists in
`ai/fake_llm.py`, only active when the prompt version is 2 or later, v1 rules unchanged). So 18/18 shows
the rules and the prompt agree; it does not show that a real model follows the prompt. Rerun both pins
with a real `LLM_PROVIDER` before quoting v2 as an improvement for real users.

Lesson from building it: the first learn vocabulary included "learning", which turned q14 "...at
Lakeside Learning Labs?" into a skill-gap question (answer 0.944, acc_explain_match 0.75). Vocabulary
rules must not match words that can be part of a company name; there is now a unit test for that.

## cv_extract and job_extract v1 to v3: measured effect (2026-12-06, fake provider)

Dataset: `evals/datasets/extraction.yaml`, now 10 postings (the 8 fixture postings plus 2 inline ones
written in a looser job-board style) and 5 synthetic CVs (Ana and Ben from the fixtures plus 3 new).
Its hash changed from `0751a7f101b1bf3e` (8 postings, the file on main; three older history rows show
`4c98e6bded893138` for the same 8 ids) to `c2c6fad3a9a62358`, so these runs are not
comparable with earlier extraction runs. The fixture postings keep their generator `requirements` as
gold; the 2 new postings and all 5 CV labels were drafted by the model and need a human review.

Run: fresh SQLite DB (`alembic upgrade head`), then for N in 1, 2, 3:
`PROMPT_PINS=cv_extract=N,job_extract=N python -m evals.run --suite extraction`.
The suite records two runs per call: `.../job_extract.vN` (n=10) and `.../cv_extract.vN` (n=5).

| Metric | v1 | v2 | v3 |
|---|---|---|---|
| **Postings** field_accuracy | 0.930 | 0.945 | 1.000 |
| must_skills_f1 / nice_skills_f1 | 0.937 / 0.800 | 0.960 / 0.800 | 1.000 / 1.000 |
| years_experience_min / languages_required / languages_preferred | 0.9 / 0.9 / 0.9 | 0.9 / 1.0 / 0.9 | 1.0 / 1.0 / 1.0 |
| JSON valid | 1.000 | 1.000 | 1.000 |
| null-vs-guess errors (rate over unknown fields) | 8 (0.205) | 0 | 0 |
| evidence coverage (filled fields with a quote) / quotes found in the text | 0.746 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| **CVs** field_accuracy (fact F1, level, years) | 0.801 | 0.962 | 0.995 |
| fact precision / recall / F1 | 0.937 / 0.986 / 0.960 | 0.988 / 0.986 / 0.986 | 0.988 / 0.986 / 0.986 |
| level accuracy / years accuracy | 0.507 / 0.936 | 0.899 / 1.000 | 1.000 / 1.000 |
| JSON valid | 1.000 | 1.000 | 1.000 |
| null-vs-guess errors (rate) | 30 (0.275) | 0 | 0 |
| evidence coverage / quotes found in the redacted CV | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |

Null-vs-guess error: the label says unknown (null, or an empty list) and the model filled something.
For CVs it is counted on level and years of facts that match the label; a wrong fact counts in
precision instead.

Where v1 guessed and v2 stopped:
- Postings: `education_equivalent_experience: false` when the posting never mentions it (7 postings;
  the v1 prompt's own example taught `false`); "Bilingualism (English and French) is an asset" read as
  required French, because without a requirements heading v1 takes every line as a requirement.
- CVs: a level of 2 for every skill with no level stated (the bulk of the 30); "MATLAB, Python (basic)"
  gave MATLAB level 1; "with 4 years of experience" copied as 4 years on each skill in that sentence;
  "Working toward the P.Eng. licence", "CPA candidate" and "G2 gas licence (in progress)" listed as
  licences; domains quoted from the name line, and one domain found by joining two lines.

What v3 added over v2: skill levels stated only in the skills list ("Excel (advanced)", "Tableau
(basic)"); "QuickBooks experience is a plus" and "Experience with Tableau is an asset" moved from
must to nice; "3 to 5 years" read as 3 (v1 and v2 took 5).

Still wrong in v3: Ben's CV gets "bim" as a skill (it is a goal in his summary, not a skill), and
"credit union" is not recognised as finance in ex-cv03.

**Caveat, read before quoting these numbers.** The fake provider's extraction rules were written
from the same v2 and v3 prompt text (each rule is marked with the version that adds it in
`ai/fake_llm.py`), and the 2 new postings and 3 new CVs were written by the same agent that wrote
those rules. So v3's near-perfect score shows that the rules and the prompts agree on this small set;
it says nothing about how a real model follows the prompts. Rerun all three pins with a real
`LLM_PROVIDER` (and a human review of the labels) before calling v3 an improvement.
