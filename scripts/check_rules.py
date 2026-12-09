"""Static checks for the rules in docs/ENGINEERING_RULES.md that a parser can see.

Report mode (default) prints every violation and exits 0; `--strict` exits 1 when a violation is not in
ALLOWLIST. Pure stdlib `ast`, no imports of the checked code, so it runs in a second with no network or keys.

    python scripts/check_rules.py            # report
    python scripts/check_rules.py --strict   # gate
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP_PACKAGES = ("backend", "ai", "ml", "ingest", "evals")
SCANNED = (*APP_PACKAGES, "scripts", "infra")
SKIP_PARTS = {"versions", "node_modules", ".venv", "__pycache__"}  # alembic/versions is generated migration code

CONFIG = "backend/app/config.py"
LLM = "ai/llm.py"
EMBEDDINGS = "ai/embeddings.py"
LLM_LIBS = {"openai", "anthropic", "ollama", "litellm", "boto3", "google.generativeai", "groq"}
EMBED_LIBS = {"fastembed", "sentence_transformers"}
LLM_ENDPOINTS = ("/chat/completions", "/api/chat", "/api/generate", "/v1/messages")
EMBED_ENDPOINTS = ("/api/embed", "/embeddings")
MODEL_ID = re.compile(
    r"^(gpt-[\w.-]+|claude-[\w.-]+|(llama|qwen|gemma|mistral|phi|deepseek)[\d.]*(:[\w.-]+)?|"
    r"BAAI/[\w.-]+|nomic-embed[\w.-]*|sentence-transformers/[\w.-]+|all-MiniLM[\w.-]*|text-embedding-[\w.-]+)$",
    re.I,
)
# Calls that do network, LLM, embedding or heavy disk work; an `async def` route or service must not call them
# directly (it would block the event loop for every user). Wrap in run_in_threadpool or make the route `def`.
BLOCKING = {
    "intake", "fetch_url", "analyze_private", "relabel_private", "extract_facts", "extract_requirements",
    "complete_json", "redact", "second_pass_names", "embed", "embed_one", "rescore_all", "run_ingest",
    "index_posting", "answer", "redact_preview", "sleep", "write_bytes", "read_bytes",
}
BLOCKING_MODULES = ("httpx.", "requests.", "subprocess.")
OFFLOAD = {"run_in_threadpool", "to_thread", "run_in_executor"}
PROMPT_CALLS = {"load_prompt", "complete_json", "build_request"}

# (rule, path) -> why the exception is deliberate. Keep each reason one line; remove the row when it is fixed.
ALLOWLIST: dict[tuple[str, str], str] = {
    ("env", "scripts/dev.py"): "dev launcher: reads the shell env to build child-process env before Settings exist",
    ("env", "scripts/db_snapshot.py"): "snapshot builder: builds child-process env (DATABASE_URL, AWS_PROFILE)",
    ("env", "evals/x19_cache.py"): "saves and restores env vars around an experiment phase (write-then-restore)",
    ("llm-client", "ai/redact.py"): "local-only redaction second pass: must never go to the cloud provider",
    ("llm-client", "ingest/discovery/llm.py"): "company-discovery CLI experiment, local Ollama only, not app code",
    ("model-id", "ingest/discovery/llm.py"): "company-discovery CLI experiment default model",
    ("inline-prompt", "ingest/discovery/companies.py"): "company-discovery CLI experiment, not served by the app",
    ("inline-prompt", "ingest/discovery/pages.py"): "company-discovery CLI experiment, not served by the app",
    ("embeddings", "scripts/doctor.py"): "environment doctor: only checks that fastembed is installed",
    ("llm-client", "evals/pii_bench.py"): "benchmarks the local redaction second pass exactly as ai/redact.py calls it",
}


@dataclass(frozen=True)
class Violation:
    rule: str
    path: str
    line: int
    msg: str

    @property
    def allowed(self) -> bool:
        return (self.rule, self.path) in ALLOWLIST

    def __str__(self) -> str:
        tag = " (allowlisted)" if self.allowed else ""
        return f"{self.path}:{self.line}: [{self.rule}] {self.msg}{tag}"


def python_files(root: Path = REPO) -> list[Path]:
    out = []
    for top in SCANNED:
        for p in sorted((root / top).rglob("*.py")):
            if not SKIP_PARTS & set(p.relative_to(root).parts):
                out.append(p)
    return out


def dotted(node: ast.AST) -> str:
    """`os.environ.get` -> "os.environ.get"; anything else -> ""."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def docstring_nodes(tree: ast.AST) -> set[int]:
    ids = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                ids.add(id(first.value))
    return ids


def check_env(rel: str, tree: ast.AST) -> list[Violation]:
    """Reads of os.environ / os.getenv outside config.py. Writes and `{**os.environ}` forwarding are not reads."""
    if rel == CONFIG:
        return []
    out = []
    for n in ast.walk(tree):
        name = dotted(n.func) if isinstance(n, ast.Call) else ""
        read = name in ("os.getenv", "os.environ.get", "getenv")
        if isinstance(n, ast.Subscript) and dotted(n.value) == "os.environ" and isinstance(n.ctx, ast.Load):
            read = True
        if isinstance(n, ast.Compare) and any(dotted(c) == "os.environ" for c in n.comparators):
            read = True
        if read:
            out.append(Violation("env", rel, n.lineno, "environment read outside backend/app/config.py (use Settings)"))
    return out


