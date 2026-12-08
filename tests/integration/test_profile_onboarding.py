"""Fact dates, the fact order, the preferences suggest endpoint, migration 0002, and tenant isolation."""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, select

from backend.app.models import Fact, Preferences, User


def _facts(client, headers):
    return client.get("/v1/profile", headers=headers).json()["facts"]


def test_profile_facts_come_sorted_by_the_rule_with_match_uses(client, ana):
    facts = _facts(client, ana)
    kinds = [f["kind"] for f in facts]
    # Groups in the documented order (services/fact_order.py), every kind in one block.
    order = ["experience", "education", "licence", "authorization", "language", "skill", "domain"]
    assert kinds == sorted(kinds, key=order.index)
    skills = [f for f in facts if f["kind"] == "skill"]
    assert skills[0]["match_uses"] >= skills[-1]["match_uses"]
    assert any(f["match_uses"] > 0 for f in skills)  # Ana's jobs ask for SQL, Power BI ...
    # The expired licence is still listed (with its date), the graduation year came from the quote.
    edu = next(f for f in facts if f["kind"] == "education")
    assert edu["end_date"] == "2021-01-01" and edu["start_date"] is None


def test_fact_dates_from_the_quote_and_editable(client, ana):
    new = {"kind": "experience", "value": "Junior analyst", "evidence_quote": "Junior analyst, Example Co, 2018 - 2020"}
    client.put("/v1/profile", headers=ana, json={"new_facts": [new]})
    fact = next(f for f in _facts(client, ana) if f["value"] == "Junior analyst")
    assert (fact["start_date"], fact["end_date"]) == ("2018-01-01", "2020-01-01")
    r = client.patch(f"/v1/profile/facts/{fact['id']}", headers=ana,
                     json={"start_date": "2018-03-01", "end_date": None})
    assert r.status_code == 200 and r.json()["start_date"] == "2018-03-01" and r.json()["end_date"] is None


def test_fit_focus_is_kept_when_an_older_client_leaves_it_out(client, ana):
    base = client.get("/v1/profile", headers=ana).json()["preferences"]
    body = {k: v for k, v in base.items() if k != "updated_at"}
    r = client.put("/v1/profile", headers=ana, json={"preferences": {**body, "fit_focus": "direction"}})
    assert r.status_code == 200
    body.pop("fit_focus")
    client.put("/v1/profile", headers=ana, json={"preferences": {**body, "feed_cap": 5}})
    prefs = client.get("/v1/profile", headers=ana).json()["preferences"]
    assert prefs["fit_focus"] == "direction" and prefs["feed_cap"] == 5
    bad = client.put("/v1/profile", headers=ana, json={"preferences": {**body, "fit_focus": "weights"}})
    assert bad.status_code == 422


def test_suggest_keeps_saved_preferences_and_explains_each(client, ana):
    s = client.get("/v1/preferences/suggest", headers=ana).json()
    assert s["target_titles"]["value"] == ["Data Analyst", "Business Intelligence Analyst"]
    assert s["locations"]["value"] == ["Ottawa, ON"]
    assert s["fit_focus"]["value"] == "skills"  # no answer ranks as skills (ml/direction.py DEFAULT_FOCUS)
    # "Median pay of N jobs", "Average pay of the 2 jobs" or "Pay of the one job" (preferences_suggest._pay_why)
    assert s["min_salary_cad"]["value"] == 65000 and "pay of" in s["min_salary_cad"]["why"].lower()
    assert len(s["min_salary_cad"]["options"]) == 3
    assert s["feed_cap"]["value"] == 10
    for key in ("target_titles", "fit_focus", "locations", "work_modes", "hard_constraints", "min_salary_cad",
                "feed_cap"):
        assert s[key]["why"], key  # every suggestion carries its one-line why
    assert client.get("/v1/preferences/suggest").status_code == 401


