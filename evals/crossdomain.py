"""Cross-profession eval: does the matcher keep each profession's jobs apart?

    python scripts/dev.py crossdomain                     # the tiny committed fixture (offline, CI-safe)
    python scripts/dev.py crossdomain --data DIR          # DIR/postings_extracted.jsonl + DIR/personas.jsonl
    python -m evals.crossdomain --postings P --personas Q [--json OUT]

Every synthetic persona (data/personas, one profession group each) is scored against every posting with the
product's scorer (`ml.score.score_many`, the active scorer and thresholds as configured). The labels are weak
labels that need no human:
- same: the posting is in the persona's own group, so it should be possible or strong;
- adjacent: a neighbouring group (physician / nurse, psychologist / physician...), reported but not judged;
- cross: a clearly unrelated group (psychologist vs freight dispatcher), so it must be not.

Two views of the label are reported:
- scorer: the fit label (strong / possible / weak) after the skill floors and the years cap; weak = not.
  This is what the thresholds decide, and the headline;
- shown: what the feed shows, where a FAIL gate (licence, education, authorization...) also makes it not.

Headline: the false strong rate on cross pairs (a cross pair labelled strong). Also: same-group recall
(strong or possible), the strong / possible / not distribution, and the worst cross-group strongs. Only titles of
public postings, ids and numbers are printed; CV text never is.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from backend.app.config import REPO_ROOT
from backend.app.shared import read_jsonl
from evals.tracking import log_markdown_report
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView

FIXTURE_DIR = REPO_ROOT / "evals" / "fixtures" / "crossdomain"
LABELS = ["strong", "possible", "not"]
KINDS = ["same", "adjacent", "cross"]
# Neighbouring professions: a nurse can fit some physician-led clinical jobs, a psychologist some research or
# school jobs. These pairs are neither "should fit" nor "must not fit", so they are reported but not judged.
ADJACENT = {frozenset(p) for p in [("physician", "nurse"), ("physician", "psychology"), ("nurse", "psychology"),
                                   ("physician", "research_science"), ("psychology", "research_science"),
                                   ("psychology", "teaching")]}


@dataclass(frozen=True)
class PairResult:
    persona: str
    persona_group: str
    posting_id: int
    posting_group: str
    kind: str  # same | adjacent | cross
    fit: float
    scorer_label: str  # strong | possible | not (weak)
    shown_label: str  # strong | possible | not (weak or a FAIL gate)
    title: str
    company: str
    must_coverage: float | None


def kind_of(persona_group: str, posting_group: str) -> str:
    if persona_group == posting_group:
        return "same"
    return "adjacent" if frozenset((persona_group, posting_group)) in ADJACENT else "cross"


# ------------------------------------------------------------------ loading
def load_postings(path: Path) -> list[PostingView]:
    """Postings with `requirements` and `group` (scripts/fetch_diverse.py output, or the fixture)."""
    views = []
    for i, p in enumerate(read_jsonl(path), start=1):
        if not p.get("requirements"):
            continue
        published = p.get("published_at")
        views.append(PostingView(
            id=i, title=p["title"], company=p["company"], description=p.get("description", ""), city=p.get("city"),
            province=p.get("province"), country=p.get("country"), location_text=p.get("location_text"),
            work_mode=p.get("work_mode") or "unknown", salary_min=p.get("salary_min"),
            salary_max=p.get("salary_max"), salary_unit=p.get("salary_unit") or "unknown",
            salary_currency=p.get("salary_currency"),
            published_at=datetime.fromisoformat(published) if published else None,
            status="active", requirements=Requirements(**p["requirements"]), profession=p["group"]))
    return views


def load_personas(path: Path) -> list[tuple[str, str, ProfileView]]:
    """(key, group, profile) per persona; fact embeddings from the configured embedder."""
    from ai.embeddings import embed_one

    out = []
    for n, p in enumerate(read_jsonl(path), start=1):
        facts = [FactView(id=i, kind=f["kind"], value=f["value"], level=f.get("level"), years=f.get("years"),
                          evidence_quote=f.get("evidence_quote"), embedding=list(embed_one(f["value"])))
                 for i, f in enumerate(p["facts"], start=1)]
        out.append((p["key"], p["group"], ProfileView(user_id=n, facts=facts, **p["preferences"])))
    return out


def reference_now(path: Path) -> datetime:
    """'Now' for the posted-window gate: the day the postings were fetched (reproducible re-runs)."""
    days = [r["fetched_at"] for r in read_jsonl(path) if r.get("fetched_at")]
    return datetime.fromisoformat(max(days)) if days else datetime.now(UTC)


# ------------------------------------------------------------------ scoring
def score_all(personas: list[tuple[str, str, ProfileView]], postings: list[PostingView],
              now: datetime) -> list[PairResult]:
    from ml.score import score_many
    from ml.scorers import must_coverage

    by_id = {p.id: p for p in postings}
    out = []
    for key, group, profile in personas:
        for m in score_many(profile, postings, now):
            post = by_id[m.posting_id]
            scorer = m.fit_label if m.fit_label in ("strong", "possible") else "not"
            shown = scorer if m.eligibility != "FAIL" else "not"
            out.append(PairResult(persona=key, persona_group=group, posting_id=post.id, posting_group=post.profession,
                                  kind=kind_of(group, post.profession), fit=m.fit, scorer_label=scorer,
                                  shown_label=shown, title=post.title, company=post.company,
                                  must_coverage=must_coverage(profile, post)))
    return out


# ------------------------------------------------------------------ metrics
def confusion(pairs: list[PairResult], view: str) -> dict[str, Counter]:
    """kind -> Counter(label) for one label view ("scorer" or "shown")."""
    table = {k: Counter() for k in KINDS}
    for p in pairs:
        table[p.kind][getattr(p, f"{view}_label")] += 1
    return table


def _rate(num: int, den: int) -> float | None:
    return num / den if den else None


def summarize(pairs: list[PairResult], view: str) -> dict:
    """The headline numbers for one view. Rates are None when there is no pair of that kind."""
    t = confusion(pairs, view)
    n = {k: sum(t[k].values()) for k in KINDS}
    dist = Counter(getattr(p, f"{view}_label") for p in pairs)
    return {
        "pairs": len(pairs), "same": n["same"], "adjacent": n["adjacent"], "cross": n["cross"],
        "false_strong_cross": t["cross"]["strong"],
        "false_strong_rate_cross": _rate(t["cross"]["strong"], n["cross"]),
        "false_possible_or_strong_rate_cross": _rate(t["cross"]["strong"] + t["cross"]["possible"], n["cross"]),
        "same_recall": _rate(t["same"]["strong"] + t["same"]["possible"], n["same"]),
        "same_strong_rate": _rate(t["same"]["strong"], n["same"]),
        "distribution": {lab: dist[lab] for lab in LABELS},
    }


# ------------------------------------------------------------------ report
def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def confusion_rows(pairs: list[PairResult], view: str, name: str) -> list[str]:
    t = confusion(pairs, view)
    rows = []
    for k in KINDS:
        total = sum(t[k].values())
        if total:
            rows.append(f"| {name} | {k} | {total} | " + " | ".join(str(t[k][lab]) for lab in LABELS) + " |")
    return rows


def fit_stats(pairs: list[PairResult]) -> dict[str, dict[str, float]]:
    """Mean, median and 90th percentile fit per kind: how far apart same and cross pairs are before any threshold."""
    import numpy as np

    out = {}
    for k in KINDS:
        fits = [p.fit for p in pairs if p.kind == k]
        if fits:
            out[k] = {"mean": float(np.mean(fits)), "median": float(np.median(fits)),
                      "p90": float(np.percentile(fits, 90)), "max": float(np.max(fits))}
    return out


def to_markdown(pairs: list[PairResult], scorer_name: str, worst: int = 10) -> str:
    personas = sorted({(p.persona, p.persona_group) for p in pairs}, key=lambda x: (x[1], x[0]))
    groups = Counter(p.posting_group for p in pairs if p.persona == personas[0][0]) if personas else Counter()
    lines = [f"Scorer: {scorer_name}. Postings: {sum(groups.values())} ("
             + ", ".join(f"{g} {c}" for g, c in sorted(groups.items())) + f"). Personas: {len(personas)}. "
             f"Pairs: {len(pairs)}.", "",
             "Fit by kind (before any threshold): " + "; ".join(
                 f"{k} mean {v['mean']:.3f}, median {v['median']:.3f}, p90 {v['p90']:.3f}, max {v['max']:.3f}"
                 for k, v in fit_stats(pairs).items()), ""]
    for view, title in (("scorer", "Scorer label (fit label after the skill floors; weak = not)"),
                        ("shown", "Shown label (as the feed: a FAIL gate also = not)")):
        s = summarize(pairs, view)
        lines += [f"### {title}", "",
                  f"- **False strong rate on cross-group pairs: {_pct(s['false_strong_rate_cross'])}** "
                  f"({s['false_strong_cross']} of {s['cross']})",
                  f"- Cross-group pairs called strong or possible: {_pct(s['false_possible_or_strong_rate_cross'])}",
                  f"- Same-group recall (strong or possible): {_pct(s['same_recall'])}; same-group strong: "
                  f"{_pct(s['same_strong_rate'])} (of {s['same']})",
                  "- Distribution: " + ", ".join(f"{lab} {s['distribution'][lab]}" for lab in LABELS), "",
                  "| persona | kind | pairs | strong | possible | not |", "|---|---|---:|---:|---:|---:|"]
        for key, group in personas:
            lines += confusion_rows([p for p in pairs if p.persona == key], view, f"{key} ({group})")
        lines += confusion_rows(pairs, view, "**total**")
        lines.append("")
    bad = sorted((p for p in pairs if p.kind == "cross" and p.scorer_label == "strong"), key=lambda p: -p.fit)
    if bad:
        lines += [f"### Worst cross-group strongs (scorer label, top {min(worst, len(bad))} of {len(bad)})", "",
                  "| persona | posting group | title | company | fit | must-have coverage |",
                  "|---|---|---|---|---:|---:|"]
        for p in bad[:worst]:
            cov = "-" if p.must_coverage is None else f"{p.must_coverage:.2f}"
            lines.append(f"| {p.persona} ({p.persona_group}) | {p.posting_group} | {p.title[:60]} | "
                         f"{p.company[:30]} | {p.fit:.3f} | {cov} |")
    return "\n".join(lines)


def run(postings_path: Path, personas_path: Path) -> tuple[list[PairResult], str]:
    from ml.score import active_scorer_name

    postings = load_postings(postings_path)
    personas = load_personas(personas_path)
    return score_all(personas, postings, reference_now(postings_path)), active_scorer_name()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, help="directory with postings_extracted.jsonl and personas.jsonl")
    ap.add_argument("--postings", type=Path, help="postings JSONL with requirements and group")
    ap.add_argument("--personas", type=Path, help="personas JSONL with facts, group and preferences")
    ap.add_argument("--worst", type=int, default=10, help="how many cross-group strongs to list")
    ap.add_argument("--json", dest="json_out", type=Path, help="also write the summaries and pairs as JSON")
    args = ap.parse_args(argv)
    base = args.data or FIXTURE_DIR
    postings = args.postings or base / ("postings_extracted.jsonl" if args.data else "postings.jsonl")
    personas = args.personas or base / "personas.jsonl"
    pairs, scorer = run(postings, personas)
    report = to_markdown(pairs, scorer, args.worst)
    print(report)
    log_markdown_report("calibrada-crossdomain", scorer, report, {"scorer": scorer, "postings": postings.name})
    if args.json_out:
        args.json_out.write_text(json.dumps({
            "scorer": scorer, "postings": str(postings.name), "fit": fit_stats(pairs),
            "summary": {v: summarize(pairs, v) for v in ("scorer", "shown")},
            "pairs": [asdict(p) for p in pairs]}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
