"""Build a demo-day database on this laptop and dump it, so the server gets every embedding already paid for.

    AWS_PROFILE=<profile> python scripts/db_snapshot.py build --out ~/autocv-local/demo_snapshot.dump \\
        [--env-file infra/deploy/demo.env] [--local-postings PATH] [--llm fake] [--keep-db]

`build` starts a throwaway PostgreSQL + pgvector container (the same image as infra/docker-compose.yml, on
127.0.0.1:55432), runs the migrations, seeds the demo users and fixture catalog, adds the demo-only postings the
local demo server seeds too (docs/slides/demo/seed_demo.py: the PMP posting whose "Unknown" gate the scripted demo
answers, so the server and the laptop show Ana the same step), ingests the postings of
`--local-postings` (or LOCAL_POSTINGS_JSONL) through the normal pipeline (a posting whose requirements
extraction fails is skipped and counted under `local_ingest.errors`, as in a live ingest), and rescores every
user. The embedder and LLM are the server's: EMBED_* / BEDROCK_EMBED_* / LLM_* are read, by name only, from
`--env-file` (never printed beyond provider and model ids). Every vector lands in `embedding_cache`,
`posting_chunks` and `fact_embeddings`; then `pg_dump -Fc` writes the dump.
`infra/deploy/demo_day.sh ship-db <dump>` restores it on the server.
Idempotent and cheap to repeat: the container is recreated on every run, the `embedding_cache` rows of the previous
dump (`--reuse`, default: the `--out` file when it exists) are loaded first so a rebuild embeds only new text, and
the dump is replaced atomically. Dumps are git-ignored and written outside the repository.

    python scripts/db_snapshot.py populate     (internal: the step that runs inside the configured environment)
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DEMO_SEED_DIR = ROOT / "docs" / "slides" / "demo"  # seed_demo.py: the demo-only postings serve.py seeds as well

CONTAINER = "autocv-snapshot-db"
IMAGE = "pgvector/pgvector:pg16"  # same as the compose db service: the dump restores without a version gap
PG_USER = PG_DB = "calibrada"
PG_PASSWORD = "snapshot-local-only"  # throwaway container bound to 127.0.0.1, removed after the dump
# Settings copied from the env file: what decides the vectors and the extracted requirements. Nothing secret.
SERVER_KEYS = ("EMBED_PROVIDER", "EMBED_DIM", "EMBED_MODEL", "BEDROCK_EMBED_MODEL", "BEDROCK_EMBED_REGION",
               "LLM_PROVIDER", "LLM_MODEL", "BEDROCK_REGION", "BEDROCK_MAX_TOKENS", "ACTIVE_SCORER",
               "LEXICAL_STOPWORDS")


def env_file_values(path: Path, keys: tuple[str, ...]) -> dict[str, str]:
    """`KEY=value` lines of `path` for the named keys only, read as text (the file is never executed or printed)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in keys and key.strip() not in out:
            value = value.split(" #", 1)[0].strip().strip('"').strip("'")
            if value:
                out[key.strip()] = value
    return out


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def start_db(port: int) -> str:
    """(Re)create the throwaway database container; return its SQLAlchemy URL once it accepts connections."""
    subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
    sh(["docker", "run", "-d", "--name", CONTAINER, "-e", f"POSTGRES_USER={PG_USER}",
        "-e", f"POSTGRES_PASSWORD={PG_PASSWORD}", "-e", f"POSTGRES_DB={PG_DB}",
        "-p", f"127.0.0.1:{port}:5432", IMAGE], capture_output=True)
    for _ in range(60):
        ready = subprocess.run(["docker", "exec", CONTAINER, "pg_isready", "-U", PG_USER, "-d", PG_DB,
                                "-h", "127.0.0.1"], capture_output=True)
        if ready.returncode == 0:
            break
        time.sleep(1)
    else:
        raise SystemExit(f"{CONTAINER} did not become ready")
    return f"postgresql+psycopg://{PG_USER}:{PG_PASSWORD}@127.0.0.1:{port}/{PG_DB}"


def build(args: argparse.Namespace) -> None:
    out = Path(args.out).expanduser().resolve()
    if ROOT in out.parents:
        raise SystemExit("write the dump outside the repository (it holds postings and vectors, never committed)")
    server = env_file_values(Path(args.env_file), SERVER_KEYS)
    local = args.local_postings or os.environ.get("LOCAL_POSTINGS_JSONL", "")
    if local and not Path(local).expanduser().is_file():
        raise SystemExit("--local-postings: file not found")
    if args.llm == "fake":
        server.update(LLM_PROVIDER="fake", LLM_MODEL="")
    titan = server.get("EMBED_PROVIDER") == "bedrock_titan"
    space = f" {server.get('BEDROCK_EMBED_MODEL', 'amazon.titan-embed-text-v2:0')} {server.get('EMBED_DIM', '1024')}d"
    print(f"embedder: {server.get('EMBED_PROVIDER', 'fake')}{space if titan else ''}"
          f"; LLM: {server.get('LLM_PROVIDER', 'fake')} {server.get('LLM_MODEL', '')}"
          f"; local postings: {'yes' if local else 'no'}", flush=True)
    reuse = Path(args.reuse).expanduser() if args.reuse else out
    reuse = reuse if reuse.is_file() and reuse.stat().st_size > 0 else None
    if server.get("EMBED_PROVIDER", "fake") != "fake" and server.get("EMBED_PROVIDER") != "fastembed" \
            and not os.environ.get("AWS_PROFILE"):
        raise SystemExit("set AWS_PROFILE for the cloud embedder")
    start = time.perf_counter()
    url = start_db(args.port)
    env = {**os.environ, **server, "DATABASE_URL": url, "EMBED_CACHE": "on", "SCHEDULER_ENABLED": "false",
           "INGEST_LIVE": "false", "LOCAL_POSTINGS_JSONL": str(Path(local).expanduser()) if local else ""}
    try:
        sh([sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"], cwd=ROOT, env=env,
           capture_output=True)
        if reuse:
            with reuse.open("rb") as fh:  # vectors already paid for: only the table's rows, nothing else
                sh(["docker", "exec", "-i", CONTAINER, "pg_restore", "-U", PG_USER, "-d", PG_DB, "--data-only",
                    "--table=embedding_cache", "--single-transaction", "--exit-on-error"], stdin=fh)
            print(f"reused the embedding cache of {reuse.name}", flush=True)
        sh([sys.executable, str(Path(__file__).resolve()), "populate"], cwd=ROOT, env=env)
        tmp = out.with_suffix(out.suffix + ".part")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("wb") as fh:
            sh(["docker", "exec", CONTAINER, "pg_dump", "-U", PG_USER, "-d", PG_DB, "-Fc", "--no-owner", "--no-acl"],
               stdout=fh)
        tmp.replace(out)
        print(f"dump: {out} ({out.stat().st_size / 1e6:.1f} MB) in {time.perf_counter() - start:.0f} s total")
    finally:
        if not args.keep_db:
            subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)


