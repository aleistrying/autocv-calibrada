"""The copy-paste half of `python scripts/dev.py arch`, run by `python scripts/dev.py test` too.

`dev.py test` already runs import-linter (the layer half). This test runs the same jscpd command as `dev.py arch`
(`npm run dup` in frontend/, settings in .jscpd.json: any copied block of 5+ lines / 50+ tokens in Python or
TypeScript fails), so a clone can't reach a PR just because only `test` was run. It skips, saying why, on a machine
without Node or frontend/node_modules (it needs no network). Fix a clone by moving the code to the module
docs/ARCHITECTURE.md "Where shared code lives" names, never by raising the threshold.
"""

import json
import shutil
import subprocess

import pytest

from backend.app.config import REPO_ROOT

FRONTEND = REPO_ROOT / "frontend"


def test_jscpd_config_fails_on_any_clone():
    """No percentage allowance: one clone is a failure (exitCode), at the documented block size."""
    config = json.loads((REPO_ROOT / ".jscpd.json").read_text(encoding="utf-8"))
    assert config["exitCode"] == 1 and "threshold" not in config
    assert (config["minLines"], config["minTokens"]) == (5, 50)
    assert {"python", "typescript", "tsx"} <= set(config["format"])


def test_no_copied_code():
    npm = shutil.which("npm")
    if npm is None or not (FRONTEND / "node_modules" / ".bin" / "jscpd").exists():
        pytest.skip("jscpd not installed (cd frontend && npm ci); `python scripts/dev.py arch` runs it")
    out = subprocess.run([npm, "run", "--silent", "dup"], cwd=FRONTEND, capture_output=True, text=True, timeout=300)
    clones = [line for line in out.stdout.splitlines() if "Clone found" in line or line.startswith(" - ")]
    assert out.returncode == 0, "jscpd found copied code:\n" + "\n".join(clones or [out.stdout[-2000:], out.stderr])
