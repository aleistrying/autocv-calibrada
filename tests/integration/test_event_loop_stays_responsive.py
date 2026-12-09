"""A slow LLM/fetch/embedding call in an upload or analyze route must not freeze the server (one uvicorn worker):
/health answers while the slow request is still running."""

import asyncio
import time

import httpx

from backend.app.main import app

SLOW = 1.0


async def _health_during(slow_call):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        begun = time.perf_counter()
        slow = asyncio.create_task(slow_call(c))
        await asyncio.sleep(0.2)  # the slow request is now inside its blocking call
        start = time.perf_counter()
        health = await c.get("/health")
        health_took = time.perf_counter() - start
        slow_resp = await slow
        return health, health_took, slow_resp, time.perf_counter() - begun


def test_cv_upload_does_not_block_health(client, ana, monkeypatch):
    def slow_extract(text, session=None):
        time.sleep(SLOW)
        return [], {}

    monkeypatch.setattr("ai.extract.extract_facts", slow_extract)
    monkeypatch.setattr("backend.app.services.profile.extract_text", lambda data, ext: ("Python developer", 1))

    def upload(c):
        return c.post("/v1/profile/cv", headers=ana, files={"file": ("cv.pdf", b"%PDF-1.4 x", "application/pdf")})

    health, health_took, resp, total = asyncio.run(_health_during(upload))
    assert resp.status_code == 201, resp.text
    assert health.status_code == 200
    assert health_took < SLOW / 2 and total >= SLOW


def test_analyze_source_does_not_block_health(client, ana, monkeypatch):
    from backend.app.routers import analyze as route

    real = route.analyze_private

    def slow_analyze(*args, **kwargs):
        time.sleep(SLOW)
        return real(*args, **kwargs)

    monkeypatch.setattr(route, "analyze_private", slow_analyze)

    def check(c):
        return c.post("/v1/analyze/source", headers=ana,
                      data={"text": "Data Analyst. We need Python and SQL skills for reporting work."})

    health, health_took, resp, total = asyncio.run(_health_during(check))
    assert resp.status_code == 201, resp.text
    assert health.status_code == 200
    assert health_took < SLOW / 2 and total >= SLOW
