"""Human agreement: how well AutoCV's per-posting fit agrees with one person's own hand ratings of jobs.

    python -m evals.agreement --email you@example.com --ratings PATH [--json OUT]

The ratings CSV has a `posting_id` column (the posting's `source_id` in the DB) and one or more rating
columns, 1 (bad fit) to 5 (great fit), half points allowed, e.g. `skill_fit` and `combined_fit`. A blank or
text cell skips that posting for that column only. The DB is the one in DATABASE_URL; the user's stored matches
are read as they are (run the app or a rescore first so they are current).

Reports, per rating column: Spearman between AutoCV's fit and the rating, a label x rating count table
(strong / possible / weak / blocked, where blocked = a FAIL gate), and "false strong" = postings labelled
strong that the person rated 2 or lower. Only ids, numbers and labels are printed: never posting text or CV.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path

from sqlalchemy import select

from backend.app.db import SessionLocal
from backend.app.models import Match, Posting, User
from evals.tracking import log_run

LABELS = ["strong", "possible", "weak", "blocked"]
RATINGS = [1, 2, 3, 4, 5]
FALSE_STRONG_MAX = 2  # a "strong" label the person rated this low or lower is a false strong


# ------------------------------------------------------------------ statistics
def average_ranks(values: list[float]) -> list[float]:
    """1-based ranks; tied values all get the average of the ranks they span."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1  # positions i..j hold ranks i+1..j+1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def pearson(x: list[float], y: list[float]) -> float | None:
    """Pearson correlation; None when there are fewer than 2 points or one side never varies."""
    if len(x) != len(y) or len(x) < 2:
        return None
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def spearman(x: list[float], y: list[float]) -> float | None:
    """Spearman rank correlation = Pearson on average ranks (handles ties)."""
    return pearson(average_ranks(x), average_ranks(y))


# ------------------------------------------------------------------ inputs
# A rating, optionally followed by a note the person typed after it: "5", "4,5", "1.5 interest-only".
_LEADING_NUMBER = re.compile(r"^(\d+(?:[.,]\d+)?)(?:\s+\S.*)?$")


def _number(cell: str) -> float | None:
    """The rating in a cell: a plain number, a comma decimal, or a number with a trailing note; None for text.
    A cell like "5 interest-only" used to count as text, so that posting silently left the table."""
    match = _LEADING_NUMBER.match(cell)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", "."))
    except ValueError:
        return None


def load_ratings(path: str | Path, only: list[str] | None = None
                 ) -> tuple[dict[str, dict[str, float | None]], list[str]]:
    """Read the ratings CSV. Returns ({posting_id: {column: rating or None}}, rating column names).

    Real tracking sheets mix ratings with notes, so: a column counts as a rating column when it holds at least one
    number (or when it is named in `only`); half points such as 4.5 are kept; a text cell inside a rating column is
    skipped like a blank one. A number outside 1..5 is still an error, because it means the wrong column or scale."""
    with open(path, encoding="utf-8-sig", newline="") as f:  # -sig: a sheet saved by Excel starts with a BOM
        reader = csv.DictReader(f)
        reader.fieldnames = [c.strip() for c in reader.fieldnames or []]
        fields = reader.fieldnames
        if "posting_id" not in fields:
            raise ValueError("ratings CSV needs a posting_id column")
        rows = list(reader)
        candidates = only or [c for c in fields if c != "posting_id"]
        missing = [c for c in candidates if c not in fields]
        if missing:
            raise ValueError(f"ratings CSV has no column {missing[0]}")
        columns = [c for c in candidates
                   if only or any(_number((r.get(c) or "").strip()) is not None for r in rows)]
        ratings: dict[str, dict[str, float | None]] = {}
        for row in rows:
            pid = (row.get("posting_id") or "").strip()
            if not pid:
                continue
            values: dict[str, float | None] = {}
            for c in columns:
                value = _number((row.get(c) or "").strip())
                if value is not None and not RATINGS[0] <= value <= RATINGS[-1]:
                    raise ValueError(f"rating {c}={value} for {pid} is outside 1..5")
                values[c] = value
            # The same posting on two rows keeps the first rating it has per column (a blank never erases one).
            earlier = ratings.get(pid, {})
            ratings[pid] = {c: earlier[c] if earlier.get(c) is not None else v for c, v in values.items()}
    return ratings, columns


def display_label(result: dict) -> str:
    """The label the user sees: a FAIL gate shows as blocked whatever the fit label says."""
    return "blocked" if result.get("eligibility") == "FAIL" else result["fit_label"]


