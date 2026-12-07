"""Cross-platform task runner (Windows, macOS, Linux). No make required.

    python scripts/dev.py up        Docker: build + start db, api, web, caddy -> http://localhost  (primary path)
    python scripts/dev.py down      Docker: stop everything (data volumes are kept)
    python scripts/dev.py logs      Docker: follow logs (optionally: logs api)
    python scripts/dev.py setup     create .venv, install Python + npm deps, copy .env.example -> .env
    python scripts/dev.py doctor    check tools, .env, database and providers; print install hints
    python scripts/dev.py db        (start Postgres if DATABASE_URL is postgres) migrate + seed
    python scripts/dev.py up-pg     Docker: Postgres + pgvector only, wait for health, migrate + seed it (any .env)
    python scripts/dev.py seed      seed demo users + fixture catalog only
    python scripts/dev.py api       FastAPI on http://localhost:8000 (reload)
    python scripts/dev.py web       Vite on http://localhost:5173
    python scripts/dev.py dev       api + web together (Ctrl+C stops both)
    python scripts/dev.py test      ruff + Python layer rules (import-linter) + pytest
    python scripts/dev.py arch      architecture guard: Python layer rules + copy-paste detector (jscpd, Python + TS)
    python scripts/dev.py eval      run every eval suite with fake providers, then print the report
    python scripts/dev.py train     train the learned scorer from data/labels
    python scripts/dev.py agree     AutoCV fit vs one person's own ratings: agree --email E --ratings PATH
    python scripts/dev.py zoo       compare ML models on the learned scorer's features (evals/model_zoo.py)
    python scripts/dev.py sweep     strong threshold x skill floor: macro-F1 / false strong (evals/threshold_sweep.py)
    python scripts/dev.py crossdomain  personas x other professions' postings: false strong rate (evals/crossdomain.py)
    python scripts/dev.py grid      every label setting x weights, cross-validated; CSV outside the repo
    python scripts/dev.py backfill  import eval histories (runs.jsonl format) into the local MLflow store
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IS_WIN = os.name == "nt"
VENV = ROOT / ".venv"
VPY = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")
FRONTEND = ROOT / "frontend"
COMPOSE = ROOT / "infra" / "docker-compose.yml"


def run(cmd: list[str], cwd: Path = ROOT, check: bool = True, env: dict | None = None) -> int:
    print("$", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd, check=check, env={**os.environ, **(env or {})}).returncode


def npm() -> str:
    exe = shutil.which("npm.cmd" if IS_WIN else "npm") or shutil.which("npm")
    if not exe:
        sys.exit("npm not found. Install Node 22 (see docs/SETUP.md).")
    return exe


def py() -> str:
    if not VPY.exists():
        sys.exit("No .venv yet. Run: python scripts/dev.py setup")
    return str(VPY)


def env_value(key: str, default: str = "") -> str:
    """Read one key from .env (or the environment) without importing project code."""
    if key in os.environ:
        return os.environ[key]
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{key}="):
                return line.split("=", 1)[1].split("#", 1)[0].strip()
    return default


def setup() -> None:
    if sys.version_info < (3, 12):  # noqa: UP036 - this script may run on an old system python
        sys.exit(f"Python 3.12+ needed (numpy 2.5 needs it); this is {sys.version.split()[0]}")
    if not VPY.exists():
        run([sys.executable, "-m", "venv", str(VENV)])
    run([py(), "-m", "pip", "install", "--upgrade", "pip"])
    run([py(), "-m", "pip", "install", "-r", "requirements-dev.txt"])
    if (FRONTEND / "package-lock.json").exists():
        run([npm(), "ci"], cwd=FRONTEND)
    env, example = ROOT / ".env", ROOT / ".env.example"
    if not env.exists():
        shutil.copy(example, env)
        print("created .env from .env.example (fake providers, SQLite)")
    print("\nNext: python scripts/dev.py db   then   python scripts/dev.py dev")


def compose(*args: str) -> list[str]:
    if not shutil.which("docker"):
        sys.exit("docker not found. Install Docker (docs/SETUP.md) or use the no-Docker path with SQLite.")
    env_file = ROOT / ".env" if (ROOT / ".env").exists() else ROOT / ".env.example"
    return ["docker", "compose", "-f", str(COMPOSE), "--env-file", str(env_file), *args]


def up() -> None:
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
        print("created .env from .env.example")
    run(compose("up", "-d", "--build", *sys.argv[2:]))
    print("\nOpen http://localhost  (API docs: http://localhost/docs). Logs: python scripts/dev.py logs")


def down() -> None:
    run(compose("down", *sys.argv[2:]))


def logs() -> None:
    run(compose("logs", "-f", "--tail", "100", *sys.argv[2:]), check=False)


def start_postgres() -> None:
    run(compose("up", "-d", "db"))
    for _ in range(30):
        ok = subprocess.run(compose("exec", "-T", "db", "pg_isready", "-U", env_value("POSTGRES_USER", "calibrada")),
                            capture_output=True).returncode == 0
        if ok:
            return
        time.sleep(1)
    sys.exit("Postgres did not become ready in 30 s (docker compose -f infra/docker-compose.yml logs db)")


def db() -> None:
    if env_value("DATABASE_URL", "sqlite").startswith("postgresql"):
        start_postgres()
    run([py(), "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"])
    seed()


def seed() -> None:
    run([py(), "scripts/seed.py"])


def pg_url() -> str:
    """The compose database as seen from this machine (POSTGRES_* from .env, else the compose defaults)."""
    user, pw, name = (env_value(k, "calibrada") for k in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"))
    return f"postgresql+psycopg://{user}:{pw}@localhost:5432/{name}"


def up_pg() -> None:
    """The production database stack on a laptop: start the db container, wait for its healthcheck, migrate, seed.

    Works whatever .env says (SQLite included): DATABASE_URL is set for these steps only. Safe to re-run:
    migrations are idempotent and the seed upserts. Stop it with: python scripts/dev.py down
    """
    run(compose("up", "-d", "--wait", "db"))  # --wait blocks until the healthcheck (pg_isready) passes
    pg = {"DATABASE_URL": pg_url()}
    run([py(), "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"], env=pg)
    run([py(), "scripts/seed.py"], env=pg)
    pw = env_value("POSTGRES_PASSWORD", "calibrada")
    url = pg["DATABASE_URL"] if pw == "calibrada" else pg["DATABASE_URL"].replace(f":{pw}@", ":<POSTGRES_PASSWORD>@")
    print(f"\nPostgres + pgvector is up and seeded: {url}\n"
          f"  API on it, with the scheduler:  DATABASE_URL={url} SCHEDULER_ENABLED=true python scripts/dev.py api\n"
          f"  Tests on it (own _test db):     TEST_DATABASE_URL={url}_test python scripts/dev.py test\n"
          "  Stop it (data is kept):         python scripts/dev.py down")


# Local development runs in dev mode (the Lab, per-scorer numbers, raw posting text) with email + password sign-in
# and demo sign-in on. The server's defaults are off. A value set in the shell (or .env for DEMO_LOGIN) wins, e.g.
# `DEV_MODE=false python scripts/dev.py api` to see what users see. Local runs and the Playwright e2e suite rely
# on demo sign-in ("Continue as Ana").
DEV_ENV = {"DEV_MODE": os.environ.get("DEV_MODE", "true"),
           "PASSWORD_LOGIN": os.environ.get("PASSWORD_LOGIN", "true"),
           "DEMO_LOGIN": env_value("DEMO_LOGIN", "true")}


def api() -> None:
    run([py(), "-m", "uvicorn", "backend.app.main:app", "--reload", "--port", "8000",
         "--reload-dir", "backend", "--reload-dir", "ai", "--reload-dir", "ml", "--reload-dir", "ingest"], env=DEV_ENV)


def web() -> None:
    run([npm(), "run", "dev"], cwd=FRONTEND)


def dev() -> None:
    procs = [subprocess.Popen([py(), "-m", "uvicorn", "backend.app.main:app", "--reload", "--port", "8000"], cwd=ROOT,
                              env={**os.environ, **DEV_ENV}),
             subprocess.Popen([npm(), "run", "dev"], cwd=FRONTEND)]
    print("API http://localhost:8000/docs   Web http://localhost:5173   (Ctrl+C to stop)")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


def lint_imports() -> str:
    """import-linter's command, installed next to the venv's python by requirements-dev.txt."""
    return str(Path(py()).parent / ("lint-imports.exe" if IS_WIN else "lint-imports"))


def test() -> None:
    run([py(), "-m", "ruff", "check", "."])
    run([lint_imports()])  # layer rules in pyproject.toml [tool.importlinter]
    run([py(), "-m", "pytest", *sys.argv[2:]])


def arch() -> None:
    """The architecture guard (docs/ARCHITECTURE.md "Where shared code lives"): fails on a Python layer violation
    or on any copied block of 5+ lines / 50+ tokens in Python or TypeScript (jscpd: `npm run dup` in frontend/,
    settings in .jscpd.json). Fix a clone by moving the code to the module the table names, not by raising the
    threshold."""
    run([lint_imports()])
    if not (FRONTEND / "node_modules" / ".bin").exists():
        sys.exit("frontend/node_modules missing. Run: cd frontend && npm ci")
    run([npm(), "run", "dup"], cwd=FRONTEND)


def eval_() -> None:
    run([py(), "-m", "evals.run", *sys.argv[2:]])
    run([py(), "-m", "evals.report"])


def exp() -> None:
    run([py(), "-m", "evals.experiments", *sys.argv[2:]])


def agree() -> None:
    run([py(), "-m", "evals.agreement", *sys.argv[2:]])


def zoo() -> None:
    run([py(), "-m", "evals.model_zoo", *sys.argv[2:]])


def sweep() -> None:
    run([py(), "-m", "evals.threshold_sweep", *sys.argv[2:]])


def crossdomain() -> None:
    run([py(), "-m", "evals.crossdomain", *sys.argv[2:]])


def grid() -> None:
    run([py(), "-m", "evals.grid_search", *sys.argv[2:]])


def backfill() -> None:
    run([py(), "-m", "evals.mlflow_backfill", *sys.argv[2:]])


def train() -> None:
    run([py(), "-m", "ml.train", *sys.argv[2:]])


def doctor() -> None:
    run([py() if VPY.exists() else sys.executable, "scripts/doctor.py"], check=False)


COMMANDS = {
    "up": up, "down": down, "logs": logs, "setup": setup, "doctor": doctor, "db": db, "seed": seed,
    "up-pg": up_pg, "api": api, "web": web, "dev": dev, "test": test, "arch": arch, "eval": eval_, "exp": exp,
    "train": train,
    "agree": agree, "zoo": zoo, "sweep": sweep, "grid": grid, "backfill": backfill,
    "crossdomain": crossdomain,
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    try:
        COMMANDS[sys.argv[1]]()
    except subprocess.CalledProcessError as e:
        sys.exit(e.returncode)
