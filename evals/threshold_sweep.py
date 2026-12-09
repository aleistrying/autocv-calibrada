"""Threshold sweep: how the strong / possible / not label would change with other cut-offs.

    python -m evals.threshold_sweep                     # the team's labelled fixtures, fixture extraction
    python -m evals.threshold_sweep --extract           # same labels, postings and CVs re-extracted by the
                                                        # configured LLM (a real model needs LLM_PROVIDER)
    python -m evals.threshold_sweep --email E --ratings PATH --column combined_fit
                                                        # any database (DATABASE_URL) + a 1-5 score column

For every pair it scores the posting once with the weighted scorer, then relabels it for each grid point:
the strong fit threshold (default grid 0.65-0.85) and the strong must-have skill floor (default 0.50-0.75).
The "possible" threshold (0.45) and floor (0.25) stay as they are. The label is the one the feed shows: weak
or a FAIL gate is "not", and an open years question still caps strong at possible (`ml.score.cap_label`).

Reported per grid point: macro-F1 of the 3-class label against the truth, accuracy, how many pairs are called
strong, strong precision / recall, and false strong. Truth and false strong depend on the source:
- fixtures: the label in data/labels/labels_sample.csv; false strong = called strong, labelled "not";
- ratings (1-5): strong >= 4, possible >= 3, otherwise not; false strong = called strong, rated <= 2, the same
  rule as evals/agreement.py.
This command only reports. It never changes DEFAULT_THRESHOLDS or SKILL_FLOOR (those change in ml/score.py, in a
reviewed PR; see docs/EXPERIMENTS.md, "Threshold sweep"). The fixture labels come from a rubric script and a
tracker's 1-5 scores from its own formula: neither is a person's judgement. Only ids and numbers are printed.
Strong also needs skill evidence (ml.score.fit_label): a pair whose posting lists no hard skills is never strong.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from evals.metrics import binary_prf, class_report
from evals.tracking import log_markdown_report
from ml.contracts import PostingView, ProfileView
from ml.gates import eligibility
from ml.labels import read_label_rows
from ml.score import DEFAULT_THRESHOLDS, SKILL_FLOOR, cap_label, fit_label, score_many
from ml.scorers import must_coverage, nice_coverage

CLASSES = ["strong", "possible", "not"]
STRONG_GRID = [0.65, 0.70, 0.75, 0.80, 0.85]
FLOOR_GRID = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75]
FALSE_STRONG_MAX = 2  # ratings mode: a strong label rated this low or lower is a false strong (as in agreement)


@dataclass(frozen=True)
class Pair:
    """One scored (profile, posting) pair: what the label needs, plus the truth to compare with."""
    fit: float
    cov: float | None  # must-have coverage; None when the posting lists no must-have skill
    elig: str  # PASS | UNKNOWN | FAIL
    years_unknown: bool  # experience gate UNKNOWN: strong is capped at possible
    truth: str  # strong | possible | not
    bad: bool  # counts as a false strong if called strong (labelled not / rated <= 2)
    nice: float | None = None  # nice-to-have coverage, the skill evidence for strong when cov is None


def rating_class(rating: float) -> str:
    """A 1-5 rating as a class: 4 or more = strong, 3 or more = possible, else not."""
    return "strong" if rating >= 4 else "possible" if rating >= 3 else "not"


def shown_label(pair: Pair, strong: float, floor: float) -> str:
    """The label the feed would show at this grid point (weak or FAIL = not)."""
    thresholds = {"strong": strong, "possible": DEFAULT_THRESHOLDS["possible"]}
    floors = {"strong": floor, "possible": SKILL_FLOOR["possible"]}
    label = fit_label(pair.fit, pair.cov, thresholds, pair.elig, floors, nice=pair.nice)
    if label == "strong" and pair.years_unknown:
        label = "possible"
    return label if pair.elig != "FAIL" and label in ("strong", "possible") else "not"


def evaluate(pairs: list[Pair], strong: float, floor: float) -> dict[str, float]:
    pred = [shown_label(p, strong, floor) for p in pairs]
    truth = [p.truth for p in pairs]
    rep = class_report(truth, pred, labels=CLASSES)
    sp, sr, _ = binary_prf([int(t == "strong") for t in truth], [int(x == "strong") for x in pred])
    return {"strong": strong, "floor": floor, "macro_f1": rep["macro_f1"], "accuracy": rep["accuracy"],
            "called_strong": float(pred.count("strong")), "strong_precision": sp, "strong_recall": sr,
            "false_strong": float(sum(1 for p, x in zip(pairs, pred, strict=True) if x == "strong" and p.bad))}


def sweep(pairs: list[Pair], strongs: list[float] = STRONG_GRID, floors: list[float] = FLOOR_GRID) -> list[dict]:
    return [evaluate(pairs, s, f) for s in strongs for f in floors]


def score_pairs(profile: ProfileView, postings: list[PostingView], truth: dict[int, tuple[str, bool]],
                now=None) -> list[Pair]:
    """Score `postings` for `profile` once (weighted scorer) and keep what the label needs."""
    from ml.fixture_views import REFERENCE_NOW

    by_id = {p.id: p for p in postings}
    out = []
    for m in score_many(profile, postings, now or REFERENCE_NOW, active="weighted"):
        cls, bad = truth[m.posting_id]
        posting = by_id[m.posting_id]
        out.append(Pair(fit=m.fit, cov=must_coverage(profile, posting), elig=eligibility(m.gates),
                        years_unknown=cap_label("strong", m.gates) != "strong", truth=cls, bad=bad,
                        nice=nice_coverage(profile, posting)))
    return out


# ------------------------------------------------------------------ sources
def extracted_profile(user_key: str) -> ProfileView:
    """A fixture user's profile with facts extracted from their CV file by the configured LLM (through redact)."""
    from ai.embeddings import embed_one
    from ai.extract import extract_facts
    from ml.contracts import FactView
    from ml.fixture_views import FIXTURES, _jsonl

    user = next(u for u in _jsonl("users.jsonl") if u["key"] == user_key)
    drafts, _ = extract_facts((FIXTURES / f"cv_{user_key}.txt").read_text(encoding="utf-8"))
    facts = [FactView(id=i, kind=f.kind, value=f.value, level=f.level, years=f.years,
                      evidence_quote=f.evidence_quote, embedding=list(embed_one(f.value)))
             for i, f in enumerate(drafts, start=1)]
    return ProfileView(user_id=1 if user_key == "ana" else 2, facts=facts, **user["preferences"])


