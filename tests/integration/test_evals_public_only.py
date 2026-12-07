"""A pasted job (scope=private) never reaches a tuning, threshold or agreement run.

The brief's rule for private analysis: it never appears in training data. The scripts in evals/ that read
postings from a database are the only path from stored postings into a tuning run, so each is checked here
with a real pasted job next to the public demo postings.
"""

import csv

from sqlalchemy import select

from backend.app.models import Posting
from evals import agreement, grid_search
from evals import threshold_sweep as ts

PASTED = ("Junior Data Analyst - Ottawa, ON (Hybrid)\n\nRequirements:\n- Strong SQL skills\n"
          "- Experience with Power BI\n\nSalary: $60,000 - $70,000 per year.")


def _paste(client, ana, session) -> Posting:
    r = client.post("/v1/analyze", headers=ana, json={"text": PASTED, "company": "Private Co"})
    assert r.status_code == 201, r.text
    session.expire_all()
    private = session.get(Posting, r.json()["posting"]["id"])
    assert private.scope == "private"
    return private


def test_grid_search_reads_public_postings_only(client, ana, seeded):
    private = _paste(client, ana, seeded)
    ids = {p.id for p in grid_search.public_postings(seeded)}
    assert ids, "the demo data should have public postings"
    assert private.id not in ids
    assert all(p.scope == "public" for p in grid_search.public_postings(seeded))


def test_threshold_sweep_skips_a_rated_pasted_job(client, ana, seeded, tmp_path):
    private = _paste(client, ana, seeded)
    public_sid = seeded.scalar(select(Posting.source_id).where(Posting.scope == "public").order_by(Posting.id))
    path = tmp_path / "ratings.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["posting_id", "combined_fit"])
        w.writerow([public_sid, 5])
        w.writerow([private.source_id, 5])  # rated by the user, but it was pasted: it must not count
    pairs = ts.ratings_pairs("ana.demo@example.com", str(path), "combined_fit")
    assert len(pairs) == 1


def test_agreement_ignores_matches_on_pasted_jobs(client, ana, seeded):
    private = _paste(client, ana, seeded)
    matches = agreement.load_matches(seeded, "ana.demo@example.com")
    assert matches, "Ana should have matches on public postings"
    assert private.source_id not in matches
