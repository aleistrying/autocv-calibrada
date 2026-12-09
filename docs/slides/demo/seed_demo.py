"""Add the demo-only postings to the DEMO database (never to data/fixtures, never to var/calibrada.db).

Ana's seeded feed has no requirement it cannot check, so the "Unknown asks you" step of the live demo needs
one. docs/slides/demo/fixtures/demo_postings.jsonl holds one synthetic posting that asks for a PMP
certification, which Ana's confirmed facts do not mention, so its licence gate is UNKNOWN ("Needs your
answer") and it stays in her feed. It goes through the same path as the fixture catalog (the real ingest
pipeline with the fixture adapter pointed at this file, as source "demo"), then every match is rescored.

    DATABASE_URL=sqlite:///var/deck-demo-template.db python docs/slides/demo/seed_demo.py

serve.py runs it after scripts/seed.py when it builds the demo database. Additive and idempotent: the
posting has its own source_id (demo-pmp-001), so running it twice changes nothing.
"""

import json
import sys
from pathlib import Path

# The app's code comes from the working directory (serve.py runs this from the checkout it serves).
sys.path.insert(0, str(Path.cwd()))

from backend.app.db import session_scope  # noqa: E402
from backend.app.services.jobs import rescore_all  # noqa: E402
from ingest.pipeline import run_ingest  # noqa: E402
from ingest.sources.fixture import FixtureSource  # noqa: E402

DEMO_POSTINGS = Path(__file__).resolve().parent / "fixtures" / "demo_postings.jsonl"


class DemoSource(FixtureSource):
    """The fixture adapter on the demo file, under its own source name, so the catalog's own "fixture"
    source never sees a run where its postings are missing (that would count toward marking them gone)."""

    name = "demo"


def main() -> None:
    with session_scope() as session:
        runs = run_ingest(session, [DemoSource(path=DEMO_POSTINGS)])
        rescore_all(session)
        session.commit()
    print(json.dumps([(r.source, r.status, r.counts) for r in runs], default=str))


if __name__ == "__main__":
    main()
