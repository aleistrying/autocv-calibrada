"""Agent tools. Each takes (session, user, **args) and returns a JSON-able dict plus Sources.

The API injects the user; a tool never accepts a user id from the model. The only write tool,
update_application, returns a `proposed_action` and changes nothing.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.contracts import Source
from backend.app.models import Application, Posting, User
from backend.app.observability import log_exception
from backend.app.services import jobs as job_service

STOPWORDS = {"the", "a", "an", "for", "at", "in", "of", "job", "jobs", "role", "why", "is", "am", "i", "me", "my",
             "good", "fit", "match", "explain", "how", "well", "this", "that", "to", "as", "with", "and", "do"}


@dataclass
class ToolResult:
    data: dict
    sources: list[Source] = field(default_factory=list)
    proposed_action: dict | None = None


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in STOPWORDS and len(w) > 1}


def resolve_posting(session: Session, user: User, query: str) -> Posting | None:
    """Find the job the user means: "#12" / "job 12", else best title+company word overlap (visible jobs only)."""
    m = re.search(r"(?:#|\bjob\s+|\bid\s+)(\d+)\b", query.lower())
    if m:
        try:
            return job_service.get_visible_posting(session, user, int(m.group(1)))
        except Exception:  # noqa: BLE001
            return None
    want = _words(query)
    best, best_score = None, 0
    for p in session.scalars(job_service.visible_postings(session, user)):
        score = len(want & _words(f"{p.title} {p.company}"))
        if score > best_score:
            best, best_score = p, score
    return best if best_score >= 1 else None


# "my top job", "my best match", "the first job": the job at the top of the user's feed.
TOP_JOB = re.compile(r"\b(top|best|first|highest[- ]ranked)\s+(job|match|role|result)\b", re.I)


def names_posting(text: str, posting: Posting) -> bool:
    """True when the text names this job: its id ("#12", "job 12") or a word of its title or company."""
    m = re.search(r"(?:#|\bjob\s+|\bid\s+)(\d+)\b", text.lower())
    if m and int(m.group(1)) == posting.id:
        return True
    return bool(_words(text) & _words(f"{posting.title} {posting.company}"))


def search_jobs(session: Session, user: User, query: str = "", city: str | None = None,
                work_mode: str | None = None, limit: int | None = None) -> ToolResult:
    """The user's matched jobs: the Radar's list with the same city / work mode filter (a city filter keeps remote
    jobs, as the Radar does), at most 10. Without `limit` it is the Radar's own length (the user's feed cap)."""
    mode = work_mode if work_mode in ("onsite", "hybrid", "remote") else None
    feed = job_service.get_feed(session, user, city=city or None, work_mode=mode,
                                limit=min(int(limit), 10) if limit else None)
    feed.items = feed.items[:10]
    items = [{"posting_id": it.posting.id, "title": it.posting.title, "company": it.posting.company,
              "city": it.posting.city, "work_mode": it.posting.work_mode, "fit": it.match.fit,
              "fit_label": it.match.fit_label, "eligibility": it.match.eligibility} for it in feed.items]
    sources = [Source(kind="posting", id=it.posting.id, title=f"{it.posting.title} - {it.posting.company}",
                      quote=it.match.reasons[0].text if it.match.reasons else it.posting.title) for it in feed.items]
    data = {"items": items, "checked_count": feed.checked_count}
    if city:
        data["city"] = city
    return ToolResult(data, sources)


def explain_match(session: Session, user: User, posting_query: str = "", posting_id: int | None = None) -> ToolResult:
    """Gates, reasons and missing skills for one job. "my top job" (TOP_JOB) is the first job of the feed."""
    posting = (job_service.get_visible_posting(session, user, int(posting_id)) if posting_id
               else resolve_posting(session, user, posting_query))
    top = False
    if posting is None and TOP_JOB.search(posting_query or ""):
        feed = job_service.get_feed(session, user, limit=1).items
        if feed:
            posting, top = job_service.get_visible_posting(session, user, feed[0].posting.id), True
    if posting is None:
        return ToolResult({"posting_id": None})
    r = job_service.match_for(session, user, posting)
    data = {"posting_id": posting.id, "title": posting.title, "company": posting.company, "fit": r.fit,
            "fit_label": r.fit_label, "eligibility": r.eligibility,
            "reasons": [x.model_dump() for x in r.reasons], "missing_skills": r.missing_skills,
            "gates": [g.model_dump() for g in r.gates if g.status != "PASS"]}
    if top:
        data["top_of_feed"] = True
    # The source is the posting, so its quote is a posting line: a skills reason may quote the CV instead.
    quote = next((x.quote for x in r.reasons if x.quote and x.source != "cv"), None) or posting.title
    return ToolResult(data, [Source(kind="posting", id=posting.id, title=f"{posting.title} - {posting.company}",
                                    quote=quote)])


def search_postings(session: Session, user: User, query: str = "", k: int = 3) -> ToolResult:
    """RAG over posting text the user may see (public + their private analyses)."""
    from ai.rag import best_sentence, min_score, vector_search

    hits = [h for h in vector_search(session, user.id, query, k=int(k or 3)) if h.score >= min_score()]
    rows = [{"posting_id": h.posting_id, "title": h.title, "company": h.company, "score": round(h.score, 3),
             "quote": best_sentence(h.text, query)} for h in hits]
    sources = [Source(kind="posting", id=r["posting_id"], title=f"{r['title']} - {r['company']}", quote=r["quote"])
               for r in rows]
    return ToolResult({"hits": rows}, sources)


def _stem(word: str) -> str:
    """Crude stem so "engineering" matches "Engineer" and "analysts" matches "Analyst"."""
    return re.sub(r"(ing|s)$", "", word)


def title_matches_role(title: str, role: str) -> bool:
    """True when every word of the role (e.g. "mechanical engineering") appears in the job title."""
    want = {_stem(w) for w in _words(role)}
    return bool(want) and want <= {_stem(w) for w in _words(title)}


def lines_naming(text: str, skills: list[str]) -> str:
    """The posting lines that name these skills (one line per skill, in skill order), joined by " / ".

    Empty when no line names them: no quote is better than a quote that doesn't support the gap.
    """
    from ml.taxonomy import canonicalize, find_skills

    lines = [ln.strip(" -•\t") for ln in (text or "").splitlines() if ln.strip(" -•\t")]
    found: list[str] = []
    for skill in skills:
        want = canonicalize(skill)
        # Lines that spell the skill's name are checked first (cheap); then every line, to catch aliases.
        likely = [ln for ln in lines if want in ln.lower()]
        line = next((ln for ln in likely + lines if want in {canonicalize(s) for s in find_skills(ln)}), None)
        if line and line not in found:
            found.append(line)
    return " / ".join(found)


def skill_gaps(session: Session, user: User, posting_ids: list[int] | None = None,
               role: str | None = None) -> ToolResult:
    """Skills missing across saved/applied jobs (or the given ones; default: top of the feed).

    With `role` (e.g. "data"), only jobs whose title names that role count, taken from the user's
    applications and feed together. No matching job means no items, so the agent says it doesn't know.
    """
    from ml.gaps import skill_gaps as compute

    ids = posting_ids or [pid for (pid,) in session.execute(
        select(Application.posting_id).where(Application.user_id == user.id))]
    saved = bool(ids) and not posting_ids
    if not ids or (role and not posting_ids):
        ids = list(dict.fromkeys(ids + [it.posting.id for it in job_service.get_feed(session, user).items]))
    postings = [job_service.get_visible_posting(session, user, int(i)) for i in ids]
    if role:
        postings = [p for p in postings if title_matches_role(p.title, role)]
        ids = [p.id for p in postings]
    items = compute(job_service.profile_view(session, user), [job_service.posting_view(p) for p in postings])[:8]
    by_id = {p.id: p for p in postings}
    for it in items:
        it["titles"] = list(dict.fromkeys(by_id[pid].title for pid in it["posting_ids"]))
    used = sorted({pid for it in items[:5] for pid in it["posting_ids"]})
    sources = []
    for pid in used:
        gaps = [it["skill"] for it in items[:5] if pid in it["posting_ids"]]
        sources.append(Source(kind="posting", id=pid, title=f"{by_id[pid].title} - {by_id[pid].company}",
                              quote=lines_naming(by_id[pid].description, gaps)))
    scope = "given" if posting_ids else "saved" if saved and not role else "top"
    data = {"items": items, "posting_ids": ids, "scope": scope}
    if role:
        data["role"] = role
    if not items and postings:  # checked and nothing is missing: that is an answer, cited by the jobs checked
        sources = [Source(kind="posting", id=p.id, title=f"{p.title} - {p.company}", quote=p.title)
                   for p in postings[:5]]
    return ToolResult(data, sources)


def update_application(session: Session, user: User, posting_query: str = "", status: str = "saved",
                       posting_id: int | None = None, notes: str = "") -> ToolResult:
    """PROPOSES a status change. Nothing is written until the user approves via /v1/agent/approve."""
    if status not in ("saved", "applied", "interview", "offer", "rejected", "withdrawn"):
        return ToolResult({"error": f"Unknown status {status!r}."})
    posting = (job_service.get_visible_posting(session, user, int(posting_id)) if posting_id
               else resolve_posting(session, user, posting_query))
    if posting is None:
        return ToolResult({"proposed_action": None})
    current = session.scalar(select(Application.status).where(Application.user_id == user.id,
                                                              Application.posting_id == posting.id))
    source = Source(kind="posting", id=posting.id, title=f"{posting.title} - {posting.company}", quote=posting.title)
    name = f"\"{posting.title}\" at {posting.company}"
    if current == status:  # nothing to change: say so instead of proposing "applied (now applied)"
        return ToolResult({"proposed_action": None, "posting_id": posting.id, "job": name, "current_status": current,
                           "already": f"{name} is already marked as {status}. Nothing to change."}, [source])
    action = {"type": "update_application",
              "args": {"posting_id": posting.id, "status": status, "notes": notes},
              "summary": f"Mark {name} as {status}" + (f" (currently {current})." if current else "."),
              # What the approval says once done (backend/app/routers/agent.py), without the "currently" part.
              "done": f"Marked {name} as {status}."}
    return ToolResult({"proposed_action": action, "posting_id": posting.id, "job": name, "current_status": current},
                      [source], proposed_action=action)


REGISTRY: dict[str, tuple[Callable[..., ToolResult], str]] = {
    "search_jobs": (search_jobs, 'Find the user\'s matched jobs. args: {"query"?: str, "city"?: str, '
                                 '"work_mode"?: "onsite"|"hybrid"|"remote"}'),
    "explain_match": (explain_match,
                      'Explain the fit for one job. args: {"posting_query": str} or {"posting_id": int}'),
    "search_postings": (search_postings, 'Search what posting texts say (requirements, salary, benefits...). '
                                         'args: {"query": str}'),
    # The optional "role" arg is taught by agent_system.v2 only; this text stays as v1 saw it.
    "skill_gaps": (skill_gaps, 'Skills the user lacks across saved jobs. args: {} or {"posting_ids": [int]}'),
    "update_application": (update_application, 'PROPOSE an application status change (needs user approval). '
                                                'args: {"posting_query": str, "status": "saved"|"applied"|'
                                                '"interview"|"offer"|"rejected"|"withdrawn"}'),
}


def tools_prompt() -> str:
    return "\n".join(f"- {name}: {desc}" for name, (_, desc) in REGISTRY.items())


def run_tool(session: Session, user: User, name: str, args: dict) -> ToolResult:
    """Execute a tool with the API-injected user. Unknown args are dropped; user_id from the model is ignored."""
    fn, _ = REGISTRY[name]
    import inspect

    allowed = set(inspect.signature(fn).parameters) - {"session", "user"}
    clean = {k: v for k, v in (args or {}).items() if k in allowed}
    try:
        return fn(session, user, **clean)
    except Exception as e:  # noqa: BLE001 - a broken tool call becomes an observation, not a crash
        # Arg names only: values can hold the user's words or posting text, which are never logged. The message
        # is left out too (log_exception logs it only for network and our own error types).
        log_exception("agent.tool_failed", e, tool_name=name, arg_names=sorted(clean))
        return ToolResult({"error": f"{name} failed: {type(e).__name__}"})


