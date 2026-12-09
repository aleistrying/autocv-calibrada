"""Per-user ingest queries: what the daily run looks for, built from every user's titles and places.

One query is a (title, place) pair. The titles of a user are their own target titles, then the suggested roles
they accepted; the places are their saved locations (none = anywhere). Queries are deduped across users (case and
spacing ignored) and capped at INGEST_MAX_QUERIES_PER_RUN, taken round-robin so the cap never leaves a user out.

The boards we read (Greenhouse, Lever, Ashby, SmartRecruiters) have no search parameter, and their terms ask for
light use, so each board is still fetched once per run; a query is applied as a title + place filter on what came
back (`QueryPlan.matches`). A source with a real search API would take `QueryPlan.queries` directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Posting, Preferences, SuggestedTitle
from ingest.contracts import RawPosting
from ml.roles import title_key, title_matches


@dataclass(frozen=True)
class SearchQuery:
    title: str
    place: str | None = None  # "Ottawa, ON" as the user saved it; None = anywhere

    @property
    def key(self) -> tuple[str, str]:
        return title_key(self.title), title_key(self.place or "")


@dataclass
class QueryPlan:
    queries: list[SearchQuery]
    users: dict[int, list[SearchQuery]] = field(default_factory=dict)  # every user's own queries, before the cap
    dropped: int = 0  # deduped queries left out by the cap

    def matches(self, raw: RawPosting) -> bool:
        """True when the posting's title and place fit at least one query (the INGEST_QUERY_FILTER test)."""
        return any(query_matches(q, raw.title, raw.location_text) for q in self.queries)

    def summary(self) -> dict:
        """Counts only, for logs and the run result: never the titles (they come from users' profiles)."""
        return {"queries_count": len(self.queries), "queries_dropped": self.dropped, "users_count": len(self.users)}


def _place_word(place: str) -> str:
    """"Ottawa, ON" -> "ottawa"; "Canada" -> "canada"."""
    return place.split(",")[0].strip().lower()


def query_matches(q: SearchQuery, title: str, location_text: str | None) -> bool:
    """Title has every word of the query's title; the place is in the location text, or the job is remote, or the
    posting names no place (the scorer's location gate decides those per user)."""
    if not title_matches(q.title, title):
        return False
    if not q.place or not location_text:
        return True
    loc = location_text.lower()
    return _place_word(q.place) in loc or "remote" in loc or _place_word(q.place) == "canada"


def user_titles(session: Session) -> dict[int, tuple[list[str], list[str]]]:
    """user id -> (titles: own targets then accepted suggestions, places) for every user with at least one title."""
    accepted: dict[int, list[str]] = {}
    for uid, title in session.execute(select(SuggestedTitle.user_id, SuggestedTitle.title)
                                      .where(SuggestedTitle.status == "accepted").order_by(SuggestedTitle.id)):
        accepted.setdefault(uid, []).append(title)
    out: dict[int, tuple[list[str], list[str]]] = {}
    prefs = {p.user_id: p for p in session.scalars(select(Preferences))}
    for uid in sorted(set(prefs) | set(accepted)):
        p = prefs.get(uid)
        titles, seen = [], set()
        for t in [*((p.target_titles if p else None) or []), *accepted.get(uid, [])]:
            if t and t.strip() and title_key(t) not in seen:
                seen.add(title_key(t))
                titles.append(t.strip())
        if titles:
            out[uid] = (titles, [x for x in ((p.locations if p else None) or []) if x and x.strip()])
    return out


def build_plan(per_user: dict[int, tuple[list[str], list[str]]], cap: int) -> QueryPlan:
    """Dedupe every user's (title, place) queries and keep at most `cap`, round-robin over users in id order:
    each user's first query, then each user's second, and so on."""
    users = {uid: [SearchQuery(t, place) for t in titles for place in (places or [None])]
             for uid, (titles, places) in per_user.items()}
    unique: list[SearchQuery] = []
    seen: set[tuple[str, str]] = set()
    depth = max((len(qs) for qs in users.values()), default=0)
    for i in range(depth):
        for uid in sorted(users):
            if i < len(users[uid]) and users[uid][i].key not in seen:
                seen.add(users[uid][i].key)
                unique.append(users[uid][i])
    cap = max(0, cap)
    return QueryPlan(queries=unique[:cap], users=users, dropped=max(0, len(unique) - cap))


def plan_for(session: Session, cap: int) -> QueryPlan:
    return build_plan(user_titles(session), cap)


def new_per_user(session: Session, plan: QueryPlan, since) -> dict[int, int]:
    """user id -> how many public postings first seen since `since` match one of that user's queries."""
    fresh = session.execute(select(Posting.title, Posting.location_text).where(
        Posting.scope == "public", Posting.status == "active", Posting.first_seen >= since)).all()
    return {uid: sum(1 for t, loc in fresh if any(query_matches(q, t, loc) for q in qs))
            for uid, qs in plan.users.items()}
