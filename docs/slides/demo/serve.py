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
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import shutil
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


def api_env(db: Path) -> dict:
    """Environment for the demo API: its own SQLite file and the offline fake providers."""
    env = dict(os.environ)
    env.update({
        "DATABASE_URL": f"sqlite:///{db.as_posix()}",
        "LLM_PROVIDER": "fake",
        "JUDGE_PROVIDER": "fake",
        "EMBED_PROVIDER": "fake",
        "SCHEDULER_ENABLED": "false",
        "INGEST_LIVE": "false",
        "DEMO_LOGIN": "true",
        "SLACK_WEBHOOK_URL": "",
        "GOOGLE_CLIENT_ID": "",  # no Google button: the login page would load a script from google.com
    })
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
    TEMPLATE_DB.unlink(missing_ok=True)
    env = api_env(TEMPLATE_DB)
    py = venv_python()
    print("seeding the demo database ...", flush=True)
    subprocess.run([py, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"], cwd=ROOT, env=env,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([py, "scripts/seed.py"], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)
    # Demo-only posting with a requirement Ana has not answered (docs/slides/demo/seed_demo.py).
    subprocess.run([py, str(Path(__file__).resolve().parent / "seed_demo.py")], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)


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

    def start(self) -> None:
        shutil.copyfile(TEMPLATE_DB, LIVE_DB)
        out = open(self.log, "ab")
        self.proc = subprocess.Popen(
            [venv_python(), "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=ROOT, env=api_env(LIVE_DB), stdout=out, stderr=subprocess.STDOUT)
        for _ in range(150):
            if self.healthy():
                return
            if self.proc.poll() is not None:
                sys.exit(f"the demo API exited; see {self.log}")
            time.sleep(0.1)
        sys.exit(f"the demo API did not answer /health in 15 s; see {self.log}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def reset(self) -> float:
        with self.lock:
            t = time.time()
            self.stop()
            self.start()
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
                secs = api.reset()
                msg = json.dumps({"ok": True, "seconds": round(secs, 2)}).encode()
                self.send_response(200)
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
    args = ap.parse_args()
    if args.root:
        set_root(args.root.resolve())

    if not args.no_build:
        build_frontend()
    if not (DIST / "index.html").exists():
        sys.exit("frontend/dist is missing: run without --no-build.")
    make_template()
    api = Api(args.api_port, VAR / "deck-demo-api.log")
    print(f"starting the demo API on :{args.api_port} (fake providers, log in var/deck-demo-api.log) ...", flush=True)
    api.start()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(api))
    base = f"http://localhost:{args.port}"
    print(f"\n  deck:  {base}/slides/deck.html   (the Live demo slide embeds the app)\n"
          f"  app:   {base}/\n  Ctrl+C to stop.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        api.stop()


if __name__ == "__main__":
    main()
