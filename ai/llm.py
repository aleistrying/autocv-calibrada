"""LLM providers behind one interface, plus caching, JSON validation and metadata-only logging.

Use `complete_json(...)` from feature code. It:
  1. builds the request from a versioned prompt file,
  2. returns a cached answer when the same input was seen before (`LLM_CACHE=off` disables it),
  3. strips Qwen3 `<think>...</think>` blocks and code fences, parses JSON, validates it with Pydantic,
  4. retries once with the validation error, then raises `LLMError`,
  5. logs metadata (never prompt text) to the `llm_calls` table.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shlex
import subprocess
import time
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from ai.contracts import LLMError, LLMRequest, LLMResponse
from ai.prompts import load as load_prompt
from backend.app.config import get_settings
from backend.app.observability import log_event, log_http

log = logging.getLogger("calibrada.llm")
T = TypeVar("T", bound=BaseModel)

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_ANSWER_LINE = re.compile(r"^[ \t]*(?:\{|```)", re.M)  # a line where the JSON answer (or its fence) starts
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.M)


# ---------------------------------------------------------------- text helpers
def strip_think(text: str) -> str:
    """Remove Qwen3-style reasoning blocks, including a cut-off or never-closed one."""
    text = _THINK.sub("", text)
    if "</think>" in text.lower():  # opening tag was cut off by the provider
        text = re.split(r"</think>", text, maxsplit=1, flags=re.I)[1]
    if "<think>" in text.lower():  # opened but never closed: reasoning runs until the answer starts a line
        before, after = re.split(r"<think>", text, maxsplit=1, flags=re.I)
        start = _ANSWER_LINE.search(after)
        text = before + (after[start.start():] if start else after)
    return text.strip()


def extract_json(text: str) -> dict:
    """Parse the first JSON object in a model reply (tolerates prose and ``` fences around it)."""
    cleaned = _FENCE.sub("", strip_think(text)).strip()
    try:
        value = json.loads(cleaned)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in reply")
    value = json.loads(cleaned[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("reply JSON is not an object")
    return value


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def short_error(e: Exception) -> str:
    """One line describing why a reply was rejected: field paths and messages only, never the reply text."""
    if isinstance(e, ValidationError):
        parts = [f"{'.'.join(str(x) for x in err['loc']) or 'root'}: {err['msg']}" for err in e.errors()[:3]]
        return "; ".join(parts)[:200]
    return str(e).splitlines()[0][:200] if str(e) else type(e).__name__


# ---------------------------------------------------------------- providers
def _log_provider_http(name: str, base_url: str, response, start: float, error: Exception | None = None) -> None:
    """http.outbound for a provider call: host, status, time. Never the body (it holds the prompt)."""
    from urllib.parse import urlsplit

    log_http(f"llm:{name}", urlsplit(base_url).hostname or "-", getattr(response, "status_code", None),
             (time.perf_counter() - start) * 1000, error)


def _post_json(name: str, base_url: str, url: str, body: dict, timeout: float,
               headers: dict | None = None) -> tuple[dict, float]:
    """POST `body` as JSON and return (parsed reply, time the call started). Every failure becomes an LLMError that
    carries no reply body: error bodies can echo the request (prompt text) back, and they end up in llm_calls."""
    start = time.perf_counter()
    r = None
    try:
        if headers is None:
            r = httpx.post(url, json=body, timeout=timeout)
        else:
            r = httpx.post(url, json=body, headers=headers, timeout=timeout)
        _log_provider_http(name, base_url, r, start)
        r.raise_for_status()
        data = r.json()
    except httpx.HTTPStatusError as e:
        raise LLMError(f"{name}: HTTP {e.response.status_code}") from e  # status only, never the body
    except httpx.HTTPError as e:
        if r is None:
            _log_provider_http(name, base_url, None, start, e)
        raise LLMError(f"{name}: {type(e).__name__}: {str(e)[:120]}") from e  # e.g. connection refused
    except ValueError as e:
        raise LLMError(f"{name}: reply is not JSON") from e
    return data, start


class FakeProvider:
    """Deterministic provider for tests/CI. Routes by prompt name to rule-based answers (ai/fake_llm.py).

    `script` makes it return canned replies in order (used to test retries and think-tag stripping).
    `latency_ms` sleeps that long per call so the fake can stand in for a slow real model in timing
    experiments (X19, `LLM_FAKE_LATENCY_MS`); 0, the default, keeps tests instant.
    """

    name = "fake"

    def __init__(self, script: list[str] | None = None, model: str = "fake-rules-v1", latency_ms: int = 0):
        self.script = list(script) if script is not None else None
        self.model = model
        self.latency_ms = max(0, int(latency_ms))

    def complete(self, req: LLMRequest) -> LLMResponse:
        from ai import fake_llm

        start = time.perf_counter()
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000)
        text = self.script.pop(0) if self.script is not None else fake_llm.respond(req)
        return LLMResponse(text=text, parsed=None, provider=self.name, model=self.model,
                           input_tokens=_approx_tokens(req.system + req.user),
                           output_tokens=_approx_tokens(text),
                           latency_ms=int((time.perf_counter() - start) * 1000), cache_hit=False)


class OpenAICompatProvider:
    """Any OpenAI-compatible /chat/completions endpoint (OpenAI, Groq, Gemini, OpenRouter, Ollama...)."""

    name = "openai_compat"

    def __init__(self, base_url: str, api_key: str, model: str, timeout_s: int, json_mode: bool = True,
                 send_temperature: bool = True):
        if not base_url or not model:
            raise LLMError(f"{self.name}: set LLM_BASE_URL and LLM_MODEL in .env")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        # Not every "OpenAI-compatible" endpoint takes both: Anthropic's rejects response_format json_object and
        # temperature on newer models. Off = rely on the prompt + extract_json + one retry, as the cli provider does.
        self.json_mode = json_mode
        self.send_temperature = send_temperature
        self.timeout_s = timeout_s

    def _messages(self, req: LLMRequest) -> list[dict]:
        return [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}]

    def complete(self, req: LLMRequest) -> LLMResponse:
        body: dict = {"model": self.model, "messages": self._messages(req)}
        if self.send_temperature:
            body["temperature"] = req.temperature
        if req.json_schema is not None and self.json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key or 'none'}"}
        data, start = _post_json(self.name, self.base_url, f"{self.base_url}/chat/completions", body, self.timeout_s,
                                 headers)
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"{self.name}: unexpected reply shape (no choices[0].message)") from e
        usage = data.get("usage") or {}
        return LLMResponse(text=text, parsed=None, provider=self.name, model=self.model,
                           input_tokens=usage.get("prompt_tokens"), output_tokens=usage.get("completion_tokens"),
                           latency_ms=int((time.perf_counter() - start) * 1000), cache_hit=False)


class OllamaProvider(OpenAICompatProvider):
    """Ollama through its native /api/chat endpoint (LLM_BASE_URL may still end in /v1; it is stripped).

    Native, not OpenAI-compatible, because only the native API takes `num_ctx`. Ollama's default context is
    4096 tokens and longer prompts are cut WITHOUT an error, which silently dropped most of a long posting
    (an extraction prompt with few-shot examples is ~1.5k tokens before the posting starts).
    """

    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout_s: int, num_ctx: int = 8192, think: str = "false"):
        root = (base_url or "http://localhost:11434").rstrip("/").removesuffix("/v1")
        super().__init__(root, "ollama", model, timeout_s)
        self.num_ctx = num_ctx
        # Ollama's `think` field (LLM_THINK). "false" is the default because a thinking model (qwen3) left on
        # its own default writes thousands of reasoning tokens before the JSON: measured 9.6k characters and
        # 58 s for one short posting on qwen3:8b, and past 240 s on real postings (X12). The `/no_think` soft
        # switch below does NOT stop it on Ollama 0.16. "auto" sends nothing (the model decides).
        think = (think or "false").strip().lower()
        if think not in ("false", "true", "auto"):
            raise LLMError(f"ollama: LLM_THINK must be false, true or auto, not {think!r}")
        self.think = think

    def _messages(self, req: LLMRequest) -> list[dict]:
        msgs = super()._messages(req)
        if self.model.lower().startswith("qwen3"):
            msgs[0]["content"] += "\n/no_think"  # soft switch for servers without `think`; strip_think stays too
        return msgs

    def complete(self, req: LLMRequest) -> LLMResponse:
        body: dict = {"model": self.model, "messages": self._messages(req), "stream": False,
                      "options": {"temperature": req.temperature, "num_ctx": self.num_ctx}}
        if req.json_schema is not None:
            body["format"] = "json"
        if self.think != "auto":
            body["think"] = self.think == "true"
        data, start = _post_json(self.name, self.base_url, f"{self.base_url}/api/chat", body, self.timeout_s)
        try:
            text = data["message"].get("content") or ""
        except (KeyError, TypeError, AttributeError) as e:
            raise LLMError(f"{self.name}: unexpected reply shape (no message)") from e
        prompt_tokens = data.get("prompt_eval_count")
        if prompt_tokens and prompt_tokens >= self.num_ctx:
            log.warning("ollama: prompt filled the %d-token context; raise LLM_NUM_CTX", self.num_ctx)
        return LLMResponse(text=text, parsed=None, provider=self.name, model=self.model,
                           input_tokens=prompt_tokens, output_tokens=data.get("eval_count"),
                           latency_ms=int((time.perf_counter() - start) * 1000), cache_hit=False)


# USD per 1M tokens (input, output), checked 2026-12 for the models this project measured. Anything else logs no
# cost unless BEDROCK_PRICE_IN_PER_M / BEDROCK_PRICE_OUT_PER_M are set.
_BEDROCK_PRICES = {
    "amazon.nova-micro-v1:0": (0.035, 0.14),
    "amazon.nova-lite-v1:0": (0.06, 0.24),
    "ca.amazon.nova-lite-v1:0": (0.06, 0.24),
    "global.amazon.ergo-1.0": (1.00, 3.00),
    "amazon.ergo-1.0": (1.10, 3.30),
}


def price_per_m(provider: str, model: str) -> tuple[float, float]:
    """USD per 1M tokens (input, output) used to estimate a call's cost: BEDROCK_PRICE_*_PER_M when set, else the
    table above. (0.0, 0.0) for providers we do not price (fake, local Ollama, cli, openai_compat), so their cost
    shows as 0, never a guess."""
    if provider != "bedrock":
        return 0.0, 0.0
    s = get_settings()
    known = _BEDROCK_PRICES.get(model, (0.0, 0.0))
    return s.BEDROCK_PRICE_IN_PER_M or known[0], s.BEDROCK_PRICE_OUT_PER_M or known[1]


_BEDROCK_RETRYABLE = {
"ThrottlingException", "ServiceUnavailableException", "InternalServerException",
                      "ModelTimeoutException", "ModelNotReadyException"}


class BedrockProvider:
    """Amazon Bedrock through the Converse API (boto3 `bedrock-runtime`), for Nova, Ergo and other Bedrock models.

    Not the OpenAI-compatible route: Bedrock's own OpenAI endpoints do not serve Nova or Ergo. `model` is a model
    id or an inference-profile id (`global.amazon.ergo-1.0`, `ca.amazon.nova-lite-v1:0`). Credentials come from
    the standard AWS chain, so there are no keys in .env.

    Reasoning models spend output tokens on thinking before the answer, so `max_tokens` is large by default and
    only `text` blocks are read (`reasoningContent` blocks are skipped). JSON mode is the prompt plus extract_json
    plus the one retry in complete_json, as for the cli provider: Converse has no response_format.
    """

    name = "bedrock"

    def __init__(self, model: str, region: str, timeout_s: int, max_tokens: int = 8192, max_retries: int = 5,
                 price_in: float = 0.0, price_out: float = 0.0, send_temperature: bool = True, client=None):
        if not model:
            raise LLMError(f"{self.name}: set LLM_MODEL to a Bedrock model or inference-profile id")
        self.model = model
        self.region = region
        self.max_tokens = max_tokens
        self.max_retries = max(0, max_retries)
        self.timeout_s = timeout_s
        # Ergo answers "this model doesn't support the temperature field" (ValidationException), so it is never sent.
        self.send_temperature = send_temperature and "ergo" not in model.lower()
        known = _BEDROCK_PRICES.get(model, (0.0, 0.0))
        self.price_in = price_in or known[0]
        self.price_out = price_out or known[1]
        if client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as e:  # pragma: no cover - boto3 is in requirements.txt
                raise LLMError("bedrock: boto3 is not installed (pip install -r requirements.txt)") from e
            # Retries are ours (below) so each one is visible in the logs; botocore's own are off.
            client = boto3.client("bedrock-runtime", region_name=region,
                                  config=Config(read_timeout=timeout_s, connect_timeout=10,
                                                retries={"max_attempts": 1, "mode": "standard"}))
        self.client = client

    def _cost(self, input_tokens: int | None, output_tokens: int | None) -> float | None:
        if not (self.price_in or self.price_out) or input_tokens is None:
            return None
        return ((input_tokens or 0) * self.price_in + (output_tokens or 0) * self.price_out) / 1_000_000

    def complete(self, req: LLMRequest) -> LLMResponse:
        from botocore.exceptions import BotoCoreError, ClientError

        user = req.user
        if req.json_schema is not None:
            user += "\n\nReply with one JSON object only, no prose, no code fences."
        kwargs = {"modelId": self.model, "system": [{"text": req.system}],
                  "messages": [{"role": "user", "content": [{"text": user}]}],
                  "inferenceConfig": {"maxTokens": self.max_tokens}}
        if self.send_temperature:
            kwargs["inferenceConfig"]["temperature"] = req.temperature
        start = time.perf_counter()
        data = None
        for attempt in range(self.max_retries + 1):
            try:
                data = self.client.converse(**kwargs)
                break
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "ClientError")
                if code in _BEDROCK_RETRYABLE and attempt < self.max_retries:
                    delay = min(30.0, 1.0 * 2 ** attempt)
                    log.warning("bedrock: %s, retry %d/%d in %.0f s", code, attempt + 1, self.max_retries, delay)
                    time.sleep(delay)
                    continue
                # The error code only: messages can echo request details.
                raise LLMError(f"{self.name}: {code}") from e
            except BotoCoreError as e:  # no credentials, endpoint unreachable, read timeout
                raise LLMError(f"{self.name}: {type(e).__name__}") from e
        try:
            blocks = data["output"]["message"]["content"]
            text = "".join(b["text"] for b in blocks if "text" in b)  # skips reasoningContent / toolUse blocks
        except (KeyError, TypeError) as e:
            raise LLMError(f"{self.name}: unexpected reply shape (no output.message.content)") from e
        if data.get("stopReason") == "max_tokens" and not text.strip():
            raise LLMError(f"{self.name}: max_tokens reached before any answer text; raise BEDROCK_MAX_TOKENS")
        usage = data.get("usage") or {}
        in_tok, out_tok = usage.get("inputTokens"), usage.get("outputTokens")
        if in_tok is not None:
            # Ergo caches prompts on its own and reports them apart from inputTokens (a 3k-token prompt shows
            # inputTokens=4, cacheWriteInputTokens=3037). Count them all as input so the totals match the prompt
            # size; cost then uses the full input price, an upper bound (cache reads are cheaper).
            in_tok += usage.get("cacheReadInputTokens") or 0
            in_tok += usage.get("cacheWriteInputTokens") or 0
        return LLMResponse(text=text, parsed=None, provider=self.name, model=self.model,
                           input_tokens=in_tok, output_tokens=out_tok,
                           latency_ms=int((time.perf_counter() - start) * 1000), cache_hit=False,
                           cost_usd=self._cost(in_tok, out_tok))


class CLIProvider:
    """Runs LLM_CLI_COMMAND with the whole prompt on stdin and reads the answer from stdout."""

    name = "cli"

    def __init__(self, command: str, timeout_s: int, model: str = ""):
        if not command:
            raise LLMError("cli: set LLM_CLI_COMMAND in .env (for example: claude -p)")
        self.command = command
        self.timeout_s = timeout_s
        self.model = model or command.split()[0]

    def complete(self, req: LLMRequest) -> LLMResponse:
        prompt = f"{req.system}\n\n{req.user}"
        if req.json_schema is not None:
            prompt += "\n\nReply with one JSON object only, no prose, no code fences."
        start = time.perf_counter()
        try:
            proc = subprocess.run(shlex.split(self.command, posix=os.name != "nt"), input=prompt,
                                  capture_output=True, text=True, timeout=self.timeout_s, encoding="utf-8")
        except (OSError, subprocess.TimeoutExpired) as e:
            raise LLMError(f"cli: {type(e).__name__}: {e}") from e
        if proc.returncode != 0:
            raise LLMError(f"cli: exit {proc.returncode}: {proc.stderr[:200]}")
        return LLMResponse(text=proc.stdout, parsed=None, provider=self.name, model=self.model,
                           input_tokens=_approx_tokens(prompt), output_tokens=_approx_tokens(proc.stdout),
                           latency_ms=int((time.perf_counter() - start) * 1000), cache_hit=False)


def make_provider(kind: str, model: str = ""):
    s = get_settings()
    model = model or s.LLM_MODEL
    if kind == "fake":
        return FakeProvider(latency_ms=s.LLM_FAKE_LATENCY_MS)
    if kind == "ollama":
        return OllamaProvider(s.LLM_BASE_URL, model or "qwen3:4b", s.LLM_TIMEOUT_S, s.LLM_NUM_CTX, s.LLM_THINK)
    if kind == "openai_compat":
        if not s.LLM_API_KEY and s.LLM_FAKE_WITHOUT_KEY:
            log.warning("LLM_API_KEY is empty and LLM_FAKE_WITHOUT_KEY=true: using the fake provider")
            return FakeProvider(latency_ms=s.LLM_FAKE_LATENCY_MS)
        return OpenAICompatProvider(s.LLM_BASE_URL, s.LLM_API_KEY, model, s.LLM_TIMEOUT_S, s.LLM_JSON_MODE,
                                    s.LLM_SEND_TEMPERATURE)
    if kind == "cli":
        return CLIProvider(s.LLM_CLI_COMMAND, s.LLM_TIMEOUT_S, model)
    if kind == "bedrock":
        return BedrockProvider(model, s.BEDROCK_REGION, s.LLM_TIMEOUT_S, s.BEDROCK_MAX_TOKENS,
                               s.BEDROCK_MAX_RETRIES, s.BEDROCK_PRICE_IN_PER_M, s.BEDROCK_PRICE_OUT_PER_M,
                               s.BEDROCK_SEND_TEMPERATURE)
    raise LLMError(f"Unknown LLM_PROVIDER={kind!r} (fake | ollama | openai_compat | bedrock | cli)")


@lru_cache
def get_provider(role: str = "main"):
    """Configured provider. role="judge" uses JUDGE_PROVIDER/JUDGE_MODEL when either is set.

    JUDGE_MODEL alone keeps LLM_PROVIDER (same endpoint and key) with another model, so the answers can be
    graded by a model that did not write them (for example Haiku answers, Sonnet judge). Both empty: the judge
    is the generator."""
    s = get_settings()
    if role == "judge" and (s.JUDGE_PROVIDER or s.JUDGE_MODEL):
        return make_provider(s.JUDGE_PROVIDER or s.LLM_PROVIDER, s.JUDGE_MODEL)
    return make_provider(s.LLM_PROVIDER)


def describe_ai() -> dict[str, str | bool]:
    """What reads the user's text right now, in words the app can show: {provider, model, label, sends_out}.

    Built from the provider actually in use (an openai_compat with no key that fell back to the fake says
    "offline demo", not the configured model). `sends_out` is True when the text leaves this server for a model
    service; a local Ollama and the fake keep it here. Never calls the provider."""
    provider = get_provider()
    name, model = provider.name, provider.model or "-"
    if name == "fake":
        return {"provider": name, "model": model, "label": "offline demo", "sends_out": False}
    family = next((f for f in ("haiku", "sonnet", "opus") if f in model.lower()), "")
    label = f"Claude {family.title()}" if "claude" in model.lower() and family else model
    if name == "ollama":
        host = getattr(provider, "base_url", "")
        local = any(h in host for h in ("localhost", "127.0.0.1", "::1"))
        label = f"{model} (local)" if local else model
        return {"provider": name, "model": model, "label": label, "sends_out": not local}
    return {"provider": name, "model": model, "label": label, "sends_out": True}


# ---------------------------------------------------------------- cache + logging
_memory_cache: dict[str, str] = {}


def _cache_key(provider, req: LLMRequest) -> str:
    raw = json.dumps([provider.name, provider.model, req.prompt_name, req.prompt_version, req.system,
                      req.user, req.json_schema], sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_enabled(provider) -> bool:
    """LLM_CACHE=off turns the cache off. The fake provider is not cached: it is deterministic already, and
    caching would hide scripted test replies. The one exception is an unscripted fake with a simulated latency
    (LLM_FAKE_LATENCY_MS > 0): it stands in for a real model in the X19 cache experiment, so it is cached."""
    if get_settings().LLM_CACHE.strip().lower() == "off":
        return False
    if provider.name == "fake":
        return getattr(provider, "script", None) is None and getattr(provider, "latency_ms", 0) > 0
    return True


def _cache_get(key: str, provider) -> str | None:
    if not _cache_enabled(provider):
        return None
    if key in _memory_cache:
        return _memory_cache[key]
    path = get_settings().path(get_settings().LLM_CACHE_DIR) / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["text"]
    return None


def _cache_put(key: str, provider, text: str) -> None:
    if not _cache_enabled(provider):
        return
    _memory_cache[key] = text
    folder: Path = get_settings().path(get_settings().LLM_CACHE_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.json").write_text(json.dumps({"text": text}), encoding="utf-8")


def clear_cache() -> None:
    """Forget the in-memory cache (the files in LLM_CACHE_DIR stay, as they would after a restart)."""
    _memory_cache.clear()


# Process-local totals of what log_call recorded. llm_calls is the real trace; these counters let a script
# (evals/x19_cache.py) read "how many calls did that run make" without knowing which database each call
# was logged to (the agent suite logs into its own sandbox database).
_stats = {"provider_calls": 0, "cache_hits": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0,
          "cost_usd": 0.0}


def call_stats() -> dict[str, float]:
    return dict(_stats)


def reset_call_stats() -> None:
    for k in _stats:
        _stats[k] = 0.0 if k == "cost_usd" else 0


def log_call(session: Session | None, purpose: str, req: LLMRequest, provider, resp: LLMResponse | None,
             ok: bool, error: str | None, cache_hit: bool, latency_ms: int) -> None:
    """Metadata only, to the llm_calls table and the logs (llm.call). Uses the caller's session when given
    (avoids SQLite lock contention)."""
    from backend.app.db import SessionLocal
    from backend.app.models import LLMCall

    _stats["cache_hits" if cache_hit else "provider_calls"] += 1
    _stats["errors"] += 0 if ok else 1
    _stats["input_tokens"] += (resp.input_tokens or 0) if resp else 0
    _stats["output_tokens"] += (resp.output_tokens or 0) if resp else 0
    cost = resp.cost_usd if resp else None
    _stats["cost_usd"] += cost or 0.0
    row = LLMCall(purpose=purpose, prompt_name=req.prompt_name, prompt_version=req.prompt_version,
                  provider=provider.name, model=provider.model,
                  input_tokens=resp.input_tokens if resp else None,
                  output_tokens=resp.output_tokens if resp else None,
                  latency_ms=latency_ms, ok=ok, error=(error or "")[:300] or None, cache_hit=cache_hit)
    # Same fields as the row. `error` is a status, a field path or an exception type, never reply text.
    log_event("llm.call", level="info" if ok else "warning", duration_ms=latency_ms, purpose=purpose,
              prompt_name=req.prompt_name, prompt_version=req.prompt_version, provider=provider.name,
              model=provider.model, input_tokens=row.input_tokens, output_tokens=row.output_tokens, ok=ok,
              cache_hit=cache_hit, error=row.error, cost_usd=cost)
    try:
        if session is not None:
            session.add(row)
            session.flush()
        else:
            with SessionLocal() as own:
                own.add(row)
                own.commit()
    except Exception as e:  # logging must never break the feature
        log.warning("could not log llm call: %s", e)


# ---------------------------------------------------------------- main entry points
def build_request(prompt_name: str, values: dict, schema: type[BaseModel] | None,
                  version: str | None = None) -> LLMRequest:
    prompt = load_prompt(prompt_name, version)
    return LLMRequest(prompt_name=prompt.name, prompt_version=prompt.version, system=prompt.render_system(**values),
                      user=prompt.render(**values),
                      json_schema=schema.model_json_schema() if schema is not None else None)


def complete_json(prompt_name: str, values: dict, schema: type[T], purpose: str,
                  session: Session | None = None, provider=None, version: str | None = None) -> T:
    """Run a prompt and return a validated `schema` instance. One retry on invalid JSON, then LLMError."""
    provider = provider or get_provider()
    req = build_request(prompt_name, values, schema, version)
    key = _cache_key(provider, req)
    start = time.perf_counter()
    cached = _cache_get(key, provider)
    if cached is not None:
        try:
            result = schema.model_validate(extract_json(cached))
            log_call(session, purpose, req, provider, None, True, None, True,
                     int((time.perf_counter() - start) * 1000))
            return result
        except (ValueError, ValidationError):
            pass

    attempt_req = req
    last_error = ""
    for _attempt in range(2):
        start = time.perf_counter()
        resp = None
        try:
            resp = provider.complete(attempt_req)
            parsed = extract_json(resp.text)
            result = schema.model_validate(parsed)
        except LLMError as e:
            log_call(session, purpose, req, provider, None, False, str(e), False,
                     int((time.perf_counter() - start) * 1000))
            raise
        except (ValueError, ValidationError) as e:
            last_error = short_error(e)
            log_call(session, purpose, req, provider, resp, False, f"invalid_json: {last_error}", False,
                     resp.latency_ms if resp else 0)
            attempt_req = req.model_copy(update={"user": req.user + (
                f"\n\nYour previous reply was not valid JSON for the required schema ({last_error}). "
                "Reply again with exactly one JSON object and nothing else.")})
            continue
        log_call(session, purpose, req, provider, resp, True, None, False, resp.latency_ms)
        _cache_put(key, provider, resp.text)
        return result
    raise LLMError(f"{provider.name}/{provider.model} returned invalid JSON for {req.prompt_name} "
                   f"after 1 retry: {last_error}")
