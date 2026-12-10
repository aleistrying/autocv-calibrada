"""scripts/db_snapshot.py: reads only the named settings from the server env file; dumps stay out of the repo."""

import argparse
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("db_snapshot", ROOT / "scripts" / "db_snapshot.py")
db_snapshot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(db_snapshot)


def test_env_file_values_reads_only_the_named_keys(tmp_path):
    env = tmp_path / "demo.env"
    env.write_text("JWT_SECRET=do-not-read-me\nEMBED_PROVIDER=bedrock_titan  # cloud\nEMBED_DIM=1024\n"
                   "POSTGRES_PASSWORD=hunter2\nLLM_MODEL=\n# EMBED_DIM=256\nEMBED_DIM=512\n")
    values = db_snapshot.env_file_values(env, db_snapshot.SERVER_KEYS)
    assert values == {"EMBED_PROVIDER": "bedrock_titan", "EMBED_DIM": "1024"}  # first value wins; empty skipped
    assert not {"JWT_SECRET", "POSTGRES_PASSWORD"} & set(db_snapshot.SERVER_KEYS)
    assert db_snapshot.env_file_values(tmp_path / "missing.env", db_snapshot.SERVER_KEYS) == {}


def test_build_refuses_a_dump_path_inside_the_repository():
    args = argparse.Namespace(out=str(ROOT / "var" / "demo.dump"), env_file="/dev/null", local_postings="",
                              llm="env", reuse="", port=55432, keep_db=False)
    with pytest.raises(SystemExit, match="outside the repository"):
        db_snapshot.build(args)


def test_dumps_are_git_ignored():
    # The check needs a git work tree (a git archive copy, such as the one demo_day.sh ships, has none).
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=ROOT, capture_output=True, text=True)
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        pytest.skip("not inside a git work tree")
    for path in ("demo_snapshot.dump", "infra/deploy/demo_snapshot.dump.part"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0
