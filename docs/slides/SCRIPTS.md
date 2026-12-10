# Speaking scripts: AutoCV final presentation, Thu Dec 10


12 slides, 11:03 of speaking time inside the 12:00 slot (57 s of slack for the hand-overs and a slow press). Each
section below is one speaker. "Arrive" is what you say when the slide appears showing only its title; "Press n"
is what you say after the n-th arrow key (a build step on screen). The words in quotation marks are the lines to say;
the **On screen** line is what the audience sees at that step, so the voice and the slide say the same thing. The
cues in the presenter view (`docs/slides/presenter.html`) are the same steps, shortened. Every number you say is on the
slide or in its notes; where it comes from is in `NUMBERS.md`. If a number is not on this page, do not say it.

| Slide | Title | Speaker | Time |
|---|---|---|---|
| 1 | Out of 173 jobs, which 44 are worth your time? | Alejandro | 0:25 |
| 2 | Job boards show everything. You filter by hand. | Alejandro | 0:25 |
| 3 | The daily pipeline | Alejandro | 0:40 |
| 4 | Live demo | David (Brayan for the assistant) | 5:15 |
| 5 | Hard requirements are checked first | Lili | 0:30 |
| 6 | How the assistant answers | Brayan | 0:30 |
| 7 | How the AI parts score | Brayan | 0:33 |
| 8 | Safeguards | Lili | 0:40 |
| 9 | Under the hood | Carlos | 0:45 |
| 10 | Problems we hit | Carlos | 0:25 |
| 11 | The hardest problem, then what's next | Lili | 0:30 |
| 12 | Team contributions | Alejandro | 0:25 |
| | **Total** | | **11:03** |

Per speaker: Alejandro 1:55 (slides 1, 2, 3, 12), David 2:50 of slide 4, Brayan 2:15 of slide 4 plus 0:55
(slides 6, 7), with 10 s of slack inside the 5:15, Lili 1:40 (slides 5, 8, 11), Carlos 1:10 (slides 9, 10). Two press rules: press once and wait for the
motion to finish before you talk over the next line; a second press finishes the motion at once if you are behind.

---

## Alejandro: slides 1, 2, 3 and 12 (1:55)

### Slide 1: Out of 173 jobs, which 44 are worth your time? (0:25)

- **Arrive (0:05).** On screen: the question. "We are Team Latin Mafia. Calibrada is our five names: Carlos, Lili, Brayan, Alejandro and David. It also means calibrated." Pause two seconds on the question.
- **Press 1 (0:03).** On screen: 173. "173 real postings from one job search."
- **Press 2 (0:03).** On screen: one CV. "Each one scored against one CV."
- **Press 3 (0:04).** On screen: 26. "26 are blocked by a hard rule."
- **Press 4 (0:03).** On screen: 103. "103 are a weak fit."
- **Press 5 (0:04).** On screen: 44, 2 Strong and 42 Possible. "44 are worth applying to: 2 Strong and 42 Possible."
- **Press 6 (0:03).** On screen: the funnel with real postings. "173 down to 44."

### Slide 2: Job boards show everything. You filter by hand. (0:25)

- **Arrive (0:03).** "Job boards show everything. You filter by hand."
- **Press 1 (0:04).** On screen: the board. "Job boards rank by date and keywords, not by whether you can apply."
- **Press 2 (0:08).** On screen: struck-through postings, the 6 h bar. "These are real postings: French required, deadline passed, a master's. Reading all 173 by hand takes about six hours."
- **Press 3 (0:06).** On screen: the 9 min bar, 2 Strong. "AutoCV checks the hard rules first. About nine minutes to read its 2 Strong."
- **Press 4 (0:04).** On screen: "No strong matches today". "And when nothing passes, it says so instead of padding the feed."

### Slide 3: The daily pipeline (0:40)

- **Arrive (0:02).** "The daily pipeline."
- **Press 1 (0:04).** On screen: 15 boards. "Every morning we read 15 public job boards."
- **Press 2 (0:03).** On screen: normalize and dedupe. "We normalize and remove duplicates."
- **Press 3 (0:06).** On screen: a posting becoming requirements. "The model reads each posting into a list of requirements, with prompt version 4."
- **Press 4 (0:07).** On screen: CV, redacted, confirmed facts. "Your CV is redacted before any model sees it, and you confirm its facts. Nothing unconfirmed is used."
- **Press 5 (0:06).** On screen: 9 gates with quotes. "Then nine hard gates, each one quoting the posting."
- **Press 6 (0:06).** On screen: score 89 with its points. "Then the score. Why 89: each category's points, with direction at 20 of 20."
- **Press 7 (0:06).** On screen: the Radar feed, 3 jobs. "Out to the Radar feed: three jobs worth a look. Over to David."

