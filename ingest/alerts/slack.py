"""Daily Slack digest and ingest failure alert. Without SLACK_WEBHOOK_URL nothing is posted: the logs get the
message's size only (a digest names the user)."""

from __future__ import annotations

import time
from datetime import date

import httpx

from backend.app.config import get_settings
from backend.app.observability import log_event, log_http

LABEL_ICON = {"strong": "[Strong]", "possible": "[Possible]"}


def to_line(user_name: str, email: str | None, is_demo: bool, today: date | None = None) -> str:
    """Who the digest is for: "To: Ana · ana.demo@example.com · 2026-12-09". The email is shown for demo accounts
    only; a real user's address never goes into a shared channel, just the display name."""
    who = f"{user_name} \u00b7 {email}" if is_demo and email else user_name
    return f"To: {who} \u00b7 {(today or date.today()).isoformat()}"


def format_digest(user_name: str, items: list[dict], checked_count: int, to: str | None = None) -> str:
    """Plain-text digest. items: {title, company, city, work_mode, fit_label, reason}. `to` is the To: line."""
    head = f"AutoCV Calibrada for {user_name}"
    extra = [to] if to else []
    if not items:
        return "\n".join([f"{head}: no strong matches today. We checked {checked_count} jobs.", *extra])
    lines = [f"{head}: {len(items)} matches from {checked_count} jobs checked.", *extra]
    for i in items:
        place = "Remote" if i.get("work_mode") == "remote" else (i.get("city") or "Unknown city")
        lines.append(f"• {LABEL_ICON.get(i['fit_label'], '')} {i['title']} at {i['company']} ({place}): {i['reason']}")
    lines.append("Fit is not a hiring probability.")
    return "\n".join(lines)


LABEL_STYLE = {  # colour bar + chip per label; the word is always there, colour is never the only signal
    "strong": ("#2E7D32", ":large_green_circle: *Strong*"),
    "possible": ("#E8A33D", ":large_yellow_circle: *Possible*"),
}
MODE_ICON = {"remote": ":house:", "hybrid": ":arrows_counterclockwise:", "onsite": ":office:"}


BAR_CELL = {"strong": ":large_green_square:", "possible": ":large_yellow_square:"}


def fit_bar(fit: float, label: str = "strong", cells: int = 5) -> str:
    """A 5-square bar for a 0..1 fit in the label's colour (green strong, yellow possible): 0.8 -> 4 filled.
    Emoji squares, because Slack paints inline code red, and red reads as "bad" on a good fit."""
    filled = max(0, min(cells, round(fit * cells)))
    return BAR_CELL.get(label, ":black_large_square:") * filled + ":white_large_square:" * (cells - filled)


def _job_attachment(item: dict) -> dict:
    """One job as a coloured Slack attachment: title link, label chip, place, fit bar, reason, missing skills."""
    colour, chip = LABEL_STYLE.get(item["fit_label"], ("#8A8F98", item["fit_label"].title()))
    title = f"<{item['url']}|{item['title']}>" if item.get("url") else item["title"]
    mode = item.get("work_mode") or ""
    place = "Remote" if mode == "remote" else (item.get("city") or "Unknown city")
    facts = f"{chip}   :round_pushpin: {place}   {MODE_ICON.get(mode, '')} {mode.title()}".rstrip()
    lines = [f"*{title}*\n{item['company']}", facts]
    if item.get("fit") is not None:
        lines.append(f"{fit_bar(item['fit'], item['fit_label'])}  fit {round(item['fit'] * 100)}%")
    if item.get("reason"):
        lines.append(f":white_check_mark: {item['reason']}")
    if item.get("missing"):
        lines.append(f":warning: Missing: {', '.join(item['missing'][:3])}")
    section = {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}}
    if item.get("url"):
        section["accessory"] = {"type": "button", "text": {"type": "plain_text", "text": "Open job"},
                                "url": item["url"]}
    return {"color": colour, "blocks": [section]}


