"""Ingest contracts (owner: Alejandro). See docs/CONTRACTS.md §4."""

from collections.abc import Iterable
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field, field_validator

USER_AGENT = "autocv-calibrada-student-project"
REQUEST_TIMEOUT_S = 10
MIN_SECONDS_BETWEEN_REQUESTS = 1.0
MISSES_BEFORE_GONE = 2  # successful fetches on different days


class RawPosting(BaseModel):
    """One posting exactly as a source returned it (plus the original payload in `raw`)."""

    source: str
    source_id: str
    url: str | None = None
    title: str
    company: str
    location_text: str | None = None
    description_html: str | None = None
    published_at: datetime | None = None
    raw: dict = Field(default_factory=dict)


class SourceAdapter(Protocol):
    """Every source (fixture, greenhouse, lever, ...) implements this."""

    name: str

    def fetch(self) -> Iterable[RawPosting]: ...

    def health(self) -> dict: ...


class Requirements(BaseModel):
    """Structured requirements of a posting, filled by `ai.extract.extract_requirements`."""

    must_skills: list[str] = []
    nice_skills: list[str] = []
    education_min: Literal["none", "diploma", "bachelor", "master", "phd"] | None = None
    education_equivalent_experience: bool | None = None
    years_experience_min: float | None = None
    languages_required: list[str] = []
    languages_preferred: list[str] = []
    licences_required: list[str] = []
    work_authorization_text: str | None = None
    domain: list[str] = []
    evidence: dict[str, str] = {}  # field -> quote from the posting

    @field_validator("education_min", mode="before")
    @classmethod
    def _education_variants(cls, value):
        """Nova writes "Bachelor's degree", "high school", "N/A"... Map variants to the enum; unrecognised
        text becomes None (unknown), so one odd value no longer throws away the whole extraction."""
        if not isinstance(value, str):
            return value
        v = value.strip().lower()
        for words, level in ((("phd", "ph.d", "doctor"), "phd"), (("master", "msc", "mba"), "master"),
                             (("bachelor", "undergrad", "b.sc", "bsc", "b.a", "b.s"), "bachelor"),
                             (("diploma", "associate", "college", "certificate"), "diploma"),
                             (("high school", "secondary", "ged"), "none")):
            if any(w in v for w in words):
                return level
        return "none" if v == "none" else None

    @field_validator("evidence", mode="before")
    @classmethod
    def _evidence_quotes(cls, value):
        """A quote is one string: a list of quotes is joined, a number is written out, an empty value dropped."""
        if not isinstance(value, dict):
            return value
        out = {}
        for key, quote in value.items():
            if isinstance(quote, (list, tuple)):
                quote = "; ".join(str(q) for q in quote if q is not None and str(q).strip())
            elif isinstance(quote, (int, float)) and not isinstance(quote, bool):
                quote = str(quote)
            if quote is not None and quote != "":
                out[key] = quote
        return out


class NormalizedPosting(BaseModel):
    """What `ingest.normalize.normalize` produces; maps 1:1 onto the `postings` table."""

    source: str
    source_id: str
    url: str | None = None
    title: str
    company: str
    location_text: str | None = None
    city: str | None = None
    province: str | None = None
    country: str | None = None
    work_mode: Literal["onsite", "hybrid", "remote", "unknown"] = "unknown"
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_unit: Literal["hour", "year", "unknown"] = "unknown"
    description: str = ""
    published_at: datetime | None = None
    deadline: datetime | None = None
    status: Literal["active", "gone"] = "active"
    content_hash: str = ""
    requirements: Requirements | None = None  # only when the source already has them (fixtures)


class IngestCounts(BaseModel):
    fetched: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicates: int = 0
    gone: int = 0
    skipped_non_canada: int = 0
    errors: int = 0  # postings not stored in this run (permanent errors + failed retries)
    retried: int = 0  # postings that hit a timeout or transient error and were retried once at the end
    recovered: int = 0  # retried and stored
    retry_failed: int = 0  # retried and failed again (also counted in errors)
    skipped_off_query: int = 0  # fetched but matching no user's query, not stored (INGEST_QUERY_FILTER only)
