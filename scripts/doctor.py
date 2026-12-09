"""Environment check with OS-specific hints. Run: python scripts/dev.py doctor"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OS = platform.system()  # Windows | Darwin | Linux
HINTS = {
    "python": {"Windows": "winget install Python.Python.3.12", "Darwin": "brew install python@3.12",
               "Linux": "sudo apt install python3.12 python3.12-venv  (or use pyenv/uv)"},
    "node": {"Windows": "winget install OpenJS.NodeJS.LTS", "Darwin": "brew install node@22",
             "Linux": "use nvm: nvm install 22"},
    "docker": {"Windows": "Docker Desktop (optional, only for PostgreSQL)", "Darwin": "Docker Desktop (optional)",
               "Linux": "docs.docker.com/engine/install (optional)"},
    "ollama": {"Windows": "winget install Ollama.Ollama (optional)", "Darwin": "brew install ollama (optional)",
               "Linux": "curl -fsSL https://ollama.com/install.sh | sh (optional)"},
}
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str, hint_key: str | None = None, optional: bool = False) -> None:
    """Print one result line (with an install hint when it failed) and record it; optional failures do not count."""
    hint = f"  -> {HINTS[hint_key][OS if OS in HINTS[hint_key] else 'Linux']}" if (not ok and hint_key) else ""
    mark = "OK " if ok else ("-- " if optional else "XX ")
    print(f"[{mark}] {name:<22} {detail}{hint}")
    results.append((name, ok or optional, detail))


def version_of(cmd: list[str]) -> str | None:
    """stdout of `cmd` (e.g. a --version call), or None when the tool is missing or takes over 10 s."""
    exe = shutil.which(cmd[0]) or (shutil.which(cmd[0] + ".cmd") if OS == "Windows" else None)
    if not exe:
        return None
    try:
        return subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None


def http_ok(url: str) -> bool:
    """True when the URL answers with a status below 500 within 3 s."""
    try:
        with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 - local dev URLs only
            return r.status < 500
    except Exception:  # noqa: BLE001
        return False


def main() -> None:
    print(f"AutoCV Calibrada doctor on {OS} {platform.release()}\n")
    v = sys.version_info
    check("python >= 3.12", v >= (3, 12), f"{v.major}.{v.minor}.{v.micro} ({sys.executable})", "python")
    node = version_of(["node", "--version"])
    ok_node = bool(node) and int(node.lstrip("v").split(".")[0]) >= 20
    check("node >= 20", ok_node, node or "not found", "node")
    check("npm", bool(version_of(["npm", "--version"])), version_of(["npm", "--version"]) or "not found", "node")
    check("docker", bool(version_of(["docker", "--version"])), version_of(["docker", "--version"]) or "not found",
          "docker", optional=True)
    check("ollama server", http_ok("http://localhost:11434/api/tags"), "http://localhost:11434", "ollama",
          optional=True)
    env = ROOT / ".env"
    check(".env", env.exists(), "found" if env.exists() else "missing: python scripts/dev.py setup")
    try:
        from sqlalchemy import text

        from backend.app.config import get_settings
        from backend.app.db import SessionLocal

        s = get_settings()
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
        check("database", True, s.DATABASE_URL.split("@")[-1])
        check("llm provider", True, f"{s.LLM_PROVIDER} {s.LLM_MODEL or ''}".strip())
        if s.LLM_PROVIDER in ("ollama", "openai_compat"):
            base = s.LLM_BASE_URL or "http://localhost:11434/v1"
            check("llm endpoint", http_ok(base.rstrip("/") + "/models"), base, "ollama")
        if s.EMBED_PROVIDER == "fastembed":
            try:
                import fastembed  # noqa: F401

                check("fastembed", True, "installed")
            except ImportError:
                check("fastembed", False, "pip install -r requirements-extras.txt")
    except ModuleNotFoundError as e:
        check("python deps", False, f"{e}: run python scripts/dev.py setup")
    except Exception as e:  # noqa: BLE001
        check("database", False, f"{type(e).__name__}: {str(e)[:120]} (python scripts/dev.py db)")
    failed = [r for r in results if not r[1]]
    print("\n" + ("All required checks passed." if not failed else f"{len(failed)} required check(s) failed."))
    if "--json" in sys.argv:
        print(json.dumps(results))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
