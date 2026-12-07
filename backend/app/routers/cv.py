"""CV privacy check: see what the AI would see of a CV before uploading it. Nothing is stored or sent to a model."""

from fastapi import APIRouter, Depends, File, UploadFile

from backend.app.auth import current_user
from backend.app.models import User
from backend.app.schemas import RedactPreviewOut
from backend.app.services import profile as svc

router = APIRouter(prefix="/v1/cv", tags=["cv"])


@router.post("/redact-preview", response_model=RedactPreviewOut)
async def redact_preview(file: UploadFile = File(...), user: User = Depends(current_user)) -> RedactPreviewOut:
    """PDF or DOCX, same checks and parser as POST /v1/profile/cv. Returns {text, counts}: the redacted text the
    model would get and how many names, emails, phones, links... were removed. Stores nothing, calls no model,
    and logs nothing about the content (only the redaction counts)."""
    _data, _ext, text = await svc.read_cv_file(file)
    return svc.redact_preview(text)
