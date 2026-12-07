"""Cross-profession posting dataset: public boards from many professions, grouped by job title.

The daily catalog (ingest/sources.yaml) is Canadian and mostly tech. To check that the matcher does not call a
psychologist a strong fit for a freight dispatcher job, the eval needs postings from very different professions.
This module builds that dataset from the same public Greenhouse and Lever APIs, through the same adapters and the
same normalizer, but keeps every location and keeps only titles that belong to one profession group.

    python scripts/fetch_diverse.py fetch       # boards -> raw payloads + postings.jsonl (no LLM)
    python scripts/fetch_diverse.py extract     # requirements by the configured LLM -> postings_extracted.jsonl
    python scripts/fetch_diverse.py personas    # synthetic CVs (data/personas) -> personas.jsonl (facts)

The output directory lives outside the repo (raw postings are never committed). Logs carry posting ids, counts
and error types only, never posting text, CV text or prompts.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from backend.app.config import REPO_ROOT
from ingest.normalize import normalize
from ingest.sources import archive
from ingest.sources.greenhouse import GreenhouseSource
from ingest.sources.lever import LeverSource

log = logging.getLogger("calibrada.diverse")
BOARDS_YAML = REPO_ROOT / "ingest" / "diverse_boards.yaml"
PERSONAS_DIR = REPO_ROOT / "data" / "personas"

# Titles that name a profession but are not that profession's work (sales, software, marketing...).
_OFFICE = (r"software|engineer\b|engineering|data scien|machine learning|\bml\b|\bai\b|computational|developer|"
           r"product manager|sales|account exec|marketing|recruit|partnerships")

# (group, title pattern, exclusion pattern). The first group whose pattern matches and whose exclusion does not wins,
# so the order matters: a "Psychiatric Nurse Practitioner" is a nurse, a "Psychiatrist" is a physician.
GROUPS: list[tuple[str, str, str]] = [
    ("nurse", r"\bnurse\b|nursing|\brn\b|\blpn\b|\blvn\b", _OFFICE),
    ("physician", r"physician|\bdoctor\b|\(md\)|\bm\.d\.|\bmd/do\b|psychiatrist|dermatologist|hospitalist|pediatrician|"
                  r"medical director|internist|family medicine|primary care provider",
     _OFFICE + r"|physician assistant|\bpa\b"),
    ("psychology", r"therapist|psycholog|counsel+or|\blcsw\b|\blmft\b|\blpc\b|social worker|clinician|"
                   r"psychotherap|behaviou?ral? analyst|\bbcba\b|\bmental health",
     _OFFICE + r"|legal|general counsel|massage|physical therap|occupational therap|respiratory therap"),
    ("research_science", r"scientist|research associate|postdoc|neuroscien|biolog|laboratory|biochem|pharmacolog|"
                         r"immunolog|assay|research fellow",
     _OFFICE + r"|data|avionics|failure analysis|test technician|applied scientist|research scientist, ai"),
    ("accounting", r"accountant|accounting|controller|\bcpa\b|\btax\b|audit|bookkeep|payroll|"
                   r"accounts (payable|receivable)",
     r"software|engineer|sales|account exec|product manager|partnerships|technology"),
    ("teaching", r"teacher|tutor\b|instructor|educator|teaching|academic dean|curriculum|special education|"
                 r"paraprofessional",
     r"software|engineer|sales|account|\bai\b|flight|driving"),
    ("skilled_trades", r"electrician|technician|mechanic|welder|welding|\bhvac\b|plumb|machinist|carpenter|"
                       r"installer|millwright|pipefitter|\bcnc\b|assembler|fabricat|maintenance",
     r"software|\bit\b|help desk|desktop|network|laborator|\blab\b|pharmac|data|engineer\b|manager|director|"
     r"ophthalmic|medical|veterinar|health|dental|surgical|avionics|test technician|intern\b|behavio|in vivo"),
    ("supply_chain", r"supply chain|logistic|procurement|buyer|sourcing|freight|dispatch|warehouse|inventory|"
                     r"demand plann|fulfil+ment|transportation|carrier|shipping|material planner|materials manager|"
                     r"purchasing|customs|intermodal|drayage|brokerage",
     r"software|engineer\b|account exec|sales|product manager|marketing|recruit|intern\b"),
]
GROUP_NAMES = [g for g, _, _ in GROUPS]


def classify_title(title: str) -> str | None:
    """The profession group of a job title, or None when it belongs to none of them."""
    t = title.lower()
    for group, pattern, exclude in GROUPS:
        if re.search(pattern, t) and not re.search(exclude, t):
            return group
    return None


def load_boards(path: Path = BOARDS_YAML) -> list[dict]:
    """[{kind, token, company, cap}] from the board list (cap: this board's own per-group limit, or None)."""
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = [{"kind": "greenhouse", "token": b["token"], "company": b.get("company") or b["token"], "cap": b.get("cap")}
           for b in cfg.get("greenhouse") or []]
    out += [{"kind": "lever", "token": c["company"], "company": c.get("display_name") or c["company"],
             "cap": c.get("cap")} for c in cfg.get("lever") or []]
    return out


def _title_key(title: str) -> str:
    """A title without shift, level and place details, so 40 copies of "Electrician (Site X) - Night Shift" count
    once."""
    t = re.sub(r"\(.*?\)|-.*$|,.*$|\b(i{1,3}|iv|[0-9]+(st|nd|rd|th)?)\b|shift", " ", title.lower())
    return re.sub(r"\s+", " ", t).strip()


def select(rows: list[dict], per_board_cap: int, per_group_cap: int, board_caps: dict[str, int] | None = None
           ) -> list[dict]:
    """Keep one posting per (company, title key), at most `per_board_cap` (or the board's own cap in `board_caps`)
    per board and group, and `per_group_cap` per group. Boards take turns (round robin), so one big board cannot
    fill a group alone. Deterministic for the same payloads."""
    rank: Counter = Counter()
    ranked = []
    for r in rows:
        ranked.append((rank[(r["board"], r["group"])], r))
        rank[(r["board"], r["group"])] += 1
    seen: set[tuple[str, str]] = set()
    by_board: Counter = Counter()
    by_group: Counter = Counter()
    out = []
    for _, r in sorted(ranked, key=lambda x: x[0]):
        key = (r["company"].lower(), _title_key(r["title"]))
        cap = (board_caps or {}).get(r["board"]) or per_board_cap
        if key in seen or by_board[(r["board"], r["group"])] >= cap or by_group[r["group"]] >= per_group_cap:
            continue
        seen.add(key)
        by_board[(r["board"], r["group"])] += 1
        by_group[r["group"]] += 1
        out.append(r)
    return out


def adapter_for(board: dict, raw_root: Path, day: date, replay: bool = False):
    """A Greenhouse or Lever adapter that keeps every location and saves (or replays) the raw payload."""
    name = f"{board['kind']}:{board['token']}"
    io = ({"get_json": archive.replay_get_json(archive.payload_path(name, day, raw_root))} if replay
          else {"on_payload": archive.saver(name, day, raw_root)})
    cls = GreenhouseSource if board["kind"] == "greenhouse" else LeverSource
    return cls(board["token"], board["company"], canada_only=False, **io)


def fetch(out_dir: Path, boards: list[dict] | None = None, per_board_cap: int = 20, per_group_cap: int = 70,
          day: date | None = None, replay: bool = False) -> tuple[list[dict], dict]:
    """Fetch (or replay) every board, classify titles, select, and write `postings.jsonl`. Returns (rows, report)."""
    day = day or datetime.now(UTC).date()
    raw_root = out_dir / "raw"
    fetched_at = datetime.combine(day, datetime.min.time(), tzinfo=UTC).isoformat()
    candidates: list[dict] = []
    report: dict = {"day": day.isoformat(), "boards": {}}
    boards = boards if boards is not None else load_boards()
    for board in boards:
        name = f"{board['kind']}:{board['token']}"
        try:
            raws = list(adapter_for(board, raw_root, day, replay).fetch())
        except Exception as e:  # noqa: BLE001 - one dead board must not stop the dataset
            report["boards"][name] = {"ok": False, "error": type(e).__name__}
            log.warning("board %s failed (%s)", name, type(e).__name__)
            continue
        groups: Counter = Counter()
        for raw in raws:
            group = classify_title(raw.title)
            if group is None:
                continue
            groups[group] += 1
            row = normalize(raw).model_dump(mode="json", exclude={"requirements"})
            row.update(group=group, board=name, fetched_at=fetched_at)
            candidates.append(row)
        report["boards"][name] = {"ok": True, "jobs": len(raws), "matched": dict(groups)}
    caps = {f"{b['kind']}:{b['token']}": b.get("cap") for b in boards if b.get("cap")}
    rows = select(candidates, per_board_cap, per_group_cap, caps)
    kept: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        kept[r["board"]][r["group"]] += 1
    for name, counts in kept.items():
        report["boards"][name]["kept"] = dict(counts)
    report["groups"] = dict(Counter(r["group"] for r in rows))
    report["total"] = len(rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(out_dir / "postings.jsonl", rows)
    (out_dir / "fetch_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return rows, report


def lenient_requirements(posting_text: str):
    """Fallback when the model's posting extraction fails validation (qwen3:4b, mostly an `education_min` outside
    the enum or a non-string `evidence` quote; docs/EXPERIMENTS.md X12): the same prompt, read without the field
    types, then an unknown education level becomes None, evidence values become strings and list fields keep only
    strings. Only for this offline dataset, never the product path."""
    from pydantic import BaseModel, ConfigDict

    from ai.extract import MAX_POSTING_CHARS
    from ai.llm import complete_json
    from ingest.contracts import Requirements

    class Loose(BaseModel):
        model_config = ConfigDict(extra="allow")

    raw = complete_json("job_extract", {"posting_text": posting_text[:MAX_POSTING_CHARS]}, Loose,
                        purpose="extract_job").model_dump()
    clean: dict = {}
    for name, value in raw.items():
        if name not in Requirements.model_fields:
            continue
        if name == "evidence":
            value = value if isinstance(value, dict) else {}
            clean[name] = {str(k): v if isinstance(v, str) else json.dumps(v) for k, v in value.items()}
        elif name == "education_min":
            low = str(value).lower() if value else None
            clean[name] = low if low in ("none", "diploma", "bachelor", "master", "phd") else None
        elif isinstance(value, list):
            clean[name] = [v for v in value if isinstance(v, str)]
        elif name == "years_experience_min":
            clean[name] = value if isinstance(value, int | float) and not isinstance(value, bool) else None
        elif name == "education_equivalent_experience":
            clean[name] = value if isinstance(value, bool) else None
        else:
            clean[name] = value if isinstance(value, str) else None
    return Requirements(**clean)


def extract(out_dir: Path, limit: int | None = None) -> dict:
    """Add `requirements` to every posting with the configured LLM. Resumable: postings already in
    postings_extracted.jsonl are skipped, so a crash or Ctrl+C loses at most one posting. A posting whose
    extraction fails validation gets one `lenient_requirements` call (`extraction: lenient` on the row)."""
    from ai.contracts import LLMError
    from ai.extract import extract_requirements

    rows = _read_jsonl(out_dir / "postings.jsonl")
    done_path = out_dir / "postings_extracted.jsonl"
    done = {r["source_id"] for r in _read_jsonl(done_path)} if done_path.exists() else set()
    todo = [r for r in rows if r["source_id"] not in done][:limit]
    counts = Counter(already=len(done))
    started = time.monotonic()
    with open(done_path, "a", encoding="utf-8") as f:
        for i, row in enumerate(todo, start=1):
            t0 = time.monotonic()
            how = "strict"
            try:
                try:
                    req = extract_requirements(row["description"])
                except LLMError as e:
                    if "invalid JSON" not in str(e):
                        raise
                    how = "lenient"
                    req = lenient_requirements(row["description"])
            except Exception as e:  # noqa: BLE001 - one bad posting must not stop the run
                counts["errors"] += 1
                log.warning("posting %s failed (%s)", row["source_id"], type(e).__name__)
                continue
            f.write(json.dumps({**row, "requirements": req.model_dump(), "extraction": how}) + "\n")
            f.flush()
            counts[f"extracted_{how}"] += 1
            log.info("%d/%d %s %s %s %.1fs", i, len(todo), row["group"], row["source_id"], how,
                     time.monotonic() - t0)
    counts["seconds"] = round(time.monotonic() - started)
    return dict(counts)


def persona_specs(personas_dir: Path = PERSONAS_DIR) -> list[dict]:
    """The persona list (personas.yaml) with the defaults applied."""
    cfg = yaml.safe_load((personas_dir / "personas.yaml").read_text(encoding="utf-8"))
    return [{**cfg.get("defaults", {}), **p} for p in cfg["personas"]]


def lenient_facts(cv_text: str) -> list:
    """Fallback when the model's CV extraction fails validation (for example a year, 2019, in `years`): the same
    redacted prompt, read without the field limits, then every fact that still fails `CVFactDraft` is dropped and
    an out-of-range `years` or `level` becomes unknown. Only for this offline dataset, never the product path."""
    from pydantic import BaseModel

    from ai.extract import MAX_CV_CHARS, CVFactDraft
    from ai.llm import complete_json
    from ai.redact import redact

    class Loose(BaseModel):
        facts: list[dict] = []

    redacted, _ = redact(cv_text[:MAX_CV_CHARS])
    result = complete_json("cv_extract", {"cv_text": redacted}, Loose, purpose="extract_cv")
    out, seen = [], set()
    for f in result.facts:
        if not isinstance(f.get("years"), int | float) or not 0 <= f["years"] <= 60:
            f["years"] = None
        if not isinstance(f.get("level"), int) or not 0 <= f["level"] <= 3:
            f["level"] = None
        try:
            fact = CVFactDraft(**f)
        except ValueError:
            continue
        if (fact.kind, fact.value.lower()) not in seen:
            seen.add((fact.kind, fact.value.lower()))
            out.append(fact)
    return out


def personas(out_dir: Path, personas_dir: Path = PERSONAS_DIR) -> list[dict]:
    """Extract facts from each synthetic CV with the configured LLM and write personas.jsonl.

    `ai.extract.extract_facts` redacts the CV before the model sees it; nothing of the CV is logged. A CV whose
    extraction fails validation is read once more with `lenient_facts` (logged as "lenient")."""
    from ai.contracts import LLMError
    from ai.extract import extract_facts

    out = []
    for spec in persona_specs(personas_dir):
        cv_text = (personas_dir / spec["cv"]).read_text(encoding="utf-8")
        how = "strict"
        try:
            facts, _ = extract_facts(cv_text)
        except LLMError as e:
            log.warning("persona %s: extraction failed (%s), trying lenient", spec["key"], type(e).__name__)
            facts, how = lenient_facts(cv_text), "lenient"
        prefs = {k: spec[k] for k in ("target_titles", "locations", "work_modes", "education_level",
                                      "hard_constraints", "posted_within_days") if k in spec}
        out.append({"key": spec["key"], "group": spec["group"], "preferences": prefs, "extraction": how,
                    "facts": [f.model_dump() for f in facts]})
        log.info("persona %s: %d facts (%s)", spec["key"], len(facts), how)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(out_dir / "personas.jsonl", out)
    return out


def _read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
