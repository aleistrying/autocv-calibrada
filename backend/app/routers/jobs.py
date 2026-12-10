"""Radar feed, job detail and skill gaps. Postings are filtered to what the user may see (public + own private)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth import current_user
from backend.app.db import get_session
from backend.app.models import User
from backend.app.schemas import FeedOut, JobDetailOut, PostingDetailOut, RankingStatusOut, SkillGapItem, SkillGapsOut
from backend.app.services import jobs as svc
from backend.app.services import ranking
from backend.app.services.applications import find_application, to_out
from ml.gaps import skill_gaps

router = APIRouter(prefix="/v1", tags=["jobs"])


@router.get("/jobs/feed", response_model=FeedOut)
def feed(posted_within_days: int | None = Query(None, ge=1, le=365), city: str | None = None,
         work_mode: Literal["onsite", "hybrid", "remote"] | None = None,
         education: Literal["none", "diploma", "bachelor", "master", "phd"] | None = None,
         sort: Literal["fit", "date", "salary"] = "fit", include_blocked: bool = False,
         user: User = Depends(current_user), session: Session = Depends(get_session)) -> FeedOut:
    """Capped and never padded with weak jobs. FAIL-gated jobs only with include_blocked=true."""
    return ranking.feed(session, user, posted_within_days, city, work_mode, education, sort, include_blocked)


@router.get("/jobs/ranking-status", response_model=RankingStatusOut)
def ranking_status(user: User = Depends(current_user), session: Session = Depends(get_session)) -> RankingStatusOut:
    """Whether the background ranking is still running and how it is going, in words only (never a number)."""
    return RankingStatusOut(**ranking.status(session, user))


@router.get("/jobs/{posting_id}", response_model=JobDetailOut)
def job_detail(posting_id: int, user: User = Depends(current_user),
               session: Session = Depends(get_session)) -> JobDetailOut:
    """One job with the caller's match and application. 404 for a job the caller may not see."""
    posting = svc.get_visible_posting(session, user, posting_id)
    match = svc.match_for(session, user, posting)
    app = find_application(session, user, posting.id)
    session.commit()
    return JobDetailOut(posting=PostingDetailOut.model_validate(posting), match=match,
                        application=to_out(session, app) if app else None)


@router.get("/skills/gaps", response_model=SkillGapsOut)
def gaps(posting_ids: str | None = Query(None, description="Comma-separated; default = saved/applied jobs"),
         user: User = Depends(current_user), session: Session = Depends(get_session)) -> SkillGapsOut:
    """Skills the given (or tracked) jobs ask for that the user's profile lacks."""
    if posting_ids:
        # isascii: "²" and "٣" pass isdigit() but int() refuses the first
        ids = [int(x) for x in posting_ids.split(",") if x.strip().isascii() and x.strip().isdigit()]
    else:
        ids = svc.saved_posting_ids(session, user)
    postings = [svc.posting_view(svc.get_visible_posting(session, user, i)) for i in ids]
    items = skill_gaps(svc.profile_view(session, user), postings)
    session.commit()
    return SkillGapsOut(items=[SkillGapItem(**i) for i in items], posting_ids=ids)
