"""POST /demo/reset for the presentation deck. Off unless DEMO_RESET=true (a demo server only); when off it answers
404, which the deck reads as "no reset here" and runs on the data as it is."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.db import get_session
from backend.app.services.demo_reset import reset_demo_personas

router = APIRouter(tags=["demo"])


@router.post("/demo/reset")
def demo_reset(session: Session = Depends(get_session)):
    """Reset Ana and Ben (only the shared demo personas) to their seeded state."""
    if not (get_settings().DEMO_RESET and get_settings().DEMO_LOGIN):
        return JSONResponse({"ok": False, "code": "demo_reset_unavailable",
                             "message": "This server does not reset the demo data."}, status_code=404)
    return reset_demo_personas(session)