### Slide 12: Team contributions (0:25)

- **Arrive (0:03).** "Who built what, in plain words."
- **Say over the cards (0:17).** On screen: five cards with name, role, what they built and three PR links each. "I lead the data, the evaluations and the AI layer: live job boards, the AI that reads each posting, and tests for every AI part. Lili built the hard-requirement checks and the human-labelled test. David built the feed screens, CV upload and the approve step. Brayan built the assistant that cites its sources and says when nothing fits. Carlos wrote the sign-in and feed-filter tests and fixed the repeat-paste bug. Every card links to merged pull requests."
- **Press 1 (0:05).** On screen: "Every job checked. Only the ones worth your time." and the repository link. "Every job checked, only the ones worth your time. Questions?"

### Alejandro: likely questions (one line each)

- **Why not just filter by keywords?** A keyword filter hides jobs a career changer could get, and a date sort shows everything; we check the hard requirements separately from a calibrated score.
- **Where do the 173 postings come from?** One real job search on 15 public boards, scored on Dec 6; the run database stays outside the repo.
- **Is the "6 hours" real?** It is a model on the same 173 postings: skim to the dealbreaker, read keepers fully, about 5.8 h (4.1 to 7.8); sources are in the notes of slides 1 and 2.
- **Who did what, and how do you know?** The slide is checked against `gh pr list --state merged`; counts are in `docs/slides/contributions.md`, and AI use is disclosed per change in `AI_USE.md`.
- **Did you use AI to build it?** Yes, and every change is a row in `AI_USE.md`; we claim only what we can explain, and the false "done" the assistant once produced is on the Problems slide.
- **What did it cost to run?** About USD 0.21 for one Haiku run over 173 postings (slide 9).
- **Why did you only review a few teammates' PRs?** The planned review ring did not happen; it is in the open limits of `contributions.md` (21 of 146 PRs have a review).

---

## David: slide 4, the live demo (2:50 of 5:15)

Before: the deck is open from EC2, https://16-54-36-177.sslip.io/slides/deck.html, on the demo slide (`DEMO.md`, "The plan
for Dec 10"). The **Local / EC2** switch above the app says which one is live; if EC2 is slow or down, click **Local**
(the same slide on serve.py). EC2 does not reset Ana's data, so the scripted answer and Approve happen once. If the app
is down, press V and narrate the same lines over the backup video (2 min 21 s, so speak faster than the live version).

### Slide 4: Live demo (steps 0 to 2)

- **Arrive (0:15).** On screen: "Live demo", four things to watch (a short feed with 3 reasons, "Unknown" asks you, answers show their source, saved only on Approve). "This is Ana, our demo user: a made-up person with a made-up CV, so no real data is on the screen. Watch four things: a short feed, an Unknown that asks you, answers with their source, and a save that waits for Approve." Press **A** to start the auto demo.
- **Step 1, sign in and CV (0:40).** On screen: sign-in, the CV upload, the fact review. "I sign in as Ana. We offer email, Google or a New user demo. I upload her CV and the facts it found come up unconfirmed. I confirm them one by one; only confirmed facts are used for matching."
- **Step 1, Radar (0:40).** On screen: the Radar: "Today's 3" as three big ranked cards with three reasons each, then "Also worth a look" as one-line rows: on EC2 10 matches out of 230 jobs checked (Data Analyst, Rideau Health Analytics; Data Analyst, Public Health; Data Analyst, Project Delivery; then 7 rows), on Local 6 jobs in all. "This is the Radar, a short feed: today's three best as cards, then the rest as rows, ten jobs out of 230 checked. Every card has three plain reasons, and the hard rules were checked before the score."
- **Step 1, Check a job (0:35).** On screen: the paste box. "Check a job: I paste any posting, or a Greenhouse, Lever, Ashby or SmartRecruiters link, with no title or company to type."
- **Step 2 (0:40).** On screen: "Needs your answer: do you hold PMP?" with the quote from the posting. "This job is Unknown: the posting asks for PMP and Ana's CV does not say. It asks instead of rejecting. I answer Yes, I hold it, and the job becomes eligible." Hand over: "Brayan will show the assistant."