def load_matches(session, email: str) -> dict[str, tuple[float, str]]:
    """{source_id: (fit, display label)} from the stored matches of one user."""
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        raise ValueError("no user with that email in this database")
    rows = session.execute(select(Posting.source_id, Match.result)
                           .join(Match, Match.posting_id == Posting.id)
                           .where(Match.user_id == user.id, Posting.scope == "public")  # never a pasted job
                           .order_by(Posting.id)).all()
    out: dict[str, tuple[float, str]] = {}
    for source_id, result in rows:
        out.setdefault(source_id, (float(result["fit"]), display_label(result)))  # first posting wins on a clash
    return out


# ------------------------------------------------------------------ the report
def _bucket(rating: float) -> int:
    """Table column for a rating: half points round up (4.5 -> 5), so the table keeps its five columns."""
    return min(RATINGS[-1], int(rating + 0.5))


def agreement(matches: dict[str, tuple[float, str]], ratings: dict[str, dict[str, int | None]],
              columns: list[str]) -> dict:
    """Join on posting id and compute Spearman, the label x rating table and false strong per column."""
    joined = sorted(pid for pid in ratings if pid in matches)
    unknown = sorted(pid for pid in ratings if pid not in matches)
    per_column = {}
    for col in columns:
        pairs = [(matches[pid], ratings[pid][col]) for pid in joined if ratings[pid].get(col) is not None]
        table = {label: {str(r): 0 for r in RATINGS} for label in LABELS}
        for (_, label), rating in pairs:
            table[label][str(_bucket(rating))] += 1
        rho = spearman([fit for (fit, _), _ in pairs], [float(r) for _, r in pairs])
        per_column[col] = {
            "n": len(pairs),
            "unrated": len(joined) - len(pairs),  # joined postings with no rating in this column: counted, not lost
            "spearman": None if rho is None else round(rho, 4),
            "table": table,
            "strong": sum(table["strong"].values()),
            "false_strong": sum(1 for (_, label), r in pairs if label == "strong" and r <= FALSE_STRONG_MAX),
        }
    return {"joined": len(joined), "unknown_ids": len(unknown), "columns": per_column}


def to_markdown(report: dict) -> str:
    """Compact markdown: one summary table, then one label x rating table per column."""
    lines = [f"Joined postings: {report['joined']} (rated ids not found in the DB: {report['unknown_ids']})", "",
             "| rating column | n | unrated | Spearman | strong | false strong (rated <= 2) |",
             "|---|---|---|---|---|---|"]
    for col, c in report["columns"].items():
        rho = "n/a" if c["spearman"] is None else f"{c['spearman']:.3f}"
        lines.append(f"| {col} | {c['n']} | {c['unrated']} | {rho} | {c['strong']} | {c['false_strong']} |")
    for col, c in report["columns"].items():
        lines += ["", f"{col}: label x rating", "", "| label | 1 | 2 | 3 | 4 | 5 |", "|---|---|---|---|---|---|"]
        for label in LABELS:
            lines.append(f"| {label} | " + " | ".join(str(c["table"][label][str(r)]) for r in RATINGS) + " |")
    return "\n".join(lines)


def log_agreement(report: dict, text: str) -> bool:
    """One MLflow run in "calibrada-human-agreement" with the printed numbers. The email and the ratings path
    are personal and never logged; the table holds only counts and labels."""
    metrics: dict[str, float] = {"joined": report["joined"], "unknown_ids": report["unknown_ids"]}
    for col, c in report["columns"].items():
        metrics |= {f"{col}.n": c["n"], f"{col}.unrated": c["unrated"], f"{col}.strong": c["strong"],
                    f"{col}.false_strong": c["false_strong"]}
        if c["spearman"] is not None:
            metrics[f"{col}.spearman"] = c["spearman"]
    params = {"rating_columns": ",".join(report["columns"]), "false_strong_max": FALSE_STRONG_MAX}
    return log_run("calibrada-human-agreement", "agreement", params, metrics, texts={"agreement.md": text})


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ratings", required=True, help="CSV with posting_id + 1-5 rating columns (half points ok)")
    ap.add_argument("--columns", help="comma-separated rating columns to use (default: every numeric column)")
    ap.add_argument("--email", required=True, help="the user whose stored matches are compared")
    ap.add_argument("--json", dest="json_out", help="also write the report as JSON to this path")
    args = ap.parse_args(argv)
    ratings, columns = load_ratings(args.ratings, args.columns.split(",") if args.columns else None)
    with SessionLocal() as session:
        report = agreement(load_matches(session, args.email), ratings, columns)
    text = to_markdown(report)
    print(text)
    log_agreement(report, text)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