def check_clients(rel: str, tree: ast.AST) -> list[Violation]:
    """LLM/embedding libraries, endpoints and hard-coded model ids outside their one module."""
    out, docs = [], docstring_nodes(tree)
    for n in ast.walk(tree):
        mods = []
        if isinstance(n, ast.Import):
            mods = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods = [n.module]
        for m in mods:
            if m.split(".")[0] in LLM_LIBS and rel != LLM:
                out.append(Violation("llm-client", rel, n.lineno, f"imports {m}: LLM calls go through ai/llm.py"))
            if m.split(".")[0] in EMBED_LIBS and rel != EMBEDDINGS:
                out.append(Violation("embeddings", rel, n.lineno, f"imports {m}: use ai/embeddings.py"))
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            if rel != LLM and any(e in n.value for e in LLM_ENDPOINTS):
                out.append(Violation("llm-client", rel, n.lineno, "LLM endpoint URL outside ai/llm.py"))
            if rel != EMBEDDINGS and any(n.value.rstrip("/").endswith(e) for e in EMBED_ENDPOINTS):
                out.append(Violation("embeddings", rel, n.lineno, "embedding endpoint URL outside ai/embeddings.py"))
            if rel not in (LLM, EMBEDDINGS, CONFIG) and MODEL_ID.match(n.value.strip()):
                out.append(Violation("model-id", rel, n.lineno, f"hard-coded model id {n.value!r} (put it in config)"))
        if isinstance(n, ast.Call) and rel != LLM and dotted(n.func).split(".")[-1] in (
            "OllamaProvider", "OpenAICompatProvider", "CLIProvider"
        ):
            out.append(Violation("llm-client", rel, n.lineno, "constructs a provider directly (use get_provider)"))
    return out


def check_async(rel: str, tree: ast.AST) -> list[Violation]:
    """`async def` in routers/services that calls a known blocking function without offloading it."""
    if not rel.startswith(("backend/app/routers/", "backend/app/services/")):
        return []
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.AsyncFunctionDef):
            continue
        offloaded = set()
        body = [n for stmt in fn.body for n in ast.walk(stmt)]  # not the decorators: @router.post is not a call
        for n in body:
            if isinstance(n, ast.Call) and dotted(n.func).split(".")[-1] in OFFLOAD:
                offloaded.update(id(a) for a in n.args)
        for n in body:
            if isinstance(n, ast.Call) and id(n.func) not in offloaded:
                name = dotted(n.func)
                if name.split(".")[-1] in BLOCKING or name.startswith(BLOCKING_MODULES):
                    out.append(Violation("async-blocking", rel, n.lineno,
                                         f"async {fn.name}() calls blocking {name}() on the event loop"))
    return out


def check_docstring(rel: str, tree: ast.Module, src: str) -> list[Violation]:
    if not rel.startswith(tuple(p + "/" for p in APP_PACKAGES)) or ast.get_docstring(tree):
        return []
    if rel.endswith("__init__.py") and not src.strip():
        return []
    return [Violation("module-docstring", rel, 1, "missing module docstring (what it owns, where it fits)")]


def check_prompts(rel: str, tree: ast.AST, prompts: set[str]) -> list[Violation]:
    """Prompt names passed as literals must exist in prompts/; prompt text must not live in code."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and n.args and dotted(n.func).split(".")[-1] in PROMPT_CALLS:
            a = n.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value not in prompts:
                out.append(Violation("prompt-missing", rel, n.lineno, f"no prompts/{a.value}.v*.md"))
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for t in n.targets:
                name = t.id if isinstance(t, ast.Name) else ""
                if name.endswith("PROMPT_NAME") and n.value.value not in prompts:
                    out.append(Violation("prompt-missing", rel, n.lineno, f"no prompts/{n.value.value}.v*.md"))
                elif name.endswith("_PROMPT") and len(n.value.value) > 80:
                    out.append(Violation("inline-prompt", rel, n.lineno, f"{name}: prompt text belongs in prompts/"))
    return out


def run(root: Path = REPO) -> list[Violation]:
    prompts = {p.name.split(".v")[0] for p in (root / "prompts").glob("*.v*.md")}
    out: list[Violation] = []
    for p in python_files(root):
        rel = p.relative_to(root).as_posix()
        if rel == "scripts/check_rules.py":
            continue
        src = p.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel)
        out += check_env(rel, tree) + check_clients(rel, tree) + check_async(rel, tree)
        out += check_docstring(rel, tree, src) + check_prompts(rel, tree, prompts)
    return sorted(out, key=lambda v: (v.rule, v.path, v.line))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--strict", action="store_true", help="exit 1 on any violation not in ALLOWLIST")
    args = ap.parse_args(argv)
    found = run()
    for v in found:
        print(v)
    open_ = [v for v in found if not v.allowed]
    rules = sorted({v.rule for v in open_})
    summary = ", ".join(f"{r}={sum(v.rule == r for v in open_)}" for r in rules) or "none"
    print(f"\n{len(open_)} violation(s), {len(found) - len(open_)} allowlisted. By rule: {summary}")
    return 1 if args.strict and open_ else 0


if __name__ == "__main__":
    sys.exit(main())