### David: likely questions

- **What if the demo fails?** The recorded backup video plays in the same slide (press V); the same run is `docs/slides/media/demo-ana.mp4`.
- **Is this real data?** No: Ana, Ben and the demo catalog are synthetic fixtures; the scores are real outputs of our scorer on them.
- **Can I try it?** Yes, a free public test runs on Render + Neon; it sleeps after 15 idle minutes, so the first load takes about a minute.
- **How do you handle accessibility?** An audit fixed three WCAG contrast failures through the colour tokens, and a unit test fails if an audited colour pair drops below its threshold; there is also a 360 px phone smoke test (#22, #58).
- **What did users say?** Five sessions with people outside the team (#131); the results are in `docs/USABILITY.md` and one finding was fixed in #156.
- **What does the Approve step do?** Nothing is saved until you press Approve; a double click is refused as already approved (see slide 8).

---

## Brayan: slide 4 assistant part (2:15 of 5:15), slides 6 and 7 (0:55)

### Slide 4: Live demo (steps 3 and 4)

- **Step 3 (1:00).** On screen: the assistant sheet. "Now the assistant. I ask: Which jobs match me in Ottawa? Look at the chip: it shows the tool it used, and the answer lists its source with a quote from the posting. If it had no source it would say it could not find it."
- **Step 4 (1:15).** On screen: first the skill gaps answer, then a proposal card with Approve and Cancel, then Applications. Before any save, ask: What should I learn to be ready for a data analyst job? "It checks my skill gaps against the jobs, and names what is missing." (Show this now: after the save, the Skill gaps card reads "No gaps".) "Now I ask it to save the Insurance Data Analyst job. It does not save it. It proposes the change and waits. Only when I press Approve does the job appear under Applications, and it runs once. Over to Lili."

### Slide 6: How the assistant answers (0:30)

- **Arrive (0:02).** "How the assistant answers."
- **Press 1 (0:08).** On screen: the question and five tools. "Take the question, which jobs match me in Ottawa. The model picks one of five tools, and it may make at most four calls."
- **Press 2 (0:07).** On screen: the tool result with its numbered source. "The result comes back tagged as data, with a numbered source."
- **Press 3 (0:07).** On screen: the answer citing the source and the no-source message. "The answer cites that source. If there is no source, it says: I couldn't find that."
- **Press 4 (0:06).** On screen: the injected order in a posting being ignored. "An order hidden inside a posting is read as text, not obeyed."

### Slide 7: How the AI parts score (0:33)

- **Arrive (0:02).** "How the AI parts score, on our test set."
- **Press 1 (0:04).** On screen: 18 question dots, one red, a bar to 94%. "It picks the right answer 94% of the time, 17 of 18 questions."
- **Press 2 (0:04).** On screen: a shield, 23 arrows bouncing off, 23/23. "It blocked all 23 injected orders."
- **Press 3 (0:08).** On screen: a bar to 83% (v3), then 92% (v4), "v3 83% → v4 92%". "It cites its sources: 83% with prompt version 3, 92% with version 4, the same day. That is one answer in twelve, so we say version 4 meets our targets, not that it is proven better."
- **Press 4 (0:08).** On screen: right tool 18/18, a dial at Strong 0.70 with P 0.875 and R 0.636, 1 of 18 wrong, "Shown each time". "It picked the right tool 18 of 18 times. Strong needs a fit of 0.70; on 151 held-out pairs, precision is 0.875 and recall 0.636. One answer was wrong, question 14: a false Strong where eligibility was unknown. Every answer shows its tool and source, and every fit shows its points."
- **Press 5 (0:05).** On screen: Tested on Claude Haiku → Live app: Amazon Nova on Bedrock. "We evaluated with Claude Haiku, about 13 times cheaper than Sonnet; the live app runs Amazon Nova on Bedrock. Over to Lili."

### Brayan: likely questions

- **How does it say "I don't know"?** With no sources the agent returns a fixed text, "I couldn't find that in your jobs or profile", and retrieval below a similarity floor is a no-match without calling the model (`ai/contracts.py`, `ai/rag.py`; floor 0.60 chosen in experiment X06, #89).
- **What can the assistant change?** Only one tool writes, `update_application`, and it only proposes; the write runs on Approve, once (`ai/agent.py`).
- **What about prompt injection?** Tool results are wrapped in a tag the system prompt calls data; 23 of 23 injected orders were blocked in our eval.
- **Is 92% better than 83%?** Not proven: an older v3 run read 58%, so run-to-run noise is as large as the gap; v4 met the targets twice.
- **Why Haiku and not Sonnet?** About 13 times cheaper on the same tests with similar scores; Sonnet got 100% right and 23 of 23 blocked on Dec 6, noted in slide 7's notes.
- **Does the test use a real model?** The unit tests use a fake model with no key; the 94% and 92% are real-model runs (Dec 6 and Dec 7).

---

## Lili: slides 5, 8 and 11 (1:40)

### Slide 5: Hard requirements are checked first (0:30)

- **Arrive (0:03).** "Hard requirements first; missing information becomes a question."
- **Press 1 (0:05).** On screen: gates, each quoting the posting. "Each requirement is its own gate, and it quotes the posting."
- **Press 2 (0:06).** On screen: 9 of 9, Strong, 89. "Insurance Data Analyst: nine of nine gates pass, and only then is it scored: Strong, 89."
- **Press 3 (0:06).** On screen: PMP, Unknown, with its question. "Data Analyst, Project Delivery: PMP is not on the CV, so the gate is Unknown, and it is shown with its question."
- **Press 4 (0:05).** On screen: BI Analyst, Toronto, FAIL. "BI Analyst in Toronto: one gate fails, location, so it is hidden."
- **Press 5 (0:05).** On screen: Pass, Unknown, Fail. "Pass is scored, Unknown asks, Fail is hidden. Over to Brayan."

### Slide 8: Safeguards (0:40)

- **Arrive (0:04).** On screen: the title "Safeguards: limits, approvals, “I don't know”". "Safeguards: the limits we put on the system, the approvals it needs, and what it does when it does not know."
- **Press 1 (0:04).** On screen: CV, "You confirm facts". "Facts read from your CV wait for you; only the ones you confirm are matched."
- **Press 2 (0:06).** On screen: Redact, "Redacted first". "The CV is redacted before any model call: name, contacts and ID numbers are removed, and you can preview what the model sees."
- **Press 3 (0:06).** On screen: Model, "≤ 4 tool calls", "text = data". "The model gets at most four tool calls, and text inside a posting is data, never an order."
- **Press 4 (0:10).** On screen: Unsure?, branches "Asks you" and "I couldn't find that". "When it is unsure, it asks. A requirement we cannot check shows Needs your answer; it never rejects the job silently. With no source it says, I couldn't find that. Every answer lists its tool and its sources."
- **Press 5 (0:05).** On screen: Approve, "Nothing saved yet". "The assistant only proposes a change. Nothing is saved until you press Approve."
- **Press 6 (0:05).** On screen: Saved, "Runs once", and the line "The assistant proposes. Only you approve." "It runs once. The assistant proposes; only you approve. Over to Carlos."

### Slide 11: The hardest problem, then what's next (0:30)

- **Arrive (0:03).** "The hardest problem: a fit score a person would agree with."
- **Press 1 (0:05).** On screen: six inputs merging into one Fit score. "Six inputs go into one fit score."
- **Press 2 (0:06).** On screen: tried versus worked. "Trained models did not beat our weighted formula: nDCG 0.903 for each, a tie."
- **Press 3 (0:08).** On screen: Still hard, three limits. "It is still hard. We have few person-made labels, and tuning on them did not beat the baseline on test. Our one risk is recall: good jobs get hidden. And our rules found the fewest of a real seeker's picks, 4 of 12."
- **Press 4 (0:08).** On screen: the four phases. "The risk stays on screen. Phase 1 is built, with the AI re-rank as a beta. Next is applying faster, then the cloud. Over to Alejandro."

### Lili: likely questions

- **What does UNKNOWN mean for the score?** It never counts as a fail; it caps the label at Possible and asks you (`ml/gates.py`).
- **How did you get human labels?** The team labelled 400 pairs blind on synthetic profiles (480 annotations, 92.5% agreement, kappa 0.654, #145).
- **Why is the formula not a trained model?** A random forest tied it on nDCG (0.903 each); with few labels the explainable formula stays, and the learned ranker waits for Phase 2.
- **Why 4 of 12 is not a failure?** It is the pickiest list; 12 picks are too few to call a winner (Wilson 95%: 4 of 12 is 14 to 61%). The cut slide's detail is in the slide 11 notes.
- **What does the redaction miss?** It is rules plus an optional small local model, so it can miss a name; that is why the preview exists (`ai/redact.py` says it is a heuristic, not a guarantee).
- **Is anything stored from the CV?** The file is stored for the user, the redacted text goes to the model, and logs keep only counts per category, never the text.

---

## Carlos: slides 9 and 10 (1:10)

### Slide 9: Under the hood (0:45)

- **Arrive (0:02).** "What runs it."
- **Press 1 (0:08).** On screen: React app, FastAPI, Postgres. "One FastAPI process with 37 routes under /v1, serving a React app, on Postgres with pgvector, or SQLite on a laptop."
- **Press 2 (0:08).** On screen: the scheduler and the Slack card. "A scheduler runs at 08:00 UTC and posts one Slack digest. M mutes the chime."
- **Press 3 (0:09).** On screen: GitHub Actions card, 5 jobs. "CI is GitHub Actions: it runs on every pull request and every push to main. The same gate is also one command on our laptops."
- **Press 4 (0:10).** On screen: Docker deploy card. "We ship Docker images. Demo day runs live on EC2 with Bedrock models, torn down right after; the local run and the backup video are the backups. There is also a free public test on Render and Neon."
- **Press 5 (0:08).** On screen: cost card. "And cost: Claude Haiku is about 13 times cheaper than Sonnet. One run over 173 postings costs about USD 0.21."

### Slide 10: Problems we hit (0:25)

- **Arrive (0:02).** "Problems we hit, one each."
- **Press 1 (0:05).** On screen: Alejandro's card. "Alejandro: long postings were cut off. Now the model reads all of it."
- **Press 2 (0:05).** On screen: Lili's card. "Lili: tied scores were ranked at random. Ties now share an average rank."
- **Press 3 (0:04).** On screen: David's card. "David: an update broke the build. The version is pinned."
- **Press 4 (0:04).** On screen: Brayan's card. "Brayan: a false done. A code check now rewrites it."
- **Press 5 (0:05).** On screen: Carlos's card. "Mine: a double paste returned an error. Each paste now gets its own ID. Over to Lili."

### Carlos: likely questions

- **Why Postgres and not MongoDB?** Postings, matches, applications and events are linked by foreign keys and every user table filters on `user_id`; pgvector keeps the vectors in the same query.
- **Did CI stop?** It paused when the free Actions minutes ran out on Dec 7 and runs again (every PR and push to main passed on Dec 9-10); `python scripts/dev.py test` is the same gate locally.
- **What does it cost to host?** Demo day is about USD 0.09 to 0.12 for 2 to 3 hours of EC2 plus Bedrock at list price (credits may cover it; the Billing console is the source of truth); the free test costs 0; the planned Phase 3 cloud is about USD 100 to 135 a month and is not built.
- **What did you test?** Sign-in failures and tenant isolation (#66), each feed filter and sort (#110), the application event log (#127); a repeat paste returned 500 and now does not (#72).
- **Is the Slack message real?** The Incoming Webhook is live: a real scheduled run on Dec 8 posted three digests (HTTP 200); the slide shows an example message.
- **What happens if a job board fails?** The daily job upserts by source and id, is safe to run twice, and alerts on failed sources.

---

## Hand-over order and timing check

1 Alejandro 0:25, 2 Alejandro 0:25, 3 Alejandro 0:40 (1:30) to 4 David and Brayan 5:15 (6:45) to 5 Lili 0:30 (7:15) to
6 Brayan 0:30, 7 Brayan 0:25 (8:10) to 8 Lili 0:40 (8:50) to 9 Carlos 0:45, 10 Carlos 0:25 (10:00) to 11 Lili 0:30 (10:30)
to 12 Alejandro 0:25 (11:03). The 12:00 limit leaves 57 s. If you are more than 30 s behind at slide 8, skip the second
sentence of each Safeguards press, never the three column headings (Your data, When it is unsure, What it may do).
