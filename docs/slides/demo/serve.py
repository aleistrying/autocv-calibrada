"""Serve the slide deck and the running app from ONE origin, so the "Live demo" slide can embed the app
and drive it (the auto demo injects docs/slides/demo/autodemo.js into the app's iframe, which the browser
only allows when the deck and the app share an origin).

    python3 docs/slides/demo/serve.py            then open  http://localhost:8765/slides/deck.html#6

What it does, in order:
  1. builds the frontend (npm run build -> frontend/dist), unless --no-build;
  2. creates a demo database of its own, var/deck-demo-template.db (migrations + demo users + fixture
     catalog + the demo-only posting from seed_demo.py), so the demo never touches var/calibrada.db;
  3. starts the API on --api-port (default 8010) with the fake LLM and embeddings, no scheduler, no
     network, on a fresh copy of that template (var/deck-demo.db);
  4. serves on --port (default 8765):
       /slides/...        the deck (docs/slides/)
       /v1/..., /health   proxied to the API
       POST /demo/reset   restarts the API on a fresh copy of the template (the auto demo calls this first,
                          so every run starts from the same state)
       anything else      the built app, with index.html as the fallback for client-side routes.

Plain standard library: no Vite, no websockets, nothing to reload mid-talk. Ctrl+C stops everything.

--real-ai (opt-in; the offline fake stays the default, so the live demo never depends on the venue's network)
uses the real model the environment names for CV extraction and the assistant, and fastembed for embeddings
(EMBED_PROVIDER=bedrock_titan selects Titan V2 instead; the demo database is seeded with it too, so stored
and query vectors match). The key is never read from .env:
start this through the wrapper that exports LLM_PROVIDER, LLM_MODEL, LLM_BASE_URL and LLM_API_KEY, e.g.
    <wrapper> python3 docs/slides/demo/serve.py --real-ai
Without them it refuses. Amazon Bedrock needs no key (credentials from the AWS chain: AWS_PROFILE locally, the
instance role on EC2): AWS_PROFILE=<profile> LLM_PROVIDER=bedrock LLM_MODEL=<id> BEDROCK_REGION=<region>
python3 docs/slides/demo/serve.py --real-ai. CV text still reaches the model only after ai/redact.py.

--db postgres (opt-in; SQLite stays the default) runs the same demo on the production stack: the compose
Postgres + pgvector container (started if needed, and left running), a template database
deck_demo_template_<api-port> seeded the same way, and the live database deck_demo_<api-port> recreated from
it on every reset (CREATE DATABASE ... TEMPLATE, about as fast as the file copy). The scheduler is on in this
mode, so /health reports it running; INGEST_LIVE stays false, so a scheduled run only re-reads the fixtures.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
SLIDES = ROOT / "docs" / "slides"
DIST = ROOT / "frontend" / "dist"
VAR = ROOT / "var"
TEMPLATE_DB = VAR / "deck-demo-template.db"
LIVE_DB = VAR / "deck-demo.db"
# --db postgres: server URL without a database name, and the two database names (set in main()).
PG = {"on": False, "server": "postgresql+psycopg://calibrada:calibrada@localhost:5432", "template": "", "live": ""}


def set_root(root: Path) -> None:
    global ROOT, DIST, VAR, TEMPLATE_DB, LIVE_DB
    ROOT, DIST, VAR = root, root / "frontend" / "dist", root / "var"
    TEMPLATE_DB, LIVE_DB = VAR / "deck-demo-template.db", VAR / "deck-demo.db"


def venv_python() -> str:
    """The repo's .venv interpreter (it has the backend's dependencies), else the current one."""
    for rel in (".venv/bin/python", ".venv/Scripts/python.exe"):
        if (ROOT / rel).exists():
            return str(ROOT / rel)
    return sys.executable


def db_url(which: str) -> str:
    """DATABASE_URL for the "template" or the "live" demo database, SQLite file or Postgres database."""
    if PG["on"]:
        return f"{PG['server']}/{PG[which]}"
    return f"sqlite:///{(TEMPLATE_DB if which == 'template' else LIVE_DB).as_posix()}"


def pg_admin(*statements: str) -> None:
    """Run CREATE/DROP DATABASE statements on the server's maintenance database (in the .venv, which has psycopg)."""
    code = ("import sys; from sqlalchemy import create_engine, text\n"
            "e = create_engine(sys.argv[1], isolation_level='AUTOCOMMIT')\n"
            "with e.connect() as c:\n"
            "    for s in sys.argv[2:]: c.execute(text(s))\n")
    subprocess.run([venv_python(), "-c", code, f"{PG['server']}/postgres", *statements], cwd=ROOT, check=True)


