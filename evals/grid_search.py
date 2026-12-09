"""Grid search over every label setting, with cross-validation, so a Strong rule is chosen on evidence.

    python scripts/dev.py grid                         # rubric + cross-domain sets (offline, no keys)
    python scripts/dev.py grid --silver PATH           # + the silver (AI-labelled) pairs from a Pair Labeler CSV
    python scripts/dev.py grid --db PATH               # + label counts on a real run's database (counts only)

What is searched, every combination (see GRID below):
- the strong and possible fit thresholds;
- the must-have skill floor for strong and for possible;
- whether a job that lists no hard skills may be strong (main: yes; feat/ml-strong-calibration: no);
- a floor per section for strong ("weighted thresholds"): strong also needs each KNOWN section at or above its
  floor (an unknown section is not evidence against the job);
- the section weights, in steps of 5 that sum to 100.

Each (profile, posting) pair is scored once (gates + the weighted scorer's section values); every grid point then
only re-weights and relabels, so the search runs on a laptop in minutes.

The sets, and what each one can and cannot tell us:
- rubric: data/labels/labels_sample.csv, 64 active pairs labelled by a SCRIPT that applies the rubric
  (labeller = synthetic-rubric). Macro-F1 on it is agreement with that script, not with a person.
- silver (AI-labelled): every Pair Labeler row, over the 50 synthetic personas in data/labels. Most justifications
  start "[AI draft" or "[AI clear-case]" (an LLM drafted them); the few without a tag are counted separately but
  kept, as the owner asked: the whole file is treated as AI-labelled, never as human labels. The CSV stays outside
  the repo; only counts are printed.
- cross-domain: every persona x every active posting whose profession is neither the persona's nor a related
  one (RELATED_PROFESSIONS in data/labels/generate_pairs.py). Weak labels: such a pair should never be strong.
  The false-strong rate on it is the main objective.

Cross-validation: postings are split into K folds. For each fold the grid point is chosen on the other folds
(highest pooled macro-F1 on the labelled pairs with a cross-domain false-strong rate <= MAX_CROSS_FS, ties to the
point closest to the current defaults) and scored on the held-out fold, so the reported numbers are not the
numbers the point was picked on.

Every grid point with its whole-data metrics goes to a CSV outside the repo (default ~/autocv-local/evals/grid/).
Nothing here changes the product's settings: ml/score.py does, in a reviewed PR.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from backend.app.config import REPO_ROOT
from backend.app.shared import read_jsonl
from evals.tracking import log_markdown_report
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import eligibility, evaluate_gates
from ml.score import cap_label
from ml.scorers import FRESHNESS_PENALTY, WEIGHTS, WeightedScorer, is_stale, must_coverage, nice_coverage

SECTIONS = ["skills", "experience", "location", "education", "domain", "preferences"]
CLASSES = ["strong", "possible", "not"]
K_FOLDS = 5
MAX_CROSS_FS = 0.01  # a chosen point may call at most 1% of cross-domain pairs strong
LABELS_DIR = REPO_ROOT / "data" / "labels"
DEFAULT_OUT = Path.home() / "autocv-local" / "evals" / "grid"

# The grid. Section floors apply to strong only; education is left out because it is already a gate.
GRID = {
    "strong": [0.65, 0.70, 0.75, 0.80],
    "possible": [0.40, 0.45, 0.50],
    "floor_strong": [0.50, 0.60, 0.70, 0.80],
    "floor_possible": [0.25, 0.40],
    "unknown_skills_strong": [1, 0],  # 1 = main (a job listing no hard skills may be strong), 0 = this branch
    "min_skills": [0.0, 0.50, 0.75],
    "min_experience": [0.0, 0.50],
    "min_location": [0.0, 0.50],
    "min_domain": [0.0, 0.50],
    "min_preferences": [0.0, 0.50],
}
MIN_SECTIONS = ["skills", "experience", "location", "domain", "preferences"]
# Weights in steps of 5 that sum to 100 (the current 40/15/15/10/10/10 is one of them).
WEIGHT_STEPS = {"skills": [40, 50, 60], "experience": [10, 15, 20], "location": [5, 10, 15],
                "education": [5, 10], "domain": [5, 10], "preferences": [5, 10, 15]}

MAIN = {"strong": 0.70, "possible": 0.45, "floor_strong": 0.50, "floor_possible": 0.25, "unknown_skills_strong": 1,
        **{f"min_{s}": 0.0 for s in MIN_SECTIONS}, "weights": tuple(WEIGHTS[s] for s in SECTIONS)}
BRANCH = {**MAIN, "floor_strong": 0.70, "unknown_skills_strong": 0}


def weight_options() -> list[tuple[int, ...]]:
    out = [tuple(c) for c in itertools.product(*(WEIGHT_STEPS[s] for s in SECTIONS)) if sum(c) == 100]
    return sorted(out, key=lambda w: w != MAIN["weights"])  # the current weights first


# ------------------------------------------------------------------ pairs
@dataclass
class Table:
    """One row per (profile, posting) pair: what the label needs, as arrays."""
    cats: list = field(default_factory=list)  # section values, NaN = unknown
    stale: list = field(default_factory=list)
    cov: list = field(default_factory=list)  # must-have coverage, NaN = no hard must-haves
    nice: list = field(default_factory=list)  # nice-to-have coverage, NaN = none listed
    elig: list = field(default_factory=list)  # 0 PASS, 1 UNKNOWN, 2 FAIL
    years_unknown: list = field(default_factory=list)
    aim_high_differs: list = field(default_factory=list)  # the education gate changes under aim_high
    alt_cats: list = field(default_factory=list)  # the same pair with degree_strictness="aim_high"
    alt_elig: list = field(default_factory=list)
    alt_years_unknown: list = field(default_factory=list)  # the strong cap (years question or degree stretch)
    truth: list = field(default_factory=list)  # 0 strong, 1 possible, 2 not, -1 none
    set_id: list = field(default_factory=list)  # 0 rubric, 1 silver, 2 cross-domain, 3 same-profession, 4 db
    fold: list = field(default_factory=list)

    def add(self, profile: ProfileView, postings: list[PostingView], now: datetime, truth: dict[int, int],
            set_id: int, fold: dict[int, int]) -> None:
        ws = WeightedScorer(now)
        aim_high = profile.model_copy(update={"degree_strictness": "aim_high"})
        for p in postings:
            gates = evaluate_gates(profile, p, now)
            _, _, cats = ws.breakdown(profile, p, gates)
            alt_gates = evaluate_gates(aim_high, p, now)
            alt_cats = ws.breakdown(aim_high, p, alt_gates)[2]
            cov, nice = must_coverage(profile, p), nice_coverage(profile, p)
            self.cats.append([np.nan if cats[s] is None else cats[s] for s in SECTIONS])
            self.alt_cats.append([np.nan if alt_cats[s] is None else alt_cats[s] for s in SECTIONS])
            self.stale.append(is_stale(profile, p, now))
            self.cov.append(np.nan if cov is None else cov)
            self.nice.append(np.nan if nice is None else nice)
            self.elig.append(["PASS", "UNKNOWN", "FAIL"].index(eligibility(gates)))
            self.alt_elig.append(["PASS", "UNKNOWN", "FAIL"].index(eligibility(alt_gates)))
            self.years_unknown.append(cap_label("strong", gates) != "strong")
            self.alt_years_unknown.append(cap_label("strong", alt_gates) != "strong")
            self.aim_high_differs.append(alt_gates != gates)
            self.truth.append(truth.get(p.id, -1))
            self.set_id.append(set_id)
            self.fold.append(fold.get(p.id, 0))

    def arrays(self) -> dict[str, np.ndarray]:
        return {k: np.array(v, dtype=float if k in ("cats", "alt_cats", "cov", "nice") else int)
                for k, v in self.__dict__.items()}


def labels(a: dict[str, np.ndarray], fit: np.ndarray, p: dict, mins: np.ndarray, alt: bool = False) -> np.ndarray:
    """The label the feed shows (0 strong, 1 possible, 2 not), as ml.score.fit_label + cap_label, vectorized."""
    cats, elig = (a["alt_cats"], a["alt_elig"]) if alt else (a["cats"], a["elig"])
    capped = a["alt_years_unknown"] if alt else a["years_unknown"]
    cov, nice = a["cov"], a["nice"]
    evidence = np.where(np.isnan(cov), nice, cov)
    if p["unknown_skills_strong"]:  # main: no must-haves = no floor
        strong_floor = np.isnan(cov) | (cov >= p["floor_strong"])
    else:
        strong_floor = ~np.isnan(evidence) & (evidence >= p["floor_strong"])
    sections_ok = np.all(np.isnan(cats) | (cats >= mins), axis=1)
    raw_strong = (fit >= p["strong"]) & strong_floor & sections_ok
    poss_floor = np.isnan(cov) | (cov >= np.where(elig == 0, p["floor_possible"], 0.5))
    possible = (raw_strong & (capped == 1)) | (~raw_strong & (fit >= p["possible"]) & poss_floor)
    out = np.full(len(fit), 2)
    out[possible] = 1
    out[raw_strong & (capped == 0)] = 0
    out[elig == 2] = 2
    return out


def fit_for(a: dict[str, np.ndarray], weights: tuple[int, ...], alt: bool = False) -> np.ndarray:
    """The weighted fit, renormalized over the known sections, minus the freshness penalty (as WeightedScorer)."""
    cats = a["alt_cats"] if alt else a["cats"]
    w = np.array(weights, dtype=float)
    known = ~np.isnan(cats)
    num = np.where(known, cats * w, 0.0).sum(axis=1)
    den = np.where(known, w, 0.0).sum(axis=1)
    fit = np.where(den > 0, num / np.where(den > 0, den, 1), 0.0)
    return np.maximum(0.0, fit - FRESHNESS_PENALTY * a["stale"])


# ------------------------------------------------------------------ metrics from confusion counts
def macro_f1(conf: np.ndarray) -> float:
    """Mean F1 over the three classes of a 3x3 confusion (rows truth, cols prediction)."""
    f1 = []
    for c in range(3):
        tp, fp, fn = conf[c, c], conf[:, c].sum() - conf[c, c], conf[c, :].sum() - conf[c, c]
        f1.append(2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0)
    return float(np.mean(f1))


def strong_pr(conf: np.ndarray) -> tuple[float, float]:
    called, real = conf[:, 0].sum(), conf[0, :].sum()
    return (conf[0, 0] / called if called else 0.0), (conf[0, 0] / real if real else 0.0)


@dataclass
class Counts:
    """Per-fold counts for one grid point: everything the metrics need."""
    rubric: np.ndarray  # (K, 3, 3)
    silver: np.ndarray  # (K, 3, 3)
    cross: np.ndarray  # (K, 2): strong, n
    same: np.ndarray  # (K, 3): strong, possible, n

    def metrics(self, folds) -> dict[str, float]:
        f = list(folds)
        r, s = self.rubric[f].sum(0), self.silver[f].sum(0)
        both = r + s
        cs, cn = self.cross[f].sum(0)
        ss, sp, sn = self.same[f].sum(0)
        rp, rr = strong_pr(r)
        sP, sR = strong_pr(s)
        bp, br = strong_pr(both)
        return {"rubric_macro_f1": macro_f1(r), "rubric_accuracy": np.trace(r) / r.sum() if r.sum() else 0.0,
                "rubric_strong_p": rp, "rubric_strong_r": rr,
                "silver_macro_f1": macro_f1(s) if s.sum() else float("nan"), "silver_strong_p": sP,
                "silver_strong_r": sR, "labelled_macro_f1": macro_f1(both), "labelled_strong_p": bp,
                "same_domain_recall": br, "cross_fs_rate": cs / cn if cn else 0.0, "cross_strong": int(cs),
                "same_prof_strong_rate": ss / sn if sn else 0.0, "same_prof_shown_rate": (ss + sp) / sn if sn else 0.0}


def counts(a: dict[str, np.ndarray], pred: np.ndarray, idx: dict[str, np.ndarray]) -> Counts:
    def conf(ix):
        key = a["fold"][ix] * 9 + a["truth"][ix] * 3 + pred[ix]
        return np.bincount(key, minlength=K_FOLDS * 9).reshape(K_FOLDS, 3, 3)
    cx, sx = idx["cross"], idx["same"]
    cross = np.stack([np.bincount(a["fold"][cx], weights=pred[cx] == 0, minlength=K_FOLDS),
                      np.bincount(a["fold"][cx], minlength=K_FOLDS)], axis=1)
    same = np.stack([np.bincount(a["fold"][sx], weights=pred[sx] == 0, minlength=K_FOLDS),
                     np.bincount(a["fold"][sx], weights=pred[sx] == 1, minlength=K_FOLDS),
                     np.bincount(a["fold"][sx], minlength=K_FOLDS)], axis=1)
    return Counts(conf(idx["rubric"]), conf(idx["silver"]), cross, same)


# ------------------------------------------------------------------ sources
def persona_profiles() -> dict[str, ProfileView]:
    """The 50 synthetic personas of data/labels (users.jsonl + facts.jsonl), like ml.fixture_views.profile_view."""
    from ai.embeddings import embed_one

    facts: dict[str, list[FactView]] = {}
    for i, f in enumerate(read_jsonl(LABELS_DIR / "facts.jsonl"), start=1):
        if f.get("confirmed", True):
            facts.setdefault(f["user"], []).append(FactView(
                id=i, kind=f["kind"], value=f["value"], level=f["level"], years=f["years"],
                evidence_quote=f.get("evidence_quote"), embedding=list(embed_one(f["value"]))))
    return {u["key"]: ProfileView(user_id=n, facts=facts.get(u["key"], []), **u["preferences"])
            for n, u in enumerate(read_jsonl(LABELS_DIR / "users.jsonl"), start=100)}


def silver_labels(path: str) -> tuple[dict[tuple[str, str], str], dict[str, int]]:
    """(persona, posting source id) -> label for every Pair Labeler row (all silver). Reads only the columns it
    needs: user, posting_source_id, label, and the first characters of justification (the "[AI ...]" tag, counted)."""
    out, stats = {}, {"rows": 0, "ai_tagged": 0, "untagged": 0, "no_label": 0}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            stats["rows"] += 1
            label = (row.get("label") or "").strip().lower()
            if label not in CLASSES:
                stats["no_label"] += 1
                continue
            tagged = (row.get("justification") or "").lstrip().startswith(("[AI draft", "[AI clear-case"))
            stats["ai_tagged" if tagged else "untagged"] += 1
            out[(row["user"].strip(), row["posting_source_id"].strip())] = label
    return out, stats


def build(silver_path: str | None) -> tuple[dict[str, np.ndarray], dict]:
    """All sets in one table, folds by posting."""
    from data.labels.generate_pairs import RELATED_PROFESSIONS
    from evals.suites.matching import LABELS
    from ml.fixture_views import REFERENCE_NOW, posting_views, profile_view, source_id_to_view_id

    id_map = source_id_to_view_id()
    views = {v.id: v for v in posting_views() if v.status == "active"}
    order = sorted(views)
    rng = np.random.default_rng(42)
    fold = {pid: int(k) % K_FOLDS for pid, k in zip(order, rng.permutation(len(order)), strict=True)}
    t, info = Table(), {}

    with open(LABELS, encoding="utf-8") as f:
        rubric = list(csv.DictReader(f))
    for user in sorted({r["user"] for r in rubric}):
        truth = {id_map[r["posting_source_id"]]: CLASSES.index(r["label"]) for r in rubric
                 if r["user"] == user and id_map.get(r["posting_source_id"]) in views}
        t.add(profile_view(user), [views[i] for i in truth], REFERENCE_NOW, truth, 0, fold)

    personas = persona_profiles()
    if silver_path:
        silver, info["silver"] = silver_labels(silver_path)
        by_user: dict[str, dict[int, int]] = {}
        for (user, sid), label in silver.items():
            if id_map.get(sid) in views and user in personas:
                by_user.setdefault(user, {})[id_map[sid]] = CLASSES.index(label)
        info["silver"]["active_pairs"] = sum(len(v) for v in by_user.values())
        for user, truth in sorted(by_user.items()):
            t.add(personas[user], [views[i] for i in truth], REFERENCE_NOW, truth, 1, fold)

    for user, profile in personas.items():
        prof = user.rsplit("_", 1)[0]
        cross = [v for v in views.values() if v.profession != prof and v.profession not in RELATED_PROFESSIONS[prof]]
        same = [v for v in views.values() if v.profession == prof]
        t.add(profile, cross, REFERENCE_NOW, {}, 2, fold)
        t.add(profile, same, REFERENCE_NOW, {}, 3, fold)
    a = t.arrays()
    info["n"] = {name: int((a["set_id"] == i).sum()) for i, name in enumerate(["rubric", "silver", "cross", "same"])}
    return a, info


def db_table(db_path: str) -> dict[str, np.ndarray]:
    """The single user of a real run's database x all its public postings (read from a temporary copy).

    The engine is built straight from the copy's path: DATABASE_URL and the cached settings are never touched, so
    whatever runs next in the same process still talks to its own database."""
    import shutil
    import tempfile

    from sqlalchemy import create_engine, inspect, select, text
    from sqlalchemy.orm import Session

    from backend.app.models import User
    from backend.app.services.jobs import posting_view, profile_view

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir) / "copy.db"
        shutil.copy(db_path, tmp)
        engine = create_engine(f"sqlite:///{tmp}")
        try:
            if "degree_strictness" not in {c["name"] for c in inspect(engine).get_columns("preferences")}:
                with engine.begin() as conn:  # a run made before migration 0003: add the column to the copy only
                    conn.execute(text("ALTER TABLE preferences ADD COLUMN degree_strictness VARCHAR(20) "
                                      "NOT NULL DEFAULT 'strict'"))
            t = Table()
            with Session(engine) as s:
                users = s.scalars(select(User)).all()
                if len(users) != 1:
                    raise ValueError("--db expects a run database with exactly one user")
                postings = [posting_view(p) for p in public_postings(s)]
                t.add(profile_view(s, users[0], date.today()), postings, datetime.now(UTC), {}, 4, {})
        finally:
            engine.dispose()  # release the file before the temporary directory is removed
    return t.arrays()


def public_postings(session) -> list:
    """Job-board postings only. A pasted job (scope=private) never feeds a tuning or training run."""
    from sqlalchemy import select

    from backend.app.models import Posting

    return list(session.scalars(select(Posting).where(Posting.scope == "public").order_by(Posting.id)).all())


# ------------------------------------------------------------------ search
def grid_points():
    keys = list(GRID)
    for w in weight_options():
        for values in itertools.product(*(GRID[k] for k in keys)):
            yield {**dict(zip(keys, values, strict=True)), "weights": w}


def mins_of(p: dict) -> np.ndarray:
    return np.array([p.get(f"min_{s}", 0.0) for s in SECTIONS])


def distance(p: dict) -> float:
    """How far a point is from the current branch defaults (ties go to the smaller change)."""
    d = sum(abs(p[k] - BRANCH[k]) for k in ("strong", "possible", "floor_strong", "floor_possible"))
    d += sum(p[f"min_{s}"] for s in MIN_SECTIONS) + (p["unknown_skills_strong"] != BRANCH["unknown_skills_strong"])
    return d + sum(abs(x - y) for x, y in zip(p["weights"], MAIN["weights"], strict=True)) / 100


def choose(points: list[dict], all_counts: list[Counts], folds) -> int:
    best, key_best = 0, None
    for i, c in enumerate(all_counts):
        m = c.metrics(folds)
        if m["cross_fs_rate"] > MAX_CROSS_FS:
            continue
        key = (round(m["labelled_macro_f1"], 6), -distance(points[i]))
        if key_best is None or key > key_best:
            best, key_best = i, key
    return best


def pareto(rows: list[dict]) -> list[dict]:
    """Points no other point beats on all three: lower cross_fs_rate, higher same_domain_recall, higher
    rubric_macro_f1. One row per distinct metric triple (the one closest to the defaults)."""
    uniq: dict[tuple, dict] = {}
    for r in rows:
        k = (round(r["cross_fs_rate"], 4), round(r["same_domain_recall"], 4), round(r["rubric_macro_f1"], 4))
        if k not in uniq or r["distance"] < uniq[k]["distance"]:
            uniq[k] = r
    pts = list(uniq.items())
    front = []
    for k, r in pts:
        dominated = any(o[0] <= k[0] and o[1] >= k[1] and o[2] >= k[2] and o != k for o, _ in pts)
        if not dominated:
            front.append(r)
    return sorted(front, key=lambda r: (r["cross_fs_rate"], -r["rubric_macro_f1"]))


def describe(p: dict) -> str:
    mins = ",".join(f"{s[:3]}>={p[f'min_{s}']:.2f}" for s in MIN_SECTIONS if p[f"min_{s}"] > 0) or "-"
    w = "/".join(str(x) for x in p["weights"])
    return (f"strong {p['strong']:.2f} possible {p['possible']:.2f} floor {p['floor_strong']:.2f}/"
            f"{p['floor_possible']:.2f} no-skills-strong {'yes' if p['unknown_skills_strong'] else 'no'} "
            f"mins {mins} weights {w}")


METRIC_COLS = ["labelled_macro_f1", "rubric_macro_f1", "rubric_accuracy", "rubric_strong_p", "rubric_strong_r",
               "silver_macro_f1", "silver_strong_p", "silver_strong_r", "same_domain_recall", "cross_fs_rate",
               "cross_strong", "same_prof_strong_rate", "same_prof_shown_rate"]


def table_md(rows: list[dict], cols: list[str]) -> str:
    out = ["| setting | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
    for r in rows:
        cells = [f"{r[c]:.3f}" if isinstance(r[c], float) else str(r[c]) for c in cols]
        out.append(f"| {r['name']} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def degree_what_if(a: dict[str, np.ndarray], p: dict, mask: np.ndarray) -> dict[str, int]:
    """Label counts with the profile's degree_strictness ("strict" here) and with "aim_high". Counts only."""
    sub = {k: v[mask] for k, v in a.items()}
    now = labels(sub, fit_for(sub, p["weights"]), p, mins_of(p))
    alt = labels(sub, fit_for(sub, p["weights"], alt=True), p, mins_of(p), alt=True)
    return {"education_gate_changes": int(sub["aim_high_differs"].sum()),
            "strong": f"{int((now == 0).sum())}->{int((alt == 0).sum())}",
            "possible": f"{int((now == 1).sum())}->{int((alt == 1).sum())}",
            "not": f"{int((now == 2).sum())}->{int((alt == 2).sum())}", "labels_changed": int((now != alt).sum())}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--silver", help="Pair Labeler CSV (outside the repo): the silver (AI-labelled) set")
    ap.add_argument("--db", help="a real run's database: label counts for main, branch and the chosen point")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="folder for the CSV (outside the repo)")
    ap.add_argument("--quick", action="store_true", help="current weights only (for a fast check)")
    args = ap.parse_args(argv)

    a, info = build(args.silver)
    idx = {"rubric": np.where(a["set_id"] == 0)[0], "silver": np.where(a["set_id"] == 1)[0],
           "cross": np.where(a["set_id"] == 2)[0], "same": np.where(a["set_id"] == 3)[0]}
    print(f"Pairs: {info['n']}" + (f"; silver (AI-labelled) source: {info['silver']}" if "silver" in info else ""))

    points, all_counts, fits = [], [], {}
    for p in grid_points():
        if args.quick and p["weights"] != MAIN["weights"]:
            continue
        if p["weights"] not in fits:
            fits[p["weights"]] = fit_for(a, p["weights"])
        points.append(p)
        all_counts.append(counts(a, labels(a, fits[p["weights"]], p, mins_of(p)), idx))
    print(f"Grid points: {len(points)} ({len(fits)} weight sets)", flush=True)

    all_folds = range(K_FOLDS)
    rows = []
    for p, c in zip(points, all_counts, strict=True):
        rows.append({**{k: v for k, v in p.items() if k != "weights"},
                     **{f"w_{s}": w for s, w in zip(SECTIONS, p["weights"], strict=True)},
                     **c.metrics(all_folds), "distance": round(distance(p), 4)})
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    csv_path = out / f"grid_{stamp}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"CSV: {csv_path} ({len(rows)} rows)\n")

    i_main = next(i for i, p in enumerate(points) if p == MAIN)
    i_branch = next(i for i, p in enumerate(points) if p == BRANCH)

    # Nested CV: choose on K-1 folds, score on the held-out fold, pool the held-out counts.
    held = {"main": [], "branch": [], "cv-chosen": []}
    chosen_per_fold = []
    for k in all_folds:
        train = [f for f in all_folds if f != k]
        i = choose(points, all_counts, train)
        chosen_per_fold.append(i)
        for name, j in (("main", i_main), ("branch", i_branch), ("cv-chosen", i)):
            held[name].append((j, k))
    held_rows = []
    for name, pairs in held.items():
        c = Counts(*(np.stack([getattr(all_counts[j], f)[k] for j, k in pairs])
                     for f in ("rubric", "silver", "cross", "same")))
        held_rows.append({"name": name, **c.metrics(range(K_FOLDS))})
    cols = ["labelled_macro_f1", "rubric_macro_f1", "silver_macro_f1", "same_domain_recall", "cross_fs_rate",
            "cross_strong", "same_prof_strong_rate"]
    print(f"Held-out ({K_FOLDS}-fold by posting; 'cv-chosen' is re-chosen on the other folds each time):")
    held_md = table_md(held_rows, cols)
    print(held_md)
    log_markdown_report("calibrada-grid-search", "held-out", held_md,
                        {"pairs": info["n"], "grid_points": len(points), "folds": K_FOLDS, "csv": csv_path.name})
    print("\nPoint chosen per fold:")
    for k, i in enumerate(chosen_per_fold):
        print(f"- fold {k}: {describe(points[i])}")

    final = choose(points, all_counts, all_folds)
    named = [("main (before)", i_main), ("branch (after)", i_branch), ("chosen on all folds", final)]
    print("\nWhole data:")
    print(table_md([{"name": n, **all_counts[i].metrics(all_folds)} for n, i in named], cols))
    print(f"\nChosen on all folds: {describe(points[final])}")

    ranked = sorted(range(len(points)), key=lambda i: (rows[i]["cross_fs_rate"] > MAX_CROSS_FS,
                                                       -rows[i]["labelled_macro_f1"], rows[i]["distance"]))[:20]
    print(f"\nTop 20 (cross-domain false-strong <= {MAX_CROSS_FS:.0%}, then labelled macro-F1, then closest):")
    print(table_md([{"name": describe(points[i]), **rows[i]} for i in ranked], cols))

    front = pareto([{**r, "name": describe(p)} for r, p in zip(rows, points, strict=True)])
    print(f"\nPareto front ({len(front)} distinct metric triples; lower cross_fs_rate, higher same_domain_recall,"
          " higher rubric_macro_f1):")
    print(table_md(front[:30], ["cross_fs_rate", "same_domain_recall", "rubric_macro_f1", "labelled_macro_f1"]))

    print("\nDegree preference: strict -> aim_high (labels shown, counts only):")
    for set_name, ids in (("rubric", [0]), ("silver", [1]), ("personas (cross + same)", [2, 3])):
        mask = np.isin(a["set_id"], ids)
        for n, i in named:
            print(f"- {set_name}, {n}: {degree_what_if(a, points[i], mask)}")

    if args.db:
        d = db_table(args.db)
        every = np.ones(len(d["cov"]), dtype=bool)
        print(f"\nReal run ({len(every)} postings), shown label counts (strong / possible / not):")
        for n, i in named:
            p = points[i]
            pred = labels(d, fit_for(d, p["weights"]), p, mins_of(p))
            print(f"- {n}: {int((pred == 0).sum())} / {int((pred == 1).sum())} / {int((pred == 2).sum())}; "
                  f"strict -> aim_high: {degree_what_if(d, p, every)}")


if __name__ == "__main__":
    sys.exit(main())
