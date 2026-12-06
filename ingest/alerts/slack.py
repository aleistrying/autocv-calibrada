"""Daily Slack digest and ingest failure alert. Without SLACK_WEBHOOK_URL messages are logged instead of posted."""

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


def format_failure_alert(runs: list) -> str | None:
    """One message listing the sources whose fetch failed, or None when every run is ok."""
    failed = [r for r in runs if r.status == "failed"]
    if not failed:
        return None
    lines = [f"AutoCV Calibrada ingest: {len(failed)} of {len(runs)} sources failed. Their postings are kept "
             "(a failed fetch never counts as a miss)."]
    lines += [f"• {r.source}: {(r.error or 'unknown error')[:200]}" for r in failed]
    return "\n".join(lines)


def send_failure_alert(runs: list) -> dict | None:
    """Posts the failure alert if any run failed; returns the send result, or None if nothing failed."""
    text = format_failure_alert(runs)
    return send(text) if text else None


def send_daily_digests(session, since=None, top: int = 5) -> list[dict]:
    """One digest per user with their best feed items. With `since`, only postings first seen at or after it
    (the new ones from this run), so a second run on the same day does not repeat yesterday's jobs."""
    from sqlalchemy import select

    from backend.app.models import Posting, User
    from backend.app.services.jobs import get_feed

    new_ids = None
    if since is not None:
        new_ids = set(session.scalars(select(Posting.id).where(Posting.first_seen >= since)))
    results = []
    for user in session.scalars(select(User)):
        feed = get_feed(session, user, limit=top if new_ids is None else 100)
        chosen = [it for it in feed.items if new_ids is None or it.posting.id in new_ids][:top]
        items = [{"title": it.posting.title, "company": it.posting.company, "city": it.posting.city,
                  "work_mode": it.posting.work_mode, "fit_label": it.match.fit_label,
                  "reason": it.match.reasons[0].text if it.match.reasons else ""} for it in chosen]
        results.append(send(format_digest(user.display_name, items, feed.checked_count)))
    return results