def test_suggest_for_a_new_user_comes_from_facts_and_the_catalog(client, seeded):
    from backend.app.auth import create_token

    user = User(email="new.person@example.com", display_name="New", auth_provider="google", is_demo=False)
    seeded.add(user)
    seeded.flush()
    for kind, value in [("skill", "sql"), ("skill", "power bi"), ("skill", "excel"), ("skill", "python"),
                        ("experience", "Reporting analyst")]:
        seeded.add(Fact(user_id=user.id, kind=kind, value=value, source="user", confirmed=True))
    seeded.commit()
    headers = {"Authorization": f"Bearer {create_token(user)}"}
    s = client.get("/v1/preferences/suggest", headers=headers).json()
    chips = [o["value"] for o in s["target_titles"]["options"]]
    assert chips[0] == "Reporting Analyst"  # the CV title first
    assert "Data Analyst" in chips  # then the catalog jobs that use these skills
    assert s["target_titles"]["value"] == chips[:2]
    # The CV names no city, so the step asks instead of guessing from where the jobs are; they stay as chips.
    assert s["locations"]["value"] == [] and "names no city" in s["locations"]["why"]
    assert s["locations"]["options"][0]["value"] == "Ottawa, ON"
    assert s["work_modes"]["value"] == ["onsite", "hybrid", "remote"]
    # Median of the "Reporting Analyst"/"Data Analyst" jobs (no city chosen: all cities), rounded down to 5,000.
    assert s["min_salary_cad"]["value"] % 5000 == 0 and s["min_salary_cad"]["value"] >= 60000
    # Deterministic: the same inputs give the same answer.
    assert client.get("/v1/preferences/suggest", headers=headers).json() == s


def test_suggest_city_comes_from_the_cv_not_from_where_the_jobs_are(client, seeded):
    """The jobs that use these skills are mostly in Ottawa, but the CV says Toronto: Toronto is preselected."""
    from backend.app.auth import create_token

    user = User(email="toronto.person@example.com", display_name="T", auth_provider="google", is_demo=False)
    seeded.add(user)
    seeded.flush()
    seeded.add(Fact(user_id=user.id, kind="skill", value="sql", source="cv", confirmed=True,
                    evidence_quote="SQL, Excel, Power BI"))
    seeded.add(Fact(user_id=user.id, kind="experience", value="Reporting analyst", source="cv", confirmed=True,
                    evidence_quote="Reporting Analyst | Toronto, ON"))
    seeded.commit()
    s = client.get("/v1/preferences/suggest", headers={"Authorization": f"Bearer {create_token(user)}"}).json()
    assert s["locations"]["value"] == ["Toronto, ON"] and s["locations"]["why"] == "The city on your CV."
    assert s["locations"]["options"][0] == {"value": "Toronto, ON", "why": "Named on your CV."}


def test_suggest_with_no_facts_says_so_instead_of_guessing(client, seeded):
    from backend.app.auth import create_token

    user = User(email="empty@example.com", display_name="Empty", auth_provider="google", is_demo=False)
    seeded.add(user)
    seeded.commit()
    s = client.get("/v1/preferences/suggest", headers={"Authorization": f"Bearer {create_token(user)}"}).json()
    assert s["target_titles"]["value"] == [] and s["target_titles"]["why"] == "Add the job titles you want."
    assert s["locations"]["value"] == [] and s["min_salary_cad"]["value"] is None


def test_isolation_facts_dates_and_preferences(client, ana, ben, seeded):
    ana_fact = _facts(client, ana)[0]
    # Ben can't read, date or delete Ana's fact: 404, never 403, so ids don't leak.
    assert client.patch(f"/v1/profile/facts/{ana_fact['id']}", headers=ben,
                        json={"start_date": "2001-01-01"}).status_code == 404
    assert client.delete(f"/v1/profile/facts/{ana_fact['id']}", headers=ben).status_code == 404
    assert all(f["id"] != ana_fact["id"] for f in _facts(client, ben))
    # Ana's preferences and suggestions never come from Ben's.
    ben_titles = client.get("/v1/preferences/suggest", headers=ben).json()["target_titles"]["value"]
    assert "Mechanical Engineer" in ben_titles and "Data Analyst" not in ben_titles
    base = client.get("/v1/profile", headers=ana).json()["preferences"]
    body = {k: v for k, v in base.items() if k != "updated_at"}
    client.put("/v1/profile", headers=ana, json={"preferences": {**body, "fit_focus": "skills", "feed_cap": 3}})
    ben_prefs = client.get("/v1/profile", headers=ben).json()["preferences"]
    assert ben_prefs["fit_focus"] is None and ben_prefs["feed_cap"] == 10
    ben_id = seeded.scalar(select(User.id).where(User.email == "ben.demo@example.com"))
    seeded.expire_all()
    assert seeded.get(Preferences, ben_id).fit_focus is None


