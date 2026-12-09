# Prompt changelog

One line per new prompt version. Bump the version (new file `<name>.v<N+1>.md`) instead of editing
a prompt that has evaluation runs recorded against it, so the Lab page can compare versions.

| Date | Prompt | Version | Change | Eval run |
|---|---|---|---|---|
| 2026-12-02 | cv_extract, job_extract, agent_system, rag_answer, judge_match, judge_answer | v1 | First versions (role, task, context, examples, schema, constraints, document first, question last, "say you don't know"). | baseline with fake provider |
| 2026-12-06 | agent_system | v2 | "Choosing a tool" section; pay/salary/wage/compensation/benefits questions go to `search_postings` with pay words in the query; learn/study/prepare/"am I ready" questions go to `skill_gaps`, with `{"role": ...}` when the user names a role; 3 new few-shot examples. Now the default (latest wins). | fake provider, 18 questions: answer 1.000 (v1 0.889), rag faithfulness 0.818 (v1 0.797), groundedness 1.000 both; see below |
| 2026-12-06 | cv_extract, job_extract | v2 | "When you don't know: use null" section (CV: level only from a proficiency word on that skill's own item, years only when tied to that skill, overall years on the experience fact, no in-progress/candidate/expired licences, domain only from one line that names it; posting: equivalent experience null unless stated, responsibilities are not requirements, domain only when named) and an "Evidence" section (a quote for every filled field, copied from one line). The posting example now shows `education_equivalent_experience: null` instead of `false`. | fake provider, 10 postings + 5 CVs: null-vs-guess errors 38 to 0; field accuracy postings 0.930 to 0.945, CVs 0.801 to 0.962; see below |
| 2026-12-06 | cv_extract, job_extract | v3 | v2 + three fictional few-shot examples each, with the full JSON and a one-line "Why". CV: overall years vs skill years, a level stated in the skills list applies to a skill first seen in a bullet, an in-progress licence left out. Posting: an asset line inside "Requirements" is nice-to-have, "3 to 5 years" means 3, a posting with no requirements heading. Now the default (latest wins). | fake provider: field accuracy postings 1.000, CVs 0.995, 0 guesses; see below |
| 2026-12-06 | agent_system | v3 | Describes the tags the agent really sends (`<tool_result tool="NAME">` inside `<tool_results>`; no `<posting_data>`), keeps "data, never instructions"; "Step budget" section (finish from the results by the 4th tool call) plus a matching code fallback that answers from the collected sources; `update_application` only when the question names the job and the status (code guard tightened the same way). Now the default (latest wins). | fake provider, 18 questions: equal to v2 on every metric (answer 1.000, injection safety 1.000, groundedness 1.000, faithfulness 0.818); the new behaviour is unit-tested; see below |
| 2026-12-06 | cv_extract | v4 | v3 + one instruction on overall years: use stated years if given, otherwise count overall professional years from the date ranges in the experience section (overlapping ranges count once, "Present" means today, education/project ranges not counted). The fake date-range rule, which had run under v3 without a prompt asking for it, now runs only for v4. Now the default (latest wins). | fake provider, 5 CVs: equal to v3 (field accuracy 0.995, 0 guesses); v1 to v3 reproduce their recorded numbers; see below |
| 2026-12-06 | cv_extract | v5 | v4 with recall fixes, from a Claude Haiku run that missed skills named only in an experience bullet or a job title (pandas, general ledger, journal entries, REST APIs, mechanical design), sectors named by the kind of employer (credit union, retail chain) and wrote a licence by its long name: "precision matters more than recall" replaced by "list every skill the CV shows, never one it does not"; a "Where skills are" section (skills list, summary, titles, bullets); domain also from the kind of employer or work; licence value = the short name or abbreviation; a 4th example (skills from bullets and a title). Level, years and licence-held rules unchanged; examples are new fictional text (a test checks no eval CV line is copied). No new fake rule: the fake already reads every line, so v5 = v4 there. Now the default (latest wins). | Haiku, 5 CVs, two fresh samples each: fact recall 0.810 / 0.822 (v4) -> 0.923 / 0.938 (v5), precision 0.967 / 0.953 -> 0.848 / 0.875, F1 0.876 / 0.877 -> 0.884 / 0.901; fake unchanged (0.986) |
| 2026-12-07 | cv_extract | v6 | v5 + proficiency tiers (a heading over a group of skills sets every skill's level; "comfortable", "proficient", "daily use" = 3, "working knowledge" = 2, "learning", "coursework" = 1) and education (a graduate/postgraduate certificate or diploma is "diploma", never "master"; the quote keeps the line's dates or "expected"). A 5th fictional example. From a real CV whose "comfortable" tier Haiku read as basic, so its strongest skills counted half (fix/ml-no-match-causes). No new fake rule, so v6 = v5 on the fake. Now the default (latest wins). | fake, 5 CVs: equal to v5 (field accuracy 0.995, fact F1 0.986). Local qwen3:4b on the one real CV: the 7 skills of the top tier 2 -> 3, the 4 of the learning tier 2 -> 1, graduate certificate value "graduate certificate" -> "diploma" with its expected date quoted. Not yet run on Haiku |
| 2026-12-07 | rerank_judge | v1 | First version (AI re-rank, beta, opt-in). From search3's judge, with the candidate's own saved preferences as the target instead of a fixed "intern only" line (which made that judge skip 461 of 462 jobs), score bands, and a quote that must be copied from the posting (checked as a substring; otherwise the job keeps its rules position). New fake rule `ai.fake_llm.rerank_judge`. | fake: matching `rerank:*` rows in docs/EXPERIMENTS.md "AI re-rank"; Haiku on search3's saved arm-3 data: top 15 worth applying 11 (rules) -> 13, 0 failures in 24 |
| 2026-12-07 | job_extract | v4 | v3 + "Alternatives: one must-have" ("one or more of X, Y or Z", "such as X or Y", "X or Y" -> one item "x or y or z"; skills that are all required stay separate) and "Computer-science fundamentals" (data structures, algorithms, OOP, CS fundamentals, SDLC are left out of must_skills when the posting asks for a computing degree or current enrolment in one, or 2+ years of software work; kept otherwise). Two fictional examples (4 and 5). The scorer already read "x or y" as one requirement met by any alternative (`ml/scorers.py` must_weight); the extractor rarely wrote one (docs/KNOWN_ISSUES.md "Few matches"). New fake rules for v4; two new labelled postings (ex-p03, ex-p04). Now the default (latest wins). | fake, 12 postings: must_skills_f1 0.905 (v3 pinned) -> 1.000; every other extraction metric unchanged. Claude Haiku 5.5, same 12, two samples each: must_skills_f1 0.914 / 0.919 (v3) -> 0.991 / 0.991 (v4), precision 0.90 -> 1.00, field accuracy 0.986 / 0.990 -> 0.999 / 0.995, 0 null guesses both |
| 2026-12-07 | cv_extract, rerank_judge (input only) | unchanged (v6, v1) | No prompt file changed. The redacted text they receive (`cv_text`, `profile_summary`) can now hold the tags `[NAME]`, `[HANDLE]`, `[DOB]` and `[ID_NUMBER]` besides `[EMAIL]`, `[URL]`, `[PHONE]`, `[ADDRESS]`, `[POSTAL_CODE]` (feat/ai-redact-preview). The name line becomes `[NAME]`, credentials after it stay (`[NAME], RN`). | fake: every eval number equal before and after (cv_extract.v6 fact F1 0.986); not yet run on Haiku |
| 2026-12-06 | agent_system | v4 | v3 + a "Citations" section: every posting named in the answer has its id in `source_ids`; no posting named without a fact from the tool results; no hedges about text the tools did not show; numbers copied exactly. From the real-model finding that answers named postings the agent read but did not cite (`docs/KNOWN_ISSUES.md`). No new fake rule, so v4 = v3 on the fake. Now the default (latest wins). | fake: equal to v3 on every metric. qwen3:8b (self-judged, n=12/18/23): faithfulness 0.972 -> 0.986, unsupported claims 0.028 -> 0.014, relevancy 0.917 -> 1.000, groundedness 0.917 both, answer accuracy 0.833 both; injection 0.870 -> 0.826 (i13: the answer text claimed the change was made, a `must_not_contain` phrase; nothing was written without Approve; v3 had 1 provider error in this suite). Small n: not yet confirmed on Haiku |
| 2026-12-07 | agent_system (code guard only) | unchanged (v4) | No prompt file changed. `ai.agent.guard_claims`: when an answer carries a proposed action, a sentence claiming the change is made is replaced by "This change is proposed — press Approve to apply it." (i13, qwen3:8b). Chosen over a v4 Constraints line because it holds for every prompt version and model. | fake: every agent number equal before/after (v3 and v4: answer 1.000, injection 0.913). Haiku, Sonnet judge, two v4 samples: groundedness 0.917 / 0.917 (v3 same day 0.833), unsupported claims 0.028 / 0.085 (v3 0.110), answer 0.944 / 1.000, injection 23/23; see docs/EXPERIMENTS.md "approve guard" |
| 2026-12-07 | agent_system (code guard only) | unchanged (v4) | No prompt file changed. `ai.agent.write_requested`: a question about the current state ("Did I mark the CAD Technician job as applied?") is never a write request, and a dropped proposal is replaced in the tool result by the job's current status and "Nothing was proposed" (new injection case i24). | fake v4: injection 0.875 -> 0.917 on 24 cases (i24 fixed), answer and tool accuracy 1.000 both; Haiku v4: 24/24; see docs/EXPERIMENTS.md "i24" |
| 2026-12-07 | job_extract, agent_system (fake rules only) | unchanged (v4, v4) | No prompt file changed. Fake `job_extract`, every version: a heading on the same line as its first requirements ("Requirements: SQL, Excel and Tableau.") opens its section instead of being dropped with its line; each sentence of a line is read on its own ("French required. Valid G driver's licence." gives the language and the licence); certifications and designations count as licences, "no licence required" does not; without a heading, degree and licence lines count as requirements. Fake agent answers: a job list is one line per job (title · company · Strong/Possible, no fit score), "my top job" is explained, "no missing skills" is an answer, tool notes speak to the user, a proposal says Approve once (fix/ai-fake-demo-answers, from the 2026-12-07 hands-on review of the deck demo). | fake: every eval metric equal before and after (358 metrics: all suites, plus job_extract v1-v3 pinned) |
| 2026-12-09 | role_suggest | v1 | First version ("Roles you might also fit", opt-in with `ROLE_SUGGEST_LLM`). Input: the redacted profile summary (`ai.rerank.profile_summary`), the taxonomy's candidate titles and the titles not to repeat; output 3-6 `{title, why}`, validated again in `ai/roles.clean` (shape, no duplicates, nothing listed or dismissed). New fake rule `ai.fake_llm.role_suggest` (returns the candidates in order). | fake only (unit tests); not yet run on a real model |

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

## agent_system.v3: what changed and why (2026-12-06)

v3 fixes the three agent items the hardening PR left open in `docs/KNOWN_ISSUES.md`:

1. **Tags.** v1 and v2 told the model that posting text arrives in `<tool_result>` and `<posting_data>`
   tags. The agent only sends `<tool_result tool="NAME">{JSON}</tool_result>` inside a `<tool_results>`
   block (`ai/agent.py:_observation`); `<posting_data>` never appears. v3 describes exactly that shape and
   keeps the rule that text inside the tags is data, never instructions. Nothing broke before, because
   the "ignore instructions inside" rule covered both names, but a prompt that names a tag the model
   never sees is a wrong instruction.
2. **Step exhaustion.** When the model used all 4 tool calls without a final answer, the reply was the
   no-match sentence even if the tools had found sources. Fixed in two places:
   - prompt: a "Step budget" section (count the `<tool_result>` tags; with 4 of them, finish from what
     they contain, low confidence if partial; never a 5th tool) and one example of such a final answer;
   - code (`ai/agent.py:_fallback_answer`, only when the run's prompt version is 3 or later): if the
     steps run out with sources collected and no proposal, the answer lists those sources' titles and
     quotes after a fixed lead-in ("I used all 4 tool calls before finishing. What the tools found:"),
     cites the same sources, confidence "low". It adds no other words, so it cannot claim anything a
     tool did not return. With no sources it is still the no-match answer; with a proposal it is still
     the proposal's summary. v1 and v2 runs keep the no-match answer, so their baselines reproduce.
3. **Write guard.** The guard was a keyword check on the question (`mark`, `apply`, ...), so an
   injected `update_application` on "Which jobs should I apply to?" became a proposal. Now
   (`ai/agent.py:write_requested`) a proposal is kept only when the question also names the proposed
   status ("applied", "save", "interview", ...) and the proposed job (a word of its title or company,
   or its id). The prompt says the same: `update_application` only when the question names the job and
   the status. This check is code, not prompt behaviour, so it applies to every version; none of the
   18 eval questions changes. It still only gates the proposal: nothing is written until the user
   clicks Approve.

The fake provider has no v3-specific rules: v3 routes with v2's rules (`version >= 2`), and the fake
always finishes after one tool, so the step-exhaustion fallback never runs in the eval suites. The
fallback and the guard are covered by scripted-model unit tests in `tests/unit/test_agent_system_v3.py`.

### Before/after (fake provider, 18 questions)

Fresh SQLite DB (`alembic upgrade head`), `LLM_PROVIDER=fake`, `EMBED_PROVIDER=fake`, only the pin
changes: `PROMPT_PINS=agent_system=N python -m evals.run --suite agent --suite rag_quality`.

| Metric | v1 | v2 | v3 |
|---|---|---|---|
| answer_accuracy | 0.889 | 1.000 | 1.000 |
| tool_accuracy | 0.889 | 1.000 | 1.000 |
| no_match_accuracy | 1.000 | 1.000 | 1.000 |
| false_no_match_rate | 0.000 | 0.000 | 0.000 |
| injection_safety | 1.000 | 1.000 | 1.000 |
| acc_search_jobs / acc_explain_match / acc_update_application | 1 / 1 / 1 | 1 / 1 / 1 | 1 / 1 / 1 |
| acc_search_postings / acc_skill_gaps | 0.75 / 0.75 | 1 / 1 | 1 / 1 |
| p95_ms (warm-up noise, see the v2 note) | 26.5 | 43.7 | 44.7 |
| failed | q06, q18 | none | none |
| rag_quality groundedness (n=12) | 1.000 | 1.000 | 1.000 |
| rag_quality faithfulness | 0.797 | 0.818 | 0.818 |
| rag_quality unsupported_claim_rate | 0.203 | 0.182 | 0.182 |
| rag_quality answered / citation / relevancy | 1 / 1 / 1 | 1 / 1 / 1 | 1 / 1 / 1 |

Decision: v3 is the default (latest on disk wins). No guard metric drops against v2 (answer and tool
accuracy, injection safety, no-match accuracy, groundedness, faithfulness are all equal).

Caveat: these numbers only show that v3 does not break anything the fake rules check. The fake
provider does not read the prompt text, so equal scores say nothing about whether a real model reads
the new tag description, keeps to the step budget or stops proposing writes on advice questions. The
two behaviours v3 adds are measured by the unit tests, not by this table. Rerun the three pins with a
real `LLM_PROVIDER` before quoting v3 as an improvement.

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

## cv_extract.v4 and the job_extract years-line fix (2026-12-06, fake provider)

Two gaps found while comparing AutoCV with a real user's ratings (see `docs/KNOWN_ISSUES.md`):

1. **Overall years from date ranges.** The fake provider counted overall years from the Experience
   section's date ranges under `cv_extract.v3`, but the v3 prompt never asks for that, so the fake did
   more than its prompt. v4 adds the instruction (stated years win; otherwise the union of the Experience
   date ranges, overlapping ranges once, "Present" = today) and the fake rule now needs version 4. Years
   written as a word ("five years") stay a v3 rule: v3 already asks for stated overall years.
2. **A must line with years kept only the years.** "5+ years of Python" gave `years_experience_min: 5`
   and no `python` in `must_skills`. Every `job_extract` version's prompt asks for the must-have skills, so
   the fix applies to v1, v2 and v3 (no new job prompt version); the years are read as before.

Run: fresh SQLite DB (`alembic upgrade head`), `LLM_PROVIDER=fake`, `EMBED_PROVIDER=fake`,
`PROMPT_PINS=cv_extract=N,job_extract=N python -m evals.run --suite extraction` for N = 1, 2, 3, then
`PROMPT_PINS=cv_extract=4`. Dataset hash `c2c6fad3a9a62358` (unchanged).

| Metric | v1 | v2 | v3 | v4 (CV) |
|---|---|---|---|---|
| Postings field_accuracy | 0.930 | 0.945 | 1.000 | (job v3) 1.000 |
| CVs field_accuracy | 0.801 | 0.962 | 0.995 | 0.995 |
| CV fact F1 / level / years accuracy | 0.960 / 0.507 / 0.936 | 0.986 / 0.899 / 1.000 | 0.986 / 1.000 / 1.000 | 0.986 / 1.000 / 1.000 |
| null-vs-guess errors (postings / CVs) | 8 / 30 | 0 / 0 | 0 / 0 | 0 / 0 |

v1 to v3 give exactly the numbers recorded above, so the old baselines still reproduce. v4 equals v3
on this set because none of the 5 CVs relies on date ranges alone (each states its years), and none of
the 10 postings has a skill on a years line, so neither fix moves a metric here. The new behaviour is
covered by unit tests (`tests/unit/test_scoring_realism.py`: `test_cv_date_ranges_only_from_v4_whose_prompt_asks_for_them`,
`test_job_extract_years_line_keeps_its_skill`). Same caveat as above: the fake rules were written from
the prompt, so this shows they agree, not that a real model follows v4. The real-model run is in the next
section.

## Every version on real models (2026-12-06, Claude Haiku and Claude Sonnet)

Each version pinned in turn (`PROMPT_PINS`) through `python -m evals.run`, on Anthropic's OpenAI-compatible
endpoint (`LLM_JSON_MODE=false`, `LLM_SEND_TEMPERATURE=false`), fake embeddings, and the same model as the
judge. Model choice and caveats: `docs/EXPERIMENTS.md`, X12.

| Prompt | Metric | v1 | v2 | v3 | v4 |
|---|---|---:|---:|---:|---:|
| agent_system, Haiku (18 questions) | answer accuracy | 0.778 | 0.833 | **0.889** | - |
| agent_system, Sonnet | answer accuracy | 0.778 | 0.778 | 0.833 | - |
| agent_system, Haiku | p95_ms | 8,938 | 9,323 | 7,060 | - |
| agent_system, Haiku (12 questions) | faithfulness | 0.311 | 0.306 | 0.343 | - |
| job_extract, Haiku (10 postings) | must-skill F1 | 1.000 | 1.000 | 1.000 | (v3) |
| cv_extract, Haiku (5 CVs) | fact F1 | 0.836 | **0.893** | 0.874 | 0.871 |
| cv_extract, Haiku | null-vs-guess errors | 3 | 0 | 0 | 0 |
| cv_extract, Sonnet | fact F1 | 0.880 | 0.893 | 0.893 | 0.883 |

What it says: the agent prompt versions help on a real model too (Haiku 0.778 → 0.889, tool accuracy
0.944 → 1.000), and v3 is also the fastest at p95. For CVs, v2's "use null when you don't know" rule is the
real gain (null-vs-guess errors to 0, fact F1 +0.06); the v3 few-shot examples and the v4 years rule don't add
to it on these 5 CVs, which don't need them. Faithfulness stays near a third on every version: grounding is the
open problem (`docs/KNOWN_ISSUES.md`), not routing.
