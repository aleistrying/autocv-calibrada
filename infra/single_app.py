"""One-process app for free hosts that run a single container on a single port (Render, Koyeb, ...).

The normal deployment puts Caddy in front of two containers (api + web). A free web service gives us one
container, so here the API also serves the built React app from WEB_DIST (default /app/web):
- every API route keeps working exactly as in backend.app.main;
- /assets/* are the hashed Vite files;
- any other path returns index.html, so client-side routes such as /radar load on refresh.

Run: uvicorn infra.single_app:app   (infra/Dockerfile.single does it through infra/api-entrypoint.sh)
"""

import os
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.main import app

WEB_DIST = Path(os.environ.get("WEB_DIST", "/app/web"))
API_PREFIXES = ("/v1/", "/health", "/docs", "/openapi.json")

if (WEB_DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        """A real file in the build (favicon, images) or the SPA's index.html for client-side routes."""
        if ("/" + path).startswith(API_PREFIXES):
            from backend.app.errors import AppError

            raise AppError(404, "not_found", "Not found.")
        file = (WEB_DIST / path).resolve()
        if path and file.is_file() and WEB_DIST.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})