def start_postgres() -> None:
    """The compose db service (pgvector/pgvector:pg16) up and healthy; a no-op when it already runs."""
    if not shutil.which("docker"):
        sys.exit("--db postgres needs Docker (the compose db service), or a Postgres at --pg-url.")
    env_file = ROOT / ".env" if (ROOT / ".env").exists() else ROOT / ".env.example"
    print("starting Postgres + pgvector (docker compose db) ...", flush=True)
    subprocess.run(["docker", "compose", "-f", str(ROOT / "infra" / "docker-compose.yml"), "--env-file",
                    str(env_file), "up", "-d", "--wait", "db"], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


GOOGLE = {"off": False}
REAL_AI = {"on": False}  # --real-ai: the environment's real model + fastembed instead of the fake providers


def check_real_ai() -> str:
    """Refuse --real-ai without a real model in the environment; return the one-line description to print.
    The key is checked for presence only, never read into anything that prints."""
    provider, model = os.environ.get("LLM_PROVIDER", ""), os.environ.get("LLM_MODEL", "")
    keyless = provider in ("ollama", "cli", "bedrock")  # bedrock: credentials come from the AWS chain, not a key
    if provider in ("", "fake") or not model or not (keyless or os.environ.get("LLM_API_KEY")):
        sys.exit("--real-ai: no real model in the environment (LLM_PROVIDER, LLM_MODEL, LLM_API_KEY).\n"
                 "Start it through your key wrapper:  <wrapper> python3 docs/slides/demo/serve.py --real-ai\n"
                 "Amazon Bedrock needs no key:  AWS_PROFILE=<profile> LLM_PROVIDER=bedrock LLM_MODEL=<id> "
                 "BEDROCK_REGION=<region> python3 docs/slides/demo/serve.py --real-ai\n"
                 "Without --real-ai the demo runs offline on the fake providers.")
    embedder = embed_provider()
    if provider == "bedrock":
        where = f"{os.environ.get('BEDROCK_REGION') or 'ca-central-1'}, AWS credential chain"
        if not (os.environ.get("AWS_PROFILE") or os.environ.get("AWS_ACCESS_KEY_ID")
                or os.environ.get("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI") or os.path.exists(
                    os.path.expanduser("~/.aws/config"))):
            print("note: no AWS_PROFILE or credentials in the environment; on EC2 the instance role is used.",
                  flush=True)
        return f"real AI: {model} (bedrock, {where}), {embedder} embeddings"
    host = os.environ.get("LLM_BASE_URL", "").split("//", 1)[-1].split("/", 1)[0] or "-"
    return f"real AI: {model} ({provider} at {host}), {embedder} embeddings"


def embed_provider() -> str:
    """The embedder --real-ai uses: EMBED_PROVIDER when it names a real one (fastembed, bedrock_titan), else
    fastembed. The seeded demo database and the API use the same one, so stored and query vectors match."""
    chosen = os.environ.get("EMBED_PROVIDER", "")
    return chosen if chosen in ("fastembed", "bedrock_titan") else "fastembed"


def env_file_value(name: str) -> str:
    """Read one variable from the repo's .env as plain text, without executing the file."""
    path = ROOT / ".env"
    if not path.exists():
        return ""
    for line in path.read_text().splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def api_env(url: str) -> dict:
    """Environment for the demo API: its own database and the offline fake providers (--real-ai: the environment's
    model and fastembed)."""
    env = dict(os.environ)
    if REAL_AI["on"]:
        env.update({"EMBED_PROVIDER": embed_provider(), "LLM_FAKE_WITHOUT_KEY": "false"})
        if "anthropic.com" in env.get("LLM_BASE_URL", ""):  # its OpenAI-compatible endpoint takes neither
            env.setdefault("LLM_JSON_MODE", "false")
            env.setdefault("LLM_SEND_TEMPERATURE", "false")
    else:
        env.update({"LLM_PROVIDER": "fake", "JUDGE_PROVIDER": "fake", "EMBED_PROVIDER": "fake"})
    env.update({
        "DATABASE_URL": url,
        "SCHEDULER_ENABLED": "false",
        "INGEST_LIVE": "false",
        "DEMO_LOGIN": "true",
        "PASSWORD_LOGIN": "true",  # the login page's email + password form works in the demo
        "SLACK_WEBHOOK_URL": "",
        # Google button only when the repo's .env has a client ID and --no-google is not passed
        # (its script loads from google.com).
        "GOOGLE_CLIENT_ID": "" if GOOGLE["off"] else env_file_value("GOOGLE_CLIENT_ID"),
    })
    if PG["on"]:
        env["SCHEDULER_ENABLED"] = "true"  # the production stack includes the scheduler; fixtures only (INGEST_LIVE)
    return env


def build_frontend() -> None:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if not npm:
        sys.exit("npm not found: install Node 22, or pass --no-build to use the existing frontend/dist.")
    print("building the frontend (npm run build) ...", flush=True)
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True, stdout=subprocess.DEVNULL)


