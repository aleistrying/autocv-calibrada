"""Matching contracts (owner: Lili). See docs/CONTRACTS.md §4."""

from datetime import date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from ingest.contracts import Requirements

GateStatus = Literal["PASS", "FAIL", "UNKNOWN"]
GATE_NAMES = ("location", "work_mode", "education", "licence", "language", "authorization",
              "posted_window", "status", "experience")
OPTIONAL_GATE_NAMES = ("term",)  # present only on the postings they apply to (co-op / internship term and program)


class Gate(BaseModel):
    name: Literal["location", "work_mode", "education", "licence", "language", "authorization",
                  "posted_window", "status", "experience", "term"]
    status: GateStatus
    reason: str
    posting_quote: str | None = None


ReasonKind = Literal["ok", "lower", "open", "blocked"]


class Reason(BaseModel):
    text: str  # plain words, <= 90 chars
    source: Literal["cv", "posting", "preference"]
    quote: str | None = None
    # What the reason means for the user, set by the matcher (ml/score.py build_reasons): "ok" it fits, "lower" it
    # passes but ranks the job lower (a soft preference missed, a degree stretch, the direction cap), "open" a
    # requirement we couldn't decide, "blocked" a requirement that failed. None on rows stored before it existed.
    kind: ReasonKind | None = None


class Explanation(BaseModel):
    feature: str
    contribution: float
    plain: str


class ScorerOutput(BaseModel):
    name: str
    value: float  # higher = better fit; every built-in scorer returns 0..1


class MatchResult(BaseModel):
    posting_id: int
    eligibility: GateStatus  # FAIL if any gate FAILs, else UNKNOWN if any UNKNOWN, else PASS
    gates: list[Gate]
    fit: float  # 0..1 from the ACTIVE scorer
    fit_label: Literal["strong", "possible", "weak"]
    active_scorer: str
    scorers: list[ScorerOutput]
    coverage: float  # share of category weight that was known
    reasons: list[Reason]  # exactly 3 when available
    missing_skills: list[str]
    # False when the posting has no hard skill to check (extraction found none): the feed ranks it after jobs
    # with evidence and Today's 3 skips it. Defaults to True so stored older matches still load.
    skill_evidence: bool = True
    # True when all the user's targets are intern / co-op level and the title names a higher level: ranks after.
    above_target_level: bool = False
    explanations: list[Explanation]  # top 3
    scorer_version: str


class FactView(BaseModel):
    """A confirmed, unexpired fact as the matcher sees it."""

    id: int
    kind: str
    value: str
    level: int | None = None
    years: float | None = None
    evidence_quote: str | None = None
    valid_until: date | None = None
    end_date: date | None = None  # education: the (expected) graduation date; after today = a current student
    embedding: list[float] | None = None


class ProfileView(BaseModel):
    """Confirmed, unexpired facts + preferences + fact embeddings."""

    user_id: int
    facts: list[FactView] = []
    target_titles: list[str] = []
    locations: list[str] = []
    work_modes: list[str] = []
    min_salary_cad: int | None = None
    education_level: str | None = None
    hard_constraints: list[str] = []
    posted_within_days: int = 30
    # "strict": a required degree above yours blocks the job. "aim_high": a master's asked of a bachelor's holder
    # is shown lower (Possible at most) instead of blocked; see docs/EDUCATION_RULES.md, rows M1-M6.
    degree_strictness: Literal["strict", "aim_high"] = "strict"
    # Onboarding's "what should rank first?" (skills / mix / direction); None means "skills". Only used when the
    # user has target titles: see ml/direction.py.
    fit_focus: Literal["skills", "mix", "direction"] | None = None
    # Relocation: True with an empty relocate_to = "anywhere in Canada" (other cities pass, lower in the list);
    # relocate_to lists "City, PR", province codes ("AB") or "Canada" where a job passes like one of `locations`.
    open_to_relocate: bool = False
    relocate_to: list[str] = []
    # Co-op / internship fit (ml/gates.py gate_term). All optional; empty / None means "unknown" and is flagged as an
    # open question, never as a penalty: terms the user can start ("Summer 2027"), the work-term length in months
    # they can do, whether they go back to studies after it, and their current program of study.
    available_terms: list[str] = []
    available_months: int | None = None
    returning_to_studies: bool | None = None
    program: str | None = None

    def facts_of(self, kind: str) -> list[FactView]:
        return [f for f in self.facts if f.kind == kind]


class PostingView(BaseModel):
    """Posting fields + Requirements + chunk embeddings."""

    id: int
    title: str
    company: str
    description: str = ""
    city: str | None = None
    province: str | None = None
    country: str | None = None
    location_text: str | None = None
    work_mode: str = "unknown"
    salary_min: float | None = None
    salary_max: float | None = None
    salary_unit: str = "unknown"
    salary_currency: str | None = None
    published_at: datetime | None = None
    deadline: datetime | None = None
    status: str = "active"
    requirements: Requirements = Field(default_factory=Requirements)
    chunk_embeddings: list[list[float]] = []
    profession: str | None = None  # only known for fixtures; used by evaluation breakdowns


class Scorer(Protocol):
    name: str

    def score(self, profile: ProfileView, posting: PostingView) -> float: ...
