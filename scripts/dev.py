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
                                    --real-ai: Claude (or any real model) + fastembed; run it through the
                                    wrapper that exports the key, e.g.  <wrapper> python scripts/dev.py api --real-ai
    python scripts/dev.py web       Vite on http://localhost:5173
    python scripts/dev.py dev       api + web together (Ctrl+C stops both); --real-ai as for api
    python scripts/dev.py reembed   rebuild stored vectors with the current embedder (--real-ai: fastembed)
    python scripts/dev.py test      ruff + Python layer rules (import-linter) + pytest
    python scripts/dev.py arch      architecture guard: Python layer rules + copy-paste detector (jscpd, Python + TS)
    python scripts/dev.py eval      run every eval suite with fake providers, then print the report
    python scripts/dev.py exp       experiments vs their baseline: --list, --id X01 or --ready (evals/experiments.py)
    python scripts/dev.py train     train the learned scorer from data/labels
    python scripts/dev.py agree     AutoCV fit vs one person's own ratings: agree --email E --ratings PATH
    python scripts/dev.py zoo       compare ML models on the learned scorer's features (evals/model_zoo.py)
    python scripts/dev.py shap      SHAP explainability of the trained models and the formula (evals/explain_shap.py)
    python scripts/dev.py x25       learned scorer on human labels vs rule-made examples (evals/train_human.py)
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


def reembed() -> None:
    env = real_ai_env() if "--real-ai" in sys.argv[2:] else {}
    run([py(), "scripts/reembed.py"], env=env)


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


def real_ai_env() -> dict[str, str]:
    """`--real-ai`: a real model for CV extraction and the assistant, fastembed for embeddings. Rules, gates and the
    redaction step stay exactly as they are (CV text reaches the model only after ai/redact.py).

    The model and its key come from the environment, never from .env or the repo (AGENTS.md rule 4): start the
    command through a wrapper that exports LLM_PROVIDER, LLM_MODEL, LLM_BASE_URL and LLM_API_KEY and then runs
    it. Without them this refuses, instead of quietly running the fake. The key is checked for presence only."""
    provider, model = os.environ.get("LLM_PROVIDER", ""), os.environ.get("LLM_MODEL", "")
    base_url = os.environ.get("LLM_BASE_URL", "")
    keyless = provider in ("ollama", "cli")  # local or self-authenticating providers need no key
    if provider in ("", "fake") or not model or not (keyless or os.environ.get("LLM_API_KEY")):
        sys.exit("--real-ai: no real model in the environment (LLM_PROVIDER, LLM_MODEL and LLM_API_KEY must be set,\n"
                 "and LLM_PROVIDER not 'fake'). Start the command through your key wrapper, which exports them:\n"
                 "    <wrapper> python scripts/dev.py api --real-ai\n"
                 "Never put the key in .env or the repo. Without --real-ai the API runs the offline fake.")
    probe = subprocess.run([py(), "-c", "import fastembed"], capture_output=True)
    if probe.returncode != 0:
        sys.exit("--real-ai: fastembed is not installed. Run: .venv/bin/pip install -r requirements-extras.txt")
    env = {"EMBED_PROVIDER": "fastembed", "LLM_FAKE_WITHOUT_KEY": "false"}
    if "anthropic.com" in base_url:  # Anthropic's OpenAI-compatible endpoint takes neither (backend/app/config.py)
        env.setdefault("LLM_JSON_MODE", os.environ.get("LLM_JSON_MODE", "false"))
        env.setdefault("LLM_SEND_TEMPERATURE", os.environ.get("LLM_SEND_TEMPERATURE", "false"))
    host = base_url.split("//", 1)[-1].split("/", 1)[0] or "-"
    print(f"real AI: {model} ({provider} at {host}) reads CVs and answers the assistant; embeddings: fastembed.\n"
          "         CV text is redacted before every call; prompts and CV text are never logged.\n"
          "         Vectors stored earlier with another embedder: run `python scripts/dev.py reembed --real-ai` once.",
          flush=True)
    return env


def mode_env() -> dict[str, str]:
    """DEV_ENV plus, with --real-ai on the command line, the real-model settings; prints the active mode."""
    if "--real-ai" in sys.argv[2:]:
        sys.argv.remove("--real-ai")
        return {**DEV_ENV, **real_ai_env()}
    print("AI: offline fake (LLM_PROVIDER and EMBED_PROVIDER from .env). Real AI: add --real-ai.", flush=True)
    return DEV_ENV


def api() -> None:
    run([py(), "-m", "uvicorn", "backend.app.main:app", "--reload", "--port", "8000",
         "--reload-dir", "backend", "--reload-dir", "ai", "--reload-dir", "ml", "--reload-dir", "ingest"],
        env=mode_env())


def web() -> None:
    run([npm(), "run", "dev"], cwd=FRONTEND)


def dev() -> None:
    procs = [subprocess.Popen([py(), "-m", "uvicorn", "backend.app.main:app", "--reload", "--port", "8000"], cwd=ROOT,
                              env={**os.environ, **mode_env()}),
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


def shap() -> None:
    run([py(), "-m", "evals.explain_shap", *sys.argv[2:]])


def zoo() -> None:
    run([py(), "-m", "evals.model_zoo", *sys.argv[2:]])


def x25() -> None:
    run([py(), "-m", "evals.train_human", *sys.argv[2:]])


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
    "train": train, "reembed": reembed,
    "agree": agree, "shap": shap, "zoo": zoo, "x25": x25, "sweep": sweep, "grid": grid, "backfill": backfill,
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
