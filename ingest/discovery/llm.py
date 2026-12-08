"""The local open model (Ollama on this machine) as a plain `prompt -> text` function, plus a fake for tests.

Discovery calls the model for two things: proposing employers for a role in an area, and classifying a web page
that has no JSON-LD. Nothing private goes in: the prompts hold a role, a city and public web-page text. No paid
API is used; the model runs locally (default qwen2.5:7b-instruct, about 4.7 GB of GPU memory).
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx

DEFAULT_MODEL = "qwen2.5:7b"
OLLAMA_URL = "http://localhost:11434/api/chat"


def ollama(model: str = DEFAULT_MODEL, url: str = OLLAMA_URL, timeout_s: float = 180.0,
           calls: list | None = None) -> Callable[[str], str]:
    """A function that sends one user message and returns the reply text (JSON mode, temperature 0).
    `calls`, when given, receives one {"seconds", "prompt_chars", "reply_chars"} entry per call. A timeout or an
    Ollama error gives "{}" (recorded with its error type), so a busy model never stops a run."""

    def ask(prompt: str) -> str:
        try:
            return _ask(prompt)
        except (httpx.HTTPError, ValueError) as e:  # a busy or stopped Ollama: no answer, the run goes on
            if calls is not None:
                calls.append({"seconds": 0.0, "prompt_chars": len(prompt), "reply_chars": 0,
                              "error": type(e).__name__})
            return "{}"

    def _ask(prompt: str) -> str:
        body = {"model": model, "stream": False, "format": "json", "keep_alive": "10m",
                "options": {"temperature": 0, "num_ctx": 4096},
                "messages": [{"role": "user", "content": prompt}]}
        resp = httpx.post(url, json=body, timeout=timeout_s)
        resp.raise_for_status()
        data = resp.json()
        text = (data.get("message") or {}).get("content") or ""
        if calls is not None:
            calls.append({"seconds": round((data.get("total_duration") or 0) / 1e9, 2),
                          "prompt_chars": len(prompt), "reply_chars": len(text)})
        return text

    return ask


def fake(answers: dict[str, object] | None = None) -> Callable[[str], str]:
    """A deterministic stand-in: returns the JSON of the first answer whose key appears in the prompt, else {}."""
    answers = answers or {}

    def ask(prompt: str) -> str:
        for key, value in answers.items():
            if key in prompt:
                return json.dumps(value)
        return "{}"

    return ask


def cached(ask: Callable[[str], str], path, model: str = "") -> Callable[[str], str]:
    """`ask` with its answers kept in a JSON file (prompt hash -> reply), so two runs that are compared (headless
    off and on) get the same employer proposals and the model is asked once. Empty replies are not kept."""
    import hashlib
    from pathlib import Path

    path = Path(path)
    store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def run(prompt: str) -> str:
        key = hashlib.sha256(f"{model}\n{prompt}".encode()).hexdigest()
        if key not in store:
            reply = ask(prompt)
            if reply in ("", "{}"):
                return reply
            store[key] = reply
            path.write_text(json.dumps(store, indent=1), encoding="utf-8")
        return store[key]

    return run