def fixture_pairs(extract: bool = False, labels_path: Path | None = None) -> list[Pair]:
    """The labelled fixture pairs (active postings), as the matching suite builds them.

    extract=True replaces the fixture requirements and facts with what the configured LLM extracts from the
    posting descriptions and the CV files, so the sweep sees a real extractor's output."""
    from ai.extract import extract_requirements
    from evals.suites.matching import LABELS
    from ml.fixture_views import posting_views, profile_view, source_id_to_view_id

    labels = read_label_rows(labels_path or LABELS)
    id_map = source_id_to_view_id()
    views = {v.id: v for v in posting_views() if v.status == "active"}
    if extract:
        views = {i: v.model_copy(update={"requirements": extract_requirements(v.description)})
                 for i, v in views.items()}
    pairs = []
    for user in sorted({r["user"] for r in labels}):
        truth = {id_map[r["posting_source_id"]]: (r["label"], r["label"] == "not") for r in labels
                 if r["user"] == user and id_map.get(r["posting_source_id"]) in views}
        profile = extracted_profile(user) if extract else profile_view(user)
        pairs += score_pairs(profile, [views[i] for i in truth], truth)
    return pairs


def ratings_pairs(email: str, ratings_path: str, column: str) -> list[Pair]:
    """One user's postings in the DATABASE_URL database, with the truth from one 1-5 rating column."""
    from datetime import UTC, datetime

    from sqlalchemy import select

    from backend.app.db import SessionLocal
    from backend.app.models import Posting, User
    from backend.app.services.jobs import posting_view, profile_view
    from evals.agreement import load_ratings

    ratings, _ = load_ratings(ratings_path, [column])
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            raise ValueError("no user with that email in this database")
        rated = {sid: r[column] for sid, r in ratings.items() if r.get(column) is not None}
        postings = session.scalars(select(Posting).where(Posting.scope == "public",  # pasted jobs never tune thresholds
                                                    Posting.source_id.in_(list(rated)))).all()
        seen: dict[str, PostingView] = {}
        for p in postings:
            seen.setdefault(p.source_id, posting_view(p))  # first posting wins on a clash, as in agreement
        views = list(seen.values())
        sid_of = {v.id: sid for sid, v in seen.items()}
        truth = {v.id: (rating_class(rated[sid_of[v.id]]), rated[sid_of[v.id]] <= FALSE_STRONG_MAX)
                 for v in views}
        return score_pairs(profile_view(session, user), views, truth, datetime.now(UTC))