def make_template() -> None:
    """Fresh database with migrations, Ana and Ben, and the fixture catalog (about 3 s)."""
    VAR.mkdir(exist_ok=True)
    if PG["on"]:
        pg_admin(f'DROP DATABASE IF EXISTS "{PG["template"]}" WITH (FORCE)', f'CREATE DATABASE "{PG["template"]}"')
    else:
        TEMPLATE_DB.unlink(missing_ok=True)
    env = api_env(db_url("template"))
    env["SCHEDULER_ENABLED"] = "false"
    # Seeding never calls a paid model, even with --real-ai: the fixtures carry their requirements, and the fake
    # stands in for any posting that does not. Only the embedder follows --real-ai, so the vectors match the API's.
    env.update({"LLM_PROVIDER": "fake", "JUDGE_PROVIDER": "fake"})
    py = venv_python()
    print("seeding the demo database ...", flush=True)
    subprocess.run([py, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"], cwd=ROOT, env=env,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([py, "scripts/seed.py"], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)
    # Demo-only posting with a requirement Ana has not answered (docs/slides/demo/seed_demo.py).
    subprocess.run([py, str(Path(__file__).resolve().parent / "seed_demo.py")], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)  # noqa: E501


class ApiError(RuntimeError):
    """The demo API could not be (re)started."""


class Api:
    """The demo API as a child process. reset() = stop, copy the template over the live DB, start."""

    def __init__(self, port: int, log: Path):
        self.port, self.log, self.proc = port, log, None
        self.lock = threading.Lock()

    def healthy(self) -> bool:
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=1)
            c.request("GET", "/health")
            return c.getresponse().status == 200
        except OSError:
            return False

    def start(self, wait: float = 15.0) -> None:
        """Start the API and return once it answers /health. Raises ApiError when it cannot.

        A RuntimeError, not sys.exit: reset() runs inside a request thread, where SystemExit only kills that
        thread, so the browser saw the connection close with no answer (net::ERR_EMPTY_RESPONSE).
        """
        # An API left over from an earlier run (e.g. a serve.py killed with SIGTERM before that was handled) would
        # answer /health on this port, so the new one would fail to bind unnoticed and the deck would show old code.
        if self.healthy():
            raise ApiError(f"port {self.port} already has an API answering /health (a leftover demo API?). "
                           f"Stop it first, e.g.: kill $(lsof -t -i :{self.port})")
        if PG["on"]:  # a fresh copy of the template database; the old API is stopped, so nothing holds it
            pg_admin(f'DROP DATABASE IF EXISTS "{PG["live"]}" WITH (FORCE)',
                     f'CREATE DATABASE "{PG["live"]}" TEMPLATE "{PG["template"]}"')
        else:
            shutil.copyfile(TEMPLATE_DB, LIVE_DB)
        out = open(self.log, "ab")
        self.proc = subprocess.Popen(
            [venv_python(), "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=ROOT, env=api_env(db_url("live")), stdout=out, stderr=subprocess.STDOUT)
        deadline = time.time() + wait
        while time.time() < deadline:
            if self.healthy():
                return
            if self.proc.poll() is not None:
                raise ApiError(f"the demo API exited; see {self.log}")
            time.sleep(0.1)
        raise ApiError(f"the demo API did not answer /health in {wait:.0f} s; see {self.log}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def reset(self) -> float:
        """Stop, copy the template, start; returns only once the fresh API answers /health.

        The budget is longer than at launch: a reset happens while the browser is busy with the deck, and the
        API's cold start (imports + SQLite copy) has been seen past 15 s under that load.
        """
        with self.lock:
            t = time.time()
            self.stop()
            self.start(wait=60.0)
            return time.time() - t


def make_handler(api: Api):
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep the console quiet: only errors
            if len(args) > 1 and str(args[1]).startswith(("4", "5")) and str(args[1]) != "404":
                super().log_message(fmt, *args)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            if not self.path.startswith(("/v1/", "/health")):
                self.send_header("Accept-Ranges", "bytes")
            super().end_headers()

        def _proxy(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection")}
            with api.lock:  # a request that arrives during /demo/reset waits for the fresh API, never 502s
                pass
            try:
                c = http.client.HTTPConnection("127.0.0.1", api.port, timeout=120)
                c.request(self.command, self.path, body=body, headers=headers)
                r = c.getresponse()
                data = r.read()
            except OSError as e:
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                msg = json.dumps({"code": "demo_api_down", "message": f"demo API unreachable: {e}"}).encode()
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)
                return
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("transfer-encoding", "connection", "content-length", "server", "date"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _route(self):
            path = urlsplit(self.path).path
            if path.startswith("/v1/") or path == "/health":
                return self._proxy()
            if path == "/demo/reset" and self.command == "POST":
                try:
                    secs = api.reset()
                    status, msg = 200, json.dumps({"ok": True, "seconds": round(secs, 2)}).encode()
                    print(f"demo reset: {secs:.1f} s", flush=True)
                except ApiError as e:  # answer with the reason instead of dropping the connection
                    status, msg = 503, json.dumps({"ok": False, "code": "demo_reset_failed", "message": str(e)}).encode()  # noqa: E501
                    print(f"demo reset FAILED: {e}", flush=True)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)
                return
            if self.command not in ("GET", "HEAD"):
                return self.send_error(405)
            if path == "/slides" or path.startswith("/slides/"):
                self.directory = str(SLIDES)
                self.path = self.path[len("/slides"):] or "/"
            else:
                self.directory = str(DIST)
                if not (DIST / path.lstrip("/")).is_file():
                    self.path = "/index.html"  # client-side route
            if self.command == "GET" and self.headers.get("Range", "").startswith("bytes="):
                return self._ranged()
            return super().do_GET() if self.command == "GET" else super().do_HEAD()

        def _ranged(self):
            """Byte ranges (206), so the browser can seek in the backup video."""
            path = Path(self.translate_path(self.path))
            if not path.is_file():
                return self.send_error(404)
            size = path.stat().st_size
            start_s, _, end_s = self.headers["Range"][6:].split(",")[0].partition("-")
            try:
                start = int(start_s) if start_s else max(0, size - int(end_s))
                end = min(int(end_s), size - 1) if start_s and end_s else size - 1
            except ValueError:
                return self.send_error(400)
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(str(path)))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(left, 1 << 16))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(chunk)

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = _route

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--api-port", type=int, default=8010)
    ap.add_argument("--no-build", action="store_true", help="use the existing frontend/dist")
    ap.add_argument("--root", type=Path, help="run the app (backend, frontend, var/) from another checkout of the "
                    "repo, e.g. a worktree of a branch; the deck is still served from this one")
    ap.add_argument("--db", choices=["sqlite", "postgres"], default="sqlite",
                    help="sqlite (default): a file in var/. postgres: the compose Postgres + pgvector container")
    ap.add_argument("--pg-url", default=PG["server"], help="with --db postgres: the server, without a database name")
    ap.add_argument("--no-google", action="store_true", help="hide the Google button even if .env has GOOGLE_CLIENT_ID")
    ap.add_argument("--real-ai", action="store_true", help="the real model the environment names (start through the "
                    "key wrapper) + fastembed, instead of the offline fake providers")
    args = ap.parse_args()
    GOOGLE["off"] = args.no_google
    mode = "fake providers"
    if args.real_ai:
        REAL_AI["on"] = True
        mode = check_real_ai()
    if args.root:
        set_root(args.root.resolve())
    if args.db == "postgres":
        PG.update(on=True, server=args.pg_url.rstrip("/"), template=f"deck_demo_template_{args.api_port}",
                  live=f"deck_demo_{args.api_port}")
        if args.pg_url == ap.get_default("pg_url"):
            start_postgres()

    if not args.no_build:
        build_frontend()
    if not (DIST / "index.html").exists():
        sys.exit("frontend/dist is missing: run without --no-build.")
    make_template()
    api = Api(args.api_port, VAR / "deck-demo-api.log")
    where = f"Postgres database {PG['live']}" if PG["on"] else "SQLite var/deck-demo.db"
    print(f"starting the demo API on :{args.api_port} ({where}, {mode}, log in var/deck-demo-api.log) ...",
          flush=True)
    try:
        api.start()
    except ApiError as e:
        sys.exit(str(e))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(api))
    base = f"http://localhost:{args.port}"
    print(f"\n  deck:  {base}/slides/deck.html   (the Live demo slide embeds the app)\n"
          f"  app:   {base}/\n  Ctrl+C to stop.\n", flush=True)
    # `kill` (SIGTERM) stops the deck the same way as Ctrl+C, so the demo API is always stopped with it.
    def on_sigterm(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_sigterm)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        api.stop()


if __name__ == "__main__":
    main()
