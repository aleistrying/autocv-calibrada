# Education rules

How `ml/gates.py:gate_education` decides, row by row. Every row has a test in
`tests/unit/test_education_rules.py` (rows H9-H13: `tests/unit/test_student_status.py`) with the same id. Decision by the lead, 2026-12-06: **a required degree
above yours blocks the job** (the default, `degree_strictness="strict"`; a user can choose `"aim_high"`, rows
M1-M7), unless one of the exceptions below applies; anything we can't settle is
UNKNOWN ("ask"), never a silent FAIL.

The gate reads the posting line the extractor quoted for `education_min`. A line that names several degrees
asks for the lowest of them; dotted abbreviations count ("M.S. or Ph.D." asks for a master's, not a PhD). On the CV side, an education fact counts as "in progress" when it says
expected / in progress / ongoing / currently / candidate / present, or when its end date (`facts.end_date`, read from
the quote at upload or set on the Profile) is after today, a year-only date counting until 31 December
(feat/ml-direction-fit); and as a graduate certificate when it names a
graduate certificate, postgraduate certificate or diploma, or graduate diploma (whatever level the extractor gave
it). Since fix/ml-no-match-causes, `ai/extract.py` also stores such a fact as "diploma" when the model wrote
"master" or "phd", so the Profile never shows a master's the user doesn't hold.

## Matrix

| id | CV education | Posting says | Result | Reason the user sees (short) |
|---|---|---|---|---|
| A1 | anything | no degree | PASS | No degree requirement is specified. |
| B1-B4 | that level or higher | "X required" | PASS | Asks for X; you have it. |
| B5 | that level, any field | "X in CS or a related field" | PASS | level only; field is left to skills/domain fit (*) |
| C1-C5 | below the level, nothing else | "X required" | **FAIL** | Requires X; you have Y. |
| C6 | bachelor's + graduate certificate | PhD required | **FAIL** | two levels below |
| D1-D2 | below | "X preferred / an asset / a plus" | PASS | Prefers X; not required. |
| D3 | below the required one | "Bachelor's required; Master's preferred" | **FAIL** | the required (lowest) degree counts |
| E1-E2 | studying for X now | "X required" | UNKNOWN | you're working toward one; ask (*) |
| E3 | studying for a lower level | "X required" | **FAIL** | |
| F1 | bachelor's + graduate certificate | master's required | UNKNOWN | close to a master's for some employers; ask (*) |
| F2 | bachelor's + graduate certificate in progress | master's required | UNKNOWN | same, in progress (*) |
| F3 | graduate certificate only | bachelor's required | UNKNOWN | it may sit on a diploma or a degree (*) |
| F4 | diploma + graduate certificate | bachelor's required | UNKNOWN | one step below, same reasoning as F1 (*) |
| F5 | diploma + graduate certificate | master's required | **FAIL** | two steps below |
| F6 | bachelor's + graduate certificate | bachelor's required | PASS | |
| F7 | graduate certificate only | PhD required | **FAIL** | |
| G1 | lower degree, years met | "Master's, or Bachelor's + 3 years" | PASS | you have both |
| G2 | lower degree, < 2 years short | same | UNKNOWN | close enough to ask |
| G3 | lower degree, 2+ years short | same | **FAIL** | same tolerance as the experience gate |
| G4 | lower degree, years unknown | same | UNKNOWN | we couldn't find your years |
| G5 | the higher degree | same | PASS | |
| G6 | master's | "PhD, or Master's with publications" | UNKNOWN | we can't check publications (*) |
| G7 | bachelor's | same | **FAIL** | neither option |
| G8 | below | "X or equivalent experience" (no number) | UNKNOWN | equivalence needs confirmation (*) |
| G9-G10 | below | "X or 4 years of equivalent experience" | PASS / UNKNOWN / **FAIL** | years rule as G1-G3 |
| G11-G12 | below | "PhD, or 3+ years of applied work" | PASS / UNKNOWN / **FAIL** | years rule as G1-G3 |
| G13 | bachelor's | "MSc or PhD" (extractor said PhD) | **FAIL** | asks for the lowest: a master's |
| G14 | anything | "5+ years (or 4+ with a Master's)" | PASS | the degree only lowers the years; no degree asked |
| H1 | graduated, not studying | "currently pursuing a Bachelor's or Master's" | UNKNOWN | ask if graduates are considered (*) |
| H2 | studying at a named level | same | PASS | you are one |
| H3 | studying below every named level | "enrolled in an MS or PhD program" | **FAIL** | |
| H4 | in a graduate certificate program | "pursuing a Bachelor's or Master's" | UNKNOWN | ask if it counts (*); PASS with aim_high (row M8) |
| H4b | in a graduate certificate program | "pursuing a Master's or PhD" | UNKNOWN | ask if it counts (*) |
| H5 | graduated | "MS/PhD in progress" | UNKNOWN | as H1 (*) |
| H5b | in a graduate certificate program | "enrolled in a PhD program" | **FAIL** | |
| H6-H8 | has it / studying / neither | "X, or you are currently working towards one" | PASS / PASS / **FAIL** | students are one option |
| H9 | graduate certificate, end date after today (no "expected" in the quote) | "currently pursuing a Bachelor's or Master's" | UNKNOWN | a current student, as H4: ask if the certificate counts (aim_high: PASS, M8) |
| H10 | graduate certificate, end date in the past | same | UNKNOWN | a graduate: as H1 |
| H11 | bachelor's, end date after today | "Bachelor's required" | UNKNOWN | in progress: as E2 |
| H12 | graduate certificate ending before the gate's "now" | "currently pursuing ..." | UNKNOWN | the gate uses its own `now`, so status lapses after the end date |
| H13 | end date stored as a year only ("expected 2027" = 1 Jan 2027) | same as H4 | a student until 31 Dec 2027 | a graduation year means "some time that year" |
| I1 | not a student | "only open to students of the X program" | **FAIL** | |
| I2 | a student | same | UNKNOWN | check that your program qualifies |
| J1-J2 | below, even if studying | regulated title (RN, lawyer, P.Eng., intern/licensed architect) | **FAIL** | a legal condition for this title |
| J3 | has it | regulated title | PASS | the licence gate checks the licence |
| K1 | no education on the profile | "X required" | UNKNOWN | we don't know your education yet |
| L1 | has it | "recent graduate with X" | UNKNOWN | check your graduation date fits (*) |

### Per-user preference: `degree_strictness` (owner's decision, 2026-12-06)

The rows above are `degree_strictness="strict"`, the default ("don't show me jobs my degree doesn't match").
A user can choose `"aim_high"` instead. Only these rows change; everything else, including the G-row alternatives
(checked first) and the regulated titles (J rows), stays the same. Tests: `tests/unit/test_degree_strictness.py`.

| id | CV education | Posting says | aim_high result | Reason the user sees (short) |
|---|---|---|---|---|
| M1 | bachelor's | master's required | PASS, half education credit, Possible at most | Shown lower: you chose to see jobs above your degree. |
| M2 | bachelor's + graduate certificate | master's required | same as M1 (strict: UNKNOWN, row F1) | same |
| M3 | bachelor's | master's required, and research experience or publications (thesis, papers) | UNKNOWN | needs your answer |
| M8 | in a graduate certificate program (dated or "expected") | "currently pursuing a Bachelor's or Master's" | PASS, half education credit, Possible at most, like M1 (strict: UNKNOWN, row H4) | Shown lower: you chose to see jobs above your degree. |
| M4 | bachelor's | PhD required | **FAIL** | unchanged (C-rows) |
| M5 | diploma | master's required | **FAIL** | unchanged: two steps below |
| M6 | bachelor's | regulated title, master's required | **FAIL** | a legal condition for this title (J-rows) |
| M7 | bachelor's, years met | "Master's, or Bachelor's + 3 years" | PASS | the G-row alternative is checked first |

Why half credit and a cap rather than a new status: the job stays visible and its reasons stay honest, it sorts
under jobs whose degree you meet, and "Strong" keeps meaning "you meet what they ask for". It is a product choice
for one user's preference, not a finding: the sources below still say most employers enforce a stated degree.

(*) Judgement calls: no study we found measures how often employers interview someone in these cells, so the
choice is the lead's rule plus "unknown is never a silent no". They are the cells to revisit with
`python scripts/dev.py agree` on real ratings.

- **F1-F4, graduate certificates.** The Ontario Qualifications Framework puts the Ontario College Graduate
  Certificate at level 9 ("Post-Diploma Certificate": two semesters, entered with a diploma or a degree), below the
  bachelor's (10-11) and the master's (12). On paper it is not a master's; the lead's experience is that many
  postings treat a degree plus a graduate certificate as close, so the gate asks instead of blocking, only one
  step below.
- **E1-E2, degree in progress.** A required degree usually means finished by the start date, so it is UNKNOWN,
  not PASS.
- **H1, H5, graduates on student-only postings.** Many internships require enrolment, but we can't tell a
  graduate from a student whose CV doesn't say "expected" or give a future end date, so it asks. Since
  feat/ml-direction-fit a dated education fact (rows H9-H13) settles it; the rest of the student-status gate in
  `docs/PLAN.md` (graduation windows, terms left, co-op only) is not built.
- **H4, a graduate-certificate student on "pursuing a Bachelor's or Master's".** Owner's decision, 2026-12-07:
  under the default `strict` it asks (the line names degree programs, and a certificate is not one on paper);
  with `aim_high` it passes shown lower, like M1 (row M8: half education credit, Possible at most), because a postgraduate certificate is entered after a diploma or a degree and
  the line mostly screens for being a student. "Master's or PhD" only (H4b) asks under both, and PhD only (H5b)
  fails under both. Tests: `tests/unit/test_student_status.py`.
- **G-rows.** Years use the experience gate's tolerance: short by 2+ years is a FAIL, closer asks.
  "Bachelor's + 5 years or Master's + 3 years" uses the first number on the line.

## Why a required degree blocks

| Source (checked 2026-12-06) | What it supports |
|---|---|
| Burning Glass Institute + HBS, "Skills-Based Hiring: The Long Road from Pronouncements to Practice", Feb 2024: [report page](https://burningglassinstitute.org/research/skills-based-hiring-2024), [MIT summary](https://gof.mit.edu/when-firms-drop-college-degree-requirements-does-hiring-change-a-new-study-gives-stark-answers) | Firms that dropped degree requirements barely changed who they hired: fewer than 1 in 700 hires in 2023, about 45% of firms changed the posting "in name only", only 37% hired meaningfully more non-degree workers. A stated degree is usually still enforced. |
| HBS + Accenture, "Hidden Workers: Untapped Talent" (2021), via [HBS Working Knowledge, Nov 2021](https://www.library.hbs.edu/working-knowledge/how-to-tap-the-talent-automated-hr-platforms-miss) | Over 90% of employers with a recruiting management system use it for the first filter or ranking; negative filters such as "exclude candidates without college degrees" are common. A missing degree is often screened out before a person reads the CV. |
| Burning Glass, "Moving the Goalposts" (2014), via [Inside Higher Ed](https://www.insidehighered.com/news/2014/09/09/demand-degrees-grows-many-fields-havent-required-them) | Degrees are often used as a screen beyond what the job needs (65% of executive-assistant postings asked for a bachelor's; 19% of people in the job had one). Inflated or not, the screen is applied. |
| University of Arizona HR, [Minimum and Preferred Qualifications](https://hr.arizona.edu/sites/default/files/Best%20Practices%20-%20Minimum%20and%20Preferred%20Qualifications%20and%20KSAs.pdf) | "Minimum qualifications are those an applicant must possess to be considered"; preferred ones "are not required". Why D1-D2 PASS. |
| [Ontario Qualifications Framework](https://www.ontario.ca/page/ontario-qualifications-framework) | Graduate Certificate = level 9 (after a diploma or degree); bachelor's 10-11, master's 12, doctoral 13. Why F-rows ask instead of PASS. |
| [CICIC, regulated occupations](https://www.cicic.ca/928/find_out_if_your_occupation_is_regulated_or_not.canada) | About 20% of jobs in Canada are regulated and need a licence to practise or a certificate of qualification. Why J-rows FAIL whatever the exceptions. |

No source measured callbacks for applicants who lack the degree but hold a close credential or the stated
alternative, so the exceptions (E, F, G8, H1, H4, H5, L1) are judgement calls, not findings.

The UI side (degree-blocked jobs hidden by default, one filter to show them with a red badge) is in
`docs/PLAN.md`.
