"""Check a job: score a pasted description, link or file privately for the caller, and correct its labels."""

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from backend.app.auth import current_user
from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.models import User
from backend.app.ratelimit import llm_quota_for
from backend.app.schemas import AnalyzeIn, AnalyzeLabelsIn, AnalyzeOut, AnalyzeSourceOut, PostingDetailOut
from backend.app.services.intake import Fetcher, get_fetcher, intake, relabel_private
from backend.app.services.jobs import analyze_private

router = APIRouter(prefix="/v1", tags=["analyze"])


@router.post("/analyze", response_model=AnalyzeOut, status_code=201)
def analyze(body: AnalyzeIn, user: User = Depends(llm_quota_for("analyze")), session: Session = Depends(get_session)):
    """Private score for a pasted job description. Stored with scope=private: only this user can see it."""
    posting, match = analyze_private(session, user, body.text, body.title, body.company)
    return AnalyzeOut(posting=PostingDetailOut.model_validate(posting), match=match)


def _check_source(session: Session, user: User, text, url, data, filename, fetcher: Fetcher):
    """The blocking part of analyze_source (page fetch, LLM, embeddings), run in the threadpool with the request's
    own session, which only this one thread touches while the coroutine awaits it."""
    got = intake(text, url, data, filename, fetcher)
    posting, match = analyze_private(session, user, got.text, got.title, got.company)
    if got.url:
        posting.url = got.url[:2000]  # the page it came from, shown as the job's link
        session.commit()
    return got, posting, match


@router.post("/analyze/source", response_model=AnalyzeSourceOut, status_code=201)
async def analyze_source(
    text: str | None = Form(default=None),
    url: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    # Same per-user and global LLM limits as POST /v1/analyze: every check runs job_extract.
    user: User = Depends(llm_quota_for("analyze")),
    session: Session = Depends(get_session),
    fetcher: Fetcher = Depends(get_fetcher),
):
    """One smart input for Check a job: pasted text or Markdown, a link, or a file (PDF, DOCX, TXT, MD, HTML).

    Multipart form with exactly one of `text`, `url` or `file`. services/intake.py turns it into posting text
    and guesses the title and company; then it goes through the same analyze_private path as POST /v1/analyze,
    so the result is scope=private and owned by the caller. The old JSON endpoint above is unchanged.
    """
    data = None
    if file is not None:
        # Read one byte past the limit so an oversized file is refused without reading all of it.
        data = await file.read(get_settings().MAX_UPLOAD_BYTES + 1)
    filename = file.filename if file is not None else None
    got, posting, match = await run_in_threadpool(_check_source, session, user, text, url, data, filename, fetcher)
    return AnalyzeSourceOut(posting=PostingDetailOut.model_validate(posting), match=match, source_kind=got.kind,
                            truncated=got.truncated, chars=len(got.text))


@router.patch("/analyze/{posting_id}", response_model=AnalyzeOut)
def relabel(posting_id: int, body: AnalyzeLabelsIn, user: User = Depends(current_user),
            session: Session = Depends(get_session)):
    """Correct the title/company of one of your own checked jobs; the job is rescored.

    Not under the LLM limits on purpose: rescoring runs the gates and scorers only (ml/, embeddings), with
    no LLM call, so fixing a title must not use up the user's AI requests."""
    posting, match = relabel_private(session, user, posting_id, body.title, body.company)
    return AnalyzeOut(posting=PostingDetailOut.model_validate(posting), match=match)
