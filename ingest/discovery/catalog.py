"""What the board catalog already covers, so discovery can say what it ADDS.

The catalog is every board in ingest/sources.yaml, ingest/canada_boards.yaml and ingest/diverse_boards.yaml
(Greenhouse, Lever, Ashby, SmartRecruiters). A discovered posting is "already in the catalog" when it comes
from one of those boards, or when its employer's name matches a catalog company. Archived payloads (the
`var/raw/<day>/` files every live fetch saves) give the catalog's own postings, read offline, so catalog
employers with a matching posting in the area can be proposed too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from backend.app.config import REPO_ROOT
from ingest.discovery.companies import Company, name_key
from ingest.normalize import normalize
from ingest.pipeline import board_adapters
from ingest.sources import archive

BOARD_FILES = [REPO_ROOT / "ingest" / name for name in ("sources.yaml", "canada_boards.yaml", "diverse_boards.yaml")]
KEYS = {"greenhouse": ("boards", "token"), "lever": ("companies", "company"), "ashby": ("boards", "org"),
        "smartrecruiters": ("companies", "company")}


@dataclass
class Catalog:
    boards: set[tuple[str, str]] = field(default_factory=set)  # (kind, slug), slug lower-cased
    companies: dict[str, str] = field(default_factory=dict)  # name_key -> display name
    postings: list[dict] = field(default_factory=list)  # archived catalog postings: title, company, city, ...

    def has_board(self, kind: str, slug: str) -> bool:
        return (kind, slug.lower()) in self.boards

    def has_company(self, name: str) -> bool:
        return name_key(name) in self.companies


def _entries(cfg: dict, kind: str) -> list[dict]:
    sec = cfg.get(kind) or []
    if isinstance(sec, dict):
        sec = sec.get(KEYS[kind][0], [])
    return [e for e in sec if isinstance(e, dict)]


def load(board_files: list[Path] = BOARD_FILES, raw_dirs: list[Path] | None = None) -> Catalog:
    """Boards and company names from the YAML lists; postings from archived payloads in `raw_dirs`
    (each a directory of `<kind>_<slug>.json.gz` files). Missing files are skipped."""
    cat = Catalog()
    for path in board_files:
        if not path.exists():
            continue
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for kind, (_, slug_key) in KEYS.items():
            for e in _entries(cfg, kind):
                slug = str(e.get(slug_key) or "")
                name = str(e.get("company") if kind in ("greenhouse", "ashby") else e.get("display_name") or "") \
                    or slug
                cat.boards.add((kind, slug.lower()))
                cat.companies.setdefault(name_key(name), name)
    for raw_dir in raw_dirs or []:
        for path in sorted(Path(raw_dir).glob("*.json.gz")):
            kind, _, slug = path.name.removesuffix(".json.gz").partition("_")
            if kind not in KEYS:
                continue
            spec = {kind: [{KEYS[kind][1]: slug}]}
            for adapter in board_adapters(spec, lambda _n, p=path: {"get_json": archive.replay_get_json(p)}):
                try:
                    raws = list(adapter.fetch())
                except Exception:  # noqa: BLE001 - one unreadable archive must not stop the load
                    continue
                for raw in raws:
                    n = normalize(raw)
                    cat.postings.append({"kind": kind, "slug": slug, "title": n.title, "company": n.company,
                                         "city": n.city, "url": n.url, "content_hash": n.content_hash})
    return cat


def proposals(cat: Catalog, title_re: re.Pattern, cities: list[str]) -> list[Company]:
    """Catalog employers with an archived posting whose title matches the role, in one of the cities."""
    wanted = {c.lower() for c in cities}
    out: dict[str, Company] = {}
    for p in cat.postings:
        if title_re.search(p["title"]) and (p["city"] or "").lower() in wanted:
            out.setdefault(p["slug"], Company(p["company"], None, "", {"catalog"}, ats_hint=(p["kind"], p["slug"])))
    return list(out.values())