def populate() -> None:
    """Seed + local ingest + rescore inside the environment `build` prepared; print counts and the embedding bill."""
    from sqlalchemy import func, select

    from ai.embeddings import TITAN_PRICE_PER_M, cache_stats, embed_stats
    from backend.app.config import get_settings
    from backend.app.db import session_scope
    from backend.app.models import EmbeddingCacheEntry, FactEmbedding, LLMCall, Match, Posting, PostingChunk, User
    from backend.app.services.demo_data import seed
    from ingest.pipeline import run_ingest
    from ingest.sources.local_file import LocalFileSource

    sys.path.insert(0, str(DEMO_SEED_DIR))
    from seed_demo import DEMO_POSTINGS, DemoSource

    s = get_settings()
    start = time.perf_counter()
    with session_scope() as session:
        seed(session)
        session.commit()
        (demo_run,) = run_ingest(session, [DemoSource(path=DEMO_POSTINGS)])  # the same step as serve.py's seed
        if demo_run.status != "ok":
            raise SystemExit(f"demo postings: status {demo_run.status}, counts {demo_run.counts}")
        session.commit()
        local_counts = None
        if s.LOCAL_POSTINGS_JSONL:
            (run,) = run_ingest(session, [LocalFileSource(Path(s.LOCAL_POSTINGS_JSONL))])
            local_counts = run.counts
            if run.status != "ok":  # a failed read of the file; single postings that fail are counted in `errors`
                raise SystemExit(f"local ingest: status {run.status}, counts {run.counts}")

        def count(model, *where) -> int:
            return session.scalar(select(func.count()).select_from(model).where(*where)) or 0

        summary = {
            "postings": dict(session.execute(select(Posting.source, func.count()).group_by(Posting.source)).all()),
            "active_postings": count(Posting, Posting.status == "active"),
            "posting_chunks": count(PostingChunk),
            "fact_embeddings": count(FactEmbedding),
            "users": count(User), "matches": count(Match),
            "embedding_cache": [f"{m} {d}d: {n}" for m, d, n in session.execute(
                select(EmbeddingCacheEntry.embed_model, EmbeddingCacheEntry.embed_dim, func.count())
                .group_by(EmbeddingCacheEntry.embed_model, EmbeddingCacheEntry.embed_dim))],
            "demo_postings": [p for (p,) in session.execute(select(Posting.source_id)
                                                             .where(Posting.source == DemoSource.name))],
            "local_ingest": local_counts,
            "llm_calls": count(LLMCall, LLMCall.cache_hit.is_(False)),
            "llm_tokens_in_out": [session.scalar(select(func.coalesce(func.sum(LLMCall.input_tokens), 0))),
                                  session.scalar(select(func.coalesce(func.sum(LLMCall.output_tokens), 0)))],
            "embedder_calls": embed_stats["calls"], "embedder_input_tokens": embed_stats["input_tokens"],
            "titan_cost_usd": round(embed_stats["input_tokens"] / 1e6 * TITAN_PRICE_PER_M, 4),
            "cache": cache_stats,
            "seconds": round(time.perf_counter() - start),
        }
    print(json.dumps(summary, indent=2, default=str), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build the database in a throwaway container and pg_dump it")
    b.add_argument("--out", required=True, help="dump path, outside the repository")
    b.add_argument("--env-file", default=str(ROOT / "infra" / "deploy" / "demo.env"),
                   help="the server's env file: embedder and LLM settings are read from it by name")
    b.add_argument("--local-postings", default="", help="JSONL of your own postings (default LOCAL_POSTINGS_JSONL)")
    b.add_argument("--llm", choices=["env", "fake"], default="env",
                   help="requirements extraction for local postings: the env file's LLM (default) or the fake one")
    b.add_argument("--reuse", default="", help="earlier dump whose embedding_cache rows are loaded first "
                                               "(default: --out when it exists)")
    b.add_argument("--port", type=int, default=55432)
    b.add_argument("--keep-db", action="store_true", help="leave the container running to inspect it")
    sub.add_parser("populate", help="internal: run inside the environment that build prepares")
    args = ap.parse_args()
    if args.cmd == "build":
        build(args)
    else:
        populate()


if __name__ == "__main__":
    main()
