"""Daily Slack digest. Without SLACK_WEBHOOK_URL the message is logged instead of posted."""

from __future__ import annotations

import logging

import httpx

from backend.app.config import get_settings

log = logging.getLogger("calibrada.slack")
LABEL_ICON = {"strong": "[Strong]", "possible": "[Possible]"}


def format_digest(user_name: str, items: list[dict], checked_count: int) -> str:
    """Plain-text digest. items: {title, company, city, work_mode, fit_label, reason}."""
    if not items:
        return f"AutoCV Calibrada for {user_name}: no strong matches today. We checked {checked_count} jobs."
    lines = [f"AutoCV Calibrada for {user_name}: {len(items)} matches from {checked_count} jobs checked."]
    for i in items:
        place = "Remote" if i.get("work_mode") == "remote" else (i.get("city") or "Unknown city")
        lines.append(f"• {LABEL_ICON.get(i['fit_label'], '')} {i['title']} at {i['company']} ({place}): {i['reason']}")
    lines.append("Fit is not a hiring probability.")
    return "\n".join(lines)


def send(text: str) -> dict:
    url = get_settings().SLACK_WEBHOOK_URL
    if not url:
        log.info("slack digest (no webhook configured):\n%s", text)
        return {"sent": False, "logged": True}
    try:
        r = httpx.post(url, json={"text": text}, timeout=10)
        return {"sent": r.status_code == 200, "status": r.status_code}
    except httpx.HTTPError as e:
        log.warning("slack post failed: %s", e)
        return {"sent": False, "error": str(e)[:200]}


def send_daily_digests(session) -> list[dict]:
    """One digest per user with their current feed (top 5)."""
    from sqlalchemy import select

    from backend.app.models import User
    from backend.app.services.jobs import get_feed

    results = []
    for user in session.scalars(select(User)):
        feed = get_feed(session, user, limit=5)
        items = [{"title": it.posting.title, "company": it.posting.company, "city": it.posting.city,
                  "work_mode": it.posting.work_mode, "fit_label": it.match.fit_label,
                  "reason": it.match.reasons[0].text if it.match.reasons else ""} for it in feed.items]
        results.append(send(format_digest(user.display_name, items, feed.checked_count)))
    return results