# ------------------------------------------------------------------ report
def to_markdown(rows: list[dict], n: int, truth_counts: dict[str, int]) -> str:
    best = max(rows, key=lambda r: (r["macro_f1"], -r["false_strong"]))
    default = (DEFAULT_THRESHOLDS["strong"], SKILL_FLOOR["strong"])
    lines = [f"Pairs: {n} (truth: " + ", ".join(f"{c} {truth_counts.get(c, 0)}" for c in CLASSES) + ")",
             "Marks: * = current default, + = best macro-F1 (ties: fewer false strong)", "",
             "| strong | floor | macro-F1 | accuracy | called strong | strong P | strong R | false strong |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        mark = ("*" if (r["strong"], r["floor"]) == default else "") + ("+" if r is best else "")
        lines.append(f"| {r['strong']:.2f}{mark} | {r['floor']:.2f} | {r['macro_f1']:.3f} | {r['accuracy']:.3f} | "
                     f"{r['called_strong']:.0f} | {r['strong_precision']:.3f} | {r['strong_recall']:.3f} | "
                     f"{r['false_strong']:.0f} |")
    return "\n".join(lines)


def _grid(text: str | None, default: list[float]) -> list[float]:
    return [float(x) for x in text.split(",")] if text else default


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--extract", action="store_true", help="fixtures re-extracted by the configured LLM")
    ap.add_argument("--email", help="ratings mode: the user whose postings are scored (DATABASE_URL)")
    ap.add_argument("--ratings", help="ratings mode: CSV with posting_id + 1-5 rating columns")
    ap.add_argument("--column", default="combined_fit", help="ratings mode: the rating column used as truth")
    ap.add_argument("--strong", help="comma-separated strong thresholds (default 0.65,...,0.85)")
    ap.add_argument("--floor", help="comma-separated strong skill floors (default 0.50,...,0.75)")
    ap.add_argument("--json", dest="json_out", help="also write the rows as JSON to this path")
    args = ap.parse_args(argv)
    if bool(args.email) != bool(args.ratings):
        ap.error("--email and --ratings go together")
    pairs = (ratings_pairs(args.email, args.ratings, args.column) if args.email
             else fixture_pairs(extract=args.extract))
    rows = sweep(pairs, _grid(args.strong, STRONG_GRID), _grid(args.floor, FLOOR_GRID))
    counts = {c: sum(p.truth == c for p in pairs) for c in CLASSES}
    report = to_markdown(rows, len(pairs), counts)
    print(report)
    log_markdown_report("calibrada-threshold-sweep", "ratings" if args.email else "fixtures", report,
                        {"n": len(pairs), "truth_column": args.column if args.email else "fixture labels"})
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({"n": len(pairs), "truth": counts, "rows": rows}, indent=2),
                                       encoding="utf-8")


if __name__ == "__main__":
    main()