def test_migration_0002_up_and_down(tmp_path: Path):
    """alembic upgrade head adds the columns; downgrading to 0002 drops only 0003's degree_strictness,
    downgrading to 0001 removes 0002's columns; upgrade again works."""
    db = tmp_path / "mig.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}"}
    root = Path(__file__).resolve().parents[2]

    def alembic(*args):
        subprocess.run([sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", *args], cwd=root, env=env,
                       check=True, capture_output=True)

    def columns(table):
        engine = create_engine(f"sqlite:///{db}")
        try:
            return {c["name"] for c in inspect(engine).get_columns(table)}
        finally:
            engine.dispose()

    alembic("upgrade", "head")
    assert {"start_date", "end_date"} <= columns("facts") and "fit_focus" in columns("preferences")
    assert "degree_strictness" in columns("preferences")
    alembic("downgrade", "0002")  # undo 0003 only
    assert "degree_strictness" not in columns("preferences") and "fit_focus" in columns("preferences")
    alembic("downgrade", "0001")
    assert not {"start_date", "end_date"} & columns("facts") and "fit_focus" not in columns("preferences")
    assert "valid_until" in columns("facts")  # the rest of the table survives the downgrade
    alembic("upgrade", "head")
    assert "start_date" in columns("facts") and "degree_strictness" in columns("preferences")
    assert {"onboarded_at", "tour_seen_at"} <= columns("preferences")
    alembic("downgrade", "0006")  # undo 0007_tour_seen only
    assert "tour_seen_at" not in columns("preferences") and "onboarded_at" in columns("preferences")
    alembic("upgrade", "head")
    assert {"tour_seen_at", "open_to_relocate", "relocate_to"} <= columns("preferences")
    alembic("downgrade", "0007_tour_seen")  # undo 0008_relocation only
    assert not {"open_to_relocate", "relocate_to"} & columns("preferences") and "tour_seen_at" in columns("preferences")
    alembic("upgrade", "head")
    assert {"open_to_relocate", "relocate_to"} <= columns("preferences")


def test_get_preferences_survives_the_first_load_race(seeded, monkeypatch):
    """Two first requests for a new user both try to create the empty preferences row; the second one
    must read the row the first one made instead of failing (seen as a 500 on a new user's first load)."""
    from backend.app.db import SessionLocal
    from backend.app.services.jobs import get_preferences

    user = User(email="race@example.com", display_name="Race", auth_provider="google", is_demo=False)
    seeded.add(user)
    seeded.commit()
    other = SessionLocal()
    try:
        other.add(Preferences(user_id=user.id, target_titles=[], locations=[], work_modes=[], hard_constraints=[],
                              feed_cap=7))
        other.commit()  # the "other request" wins the race
    finally:
        other.close()
    real_get = seeded.get
    calls = {"n": 0}

    def stale_get(model, ident, **kw):  # the first look happened before the other request committed
        calls["n"] += 1
        return None if calls["n"] == 1 and model is Preferences else real_get(model, ident, **kw)

    monkeypatch.setattr(seeded, "get", stale_get)
    prefs = get_preferences(seeded, user)
    assert prefs.feed_cap == 7


def test_onboarded_is_kept_per_user_on_the_server(client, seeded):
    """POST /v1/preferences/onboarded marks the onboarding done for this user (any browser), once, for them only."""
    from backend.app.auth import create_token

    users = [User(email=f"onb{i}@example.com", display_name="O", auth_provider="google", is_demo=False) for i in (1, 2)]
    seeded.add_all(users)
    seeded.commit()
    first, other = ({"Authorization": f"Bearer {create_token(u)}"} for u in users)
    assert client.get("/v1/profile", headers=first).json()["preferences"]["onboarded_at"] is None
    assert client.post("/v1/preferences/onboarded", headers=first).status_code == 204
    done = client.get("/v1/profile", headers=first).json()["preferences"]["onboarded_at"]
    assert done is not None
    assert client.post("/v1/preferences/onboarded", headers=first).status_code == 204
    assert client.get("/v1/profile", headers=first).json()["preferences"]["onboarded_at"] == done  # first time kept
    assert client.get("/v1/profile", headers=other).json()["preferences"]["onboarded_at"] is None
    # Saving preferences (the wizard sends the whole saved object back) does not clear it.
    prefs = client.get("/v1/profile", headers=first).json()["preferences"]
    client.put("/v1/profile", headers=first, json={"preferences": {**prefs, "onboarded_at": None}})
    assert client.get("/v1/profile", headers=first).json()["preferences"]["onboarded_at"] == done
    assert client.post("/v1/preferences/onboarded").status_code == 401


def test_migration_0005_marks_onboarded_rows_and_downgrades(tmp_path: Path):
    db = tmp_path / "mig4.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}"}
    root = Path(__file__).resolve().parents[2]

    def alembic(*args):
        subprocess.run([sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", *args], cwd=root, env=env,
                       check=True, capture_output=True)

    alembic("upgrade", "0004_rank_mode")
    engine = create_engine(f"sqlite:///{db}")
    with engine.begin() as c:
        for uid, focus in ((1, "mix"), (2, None)):
            c.exec_driver_sql("INSERT INTO users (id, email, display_name, auth_provider, is_demo, created_at) "
                              f"VALUES ({uid}, 'u{uid}@example.com', 'U', 'google', 0, '2026-12-01')")
            c.exec_driver_sql("INSERT INTO preferences (user_id, target_titles, locations, work_modes, "
                              "hard_constraints, feed_cap, posted_within_days, fit_focus, degree_strictness, "
                              f"updated_at) VALUES ({uid}, '[]', '[]', '[]', '[]', 10, 30, "
                              f"{repr(focus) if focus else 'NULL'}, 'strict', '2026-12-02 10:00:00')")
    alembic("upgrade", "head")
    with engine.begin() as c:
        rows = dict(c.exec_driver_sql("SELECT user_id, onboarded_at FROM preferences").all())
    assert rows[1] is not None and rows[2] is None  # a saved fit_focus means the wizard was done
    alembic("downgrade", "0004_rank_mode")
    assert "onboarded_at" not in {col["name"] for col in inspect(engine).get_columns("preferences")}
    engine.dispose()


def test_tour_seen_is_kept_per_user_on_the_server(client, seeded):
    """POST /v1/preferences/tour-seen: the Radar's tour starts on its own once per account, not once per browser."""
    from backend.app.auth import create_token

    users = [User(email=f"tour{i}@example.com", display_name="T", auth_provider="google", is_demo=False)
             for i in (1, 2)]
    seeded.add_all(users)
    seeded.commit()
    first, other = ({"Authorization": f"Bearer {create_token(u)}"} for u in users)
    assert client.get("/v1/profile", headers=first).json()["preferences"]["tour_seen_at"] is None
    assert client.post("/v1/preferences/tour-seen", headers=first).status_code == 204
    seen = client.get("/v1/profile", headers=first).json()["preferences"]["tour_seen_at"]
    assert seen is not None
    assert client.post("/v1/preferences/tour-seen", headers=first).status_code == 204
    assert client.get("/v1/profile", headers=first).json()["preferences"]["tour_seen_at"] == seen  # first time kept
    assert client.get("/v1/profile", headers=other).json()["preferences"]["tour_seen_at"] is None
    # Saving preferences sends the whole saved object back; that does not clear it.
    prefs = client.get("/v1/profile", headers=first).json()["preferences"]
    client.put("/v1/profile", headers=first, json={"preferences": {**prefs, "tour_seen_at": None}})
    assert client.get("/v1/profile", headers=first).json()["preferences"]["tour_seen_at"] == seen
    assert client.post("/v1/preferences/tour-seen").status_code == 401
