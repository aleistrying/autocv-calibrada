"""Put the shared demo personas (Ana, Ben) back to their seeded state, so the presentation's auto demo can step
back and restart on a server that keeps one database (EC2), as it does on the local deck server.

What the demo adds is removed: facts the persona answered or added (anything not read from the seeded CV),
applications and their events, feedback and assistant runs. Seeded facts, preferences and every other user are
untouched. The personas are re-ranked before returning, so the next Radar load is already current."""

import time

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.models import AgentRun, Application, ApplicationEvent, Fact, FactEmbedding, Feedback, User
from backend.app.services.jobs import rescore_user


def reset_demo_personas(session: Session) -> dict:
    start = time.perf_counter()
    personas = list(session.scalars(select(User).where(User.auth_provider == "demo")))
    ids = [u.id for u in personas]
    if ids:
        added = select(Fact.id).where(Fact.user_id.in_(ids), Fact.source != "cv")
        session.execute(delete(FactEmbedding).where(FactEmbedding.fact_id.in_(added)))
        session.execute(delete(Fact).where(Fact.user_id.in_(ids), Fact.source != "cv"))
        apps = select(Application.id).where(Application.user_id.in_(ids))
        session.execute(delete(ApplicationEvent).where(ApplicationEvent.application_id.in_(apps)))
        session.execute(delete(Application).where(Application.user_id.in_(ids)))
        session.execute(delete(Feedback).where(Feedback.user_id.in_(ids)))
        session.execute(delete(AgentRun).where(AgentRun.user_id.in_(ids)))
        session.commit()
        for u in personas:
            rescore_user(session, u)
            session.commit()
    return {"ok": True, "personas": len(ids), "reset_ms": round((time.perf_counter() - start) * 1000)}
