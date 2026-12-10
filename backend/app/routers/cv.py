"""CV privacy check: see what the AI would see of a CV before uploading it. Nothing is stored or sent to a model."""

from fastapi import APIRouter, Depends, File, UploadFile

from backend.app.auth import current_user
from backend.app.models import User
from backend.app.ratelimit import llm_quota_for
from backend.app.schemas import RedactPreviewOut
from backend.app.services import profile as svc

router = APIRouter(prefix="/v1/cv", tags=["cv"])


@router.get("/redact-preview")
def redact_preview_available(user: User = Depends(current_user)) -> dict[str, bool]:
    """Capability flag: {"available": true}. The Profile page asks this once per session to decide whether to show
    "See what the AI sees", so loading Profile never sends a request that fails (the old probe, an empty POST, got a
    422 every time)."""
    return {"available": True}


@router.post("/redact-preview", response_model=RedactPreviewOut)
async def redact_preview(file: UploadFile = File(...),
                         user: User = Depends(llm_quota_for("preview"))) -> RedactPreviewOut:
    """PDF or DOCX, same checks and parser as POST /v1/profile/cv. Returns {text, counts}: the redacted text the
    model would get and how many names, emails, phones, links... were removed. Stores nothing and logs nothing
    about the content (only the redaction counts). Calls a model only when REDACT_SECOND_PASS=llm, and then it
    counts against the AI limits."""
    _data, _ext, text = await svc.read_cv_file(file)
    return svc.redact_preview(text)