def digest_payload(user_name: str, items: list[dict], checked_count: int, email: str | None = None,
                   is_demo: bool = False, today: date | None = None) -> dict:
    """Block Kit version of the digest, addressed to one user: header "Daily digest for <name>", a "To:" context
    line, a one-line summary with the count, one coloured card per job.
    `text` stays the plain digest, used for notifications and by Slack clients that do not show blocks."""
    to = to_line(user_name, email, is_demo, today)
    text = format_digest(user_name, items, checked_count, to)
    head = f"Daily digest for {user_name}"
    header = {"type": "header", "text": {"type": "plain_text", "text": head, "emoji": True}}
    to_block = {"type": "context", "elements": [{"type": "mrkdwn", "text": to}]}
    if not items:
        summary = (f"No strong matches today. We checked {checked_count} jobs. None passed every gate with a "
                   "good fit, and we never pad.")
        return {"text": text, "blocks": [header, to_block,
                                         {"type": "context", "elements": [{"type": "mrkdwn", "text": summary}]}]}
    strong = sum(i["fit_label"] == "strong" for i in items)
    noun = "job" if len(items) == 1 else "jobs"
    summary = (f":dart: *{len(items)} {noun} worth a look*  \u00b7  Checked *{checked_count}* jobs  \u00b7  "
               f":large_green_circle: {strong} strong  \u00b7  :large_yellow_circle: {len(items) - strong} possible")
    footer = {"type": "context", "elements": [{"type": "mrkdwn",
                                               "text": "Fit is not a hiring probability \u00b7 AutoCV Calibrada"}]}
    attachments = [_job_attachment(i) for i in items]
    attachments[-1]["blocks"].append(footer)
    return {"text": text,
            "blocks": [header, to_block,
                       {"type": "section", "text": {"type": "mrkdwn", "text": summary}}],
            "attachments": attachments}


def send(text: str, payload: dict | None = None) -> dict:
    """Posts `payload` (Block Kit) when given, else plain `text`. Without a webhook the text is logged."""
    url = get_settings().SLACK_WEBHOOK_URL
    if not url:
        # Sizes only: a digest names the user and their matches, and the logs are not the place for either.
        log_event("slack.not_configured", text_chars=len(text), text_lines=text.count("\n") + 1)
        return {"sent": False, "logged": True}
    start = time.perf_counter()
    try:
        r = httpx.post(url, json=payload or {"text": text}, timeout=10)
        log_http("slack", "hooks.slack.com", r.status_code, (time.perf_counter() - start) * 1000)
        return {"sent": r.status_code == 200, "status": r.status_code}
    except httpx.HTTPError as e:
        # Type only: the error text can contain the webhook URL, which is a secret.
        log_http("slack", "hooks.slack.com", None, (time.perf_counter() - start) * 1000, e)
        return {"sent": False, "error": type(e).__name__}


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


def build_user_digest(session, user, new_ids: set | None = None, top: int = 5) -> dict:
    """The Block Kit digest for ONE user: their best feed items (only `new_ids` when given), addressed to them."""
    from backend.app.services.jobs import get_feed

    feed = get_feed(session, user, limit=top if new_ids is None else 100)
    chosen = [it for it in feed.items if new_ids is None or it.posting.id in new_ids][:top]
    items = [{"title": it.posting.title, "company": it.posting.company, "city": it.posting.city,
              "work_mode": it.posting.work_mode, "fit_label": it.match.fit_label, "fit": it.match.fit,
              "url": it.posting.url, "missing": it.match.missing_skills,
              "reason": it.match.reasons[0].text if it.match.reasons else ""} for it in chosen]
    return digest_payload(user.display_name, items, feed.checked_count, email=user.email, is_demo=user.is_demo)


def send_daily_digests(session, since=None, top: int = 5) -> list[dict]:
    """One digest per admin user (ADMIN_EMAILS) with their best feed items. With `since`, only postings first seen
    at or after it (the new ones from this run), so a second run on the same day does not repeat yesterday's jobs."""
    from sqlalchemy import select

    from backend.app.models import Posting, User

    new_ids = None
    if since is not None:
        new_ids = set(session.scalars(select(Posting.id).where(Posting.first_seen >= since)))
    # The webhook is one shared channel: only operators (ADMIN_EMAILS) get a digest there. Everyone else is
    # skipped, because a digest carries a user's name and matches and must not reach people who are not that user.
    admins = get_settings().admin_emails
    results = []
    skipped = 0
    for user in session.scalars(select(User)):
        if user.email.lower() not in admins:
            skipped += 1
            continue
        payload = build_user_digest(session, user, new_ids, top)
        results.append(send(payload["text"], payload=payload))
    if skipped:
        log_event("slack.digest_skipped", users_count=skipped)  # a count only, never who
    return results
