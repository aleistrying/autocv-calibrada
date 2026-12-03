"""Seed demo users (Ana, Ben), ingest the fixture catalog, compute matches, write sample CV files.

    python scripts/seed.py          (python scripts/dev.py db runs migrations first, then this)
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import REPO_ROOT  # noqa: E402
from backend.app.db import session_scope  # noqa: E402
from backend.app.services.demo_data import seed, write_sample_cvs  # noqa: E402


def main() -> None:
    with session_scope() as session:
        summary = seed(session)
    summary["sample_cvs"] = write_sample_cvs(REPO_ROOT / "var" / "samples")
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
