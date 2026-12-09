"""Extraction suite: job_extract on 10 labelled postings and cv_extract on 5 labelled CVs.

Two runs per call, one per prompt family, so each variant names its own prompt version. Both report:
- field_accuracy: the main score (postings: mean of the field scores below; CVs: fact F1, level and years);
- json_valid: share of items where the provider returned schema-valid JSON (after the one allowed retry);
- null_guess_errors: fields the gold label says are unknown or absent but the model filled
  (null_guess_rate divides by the number of such unknown fields);
- evidence_coverage / evidence_valid: filled fields that have a quote, and quotes that are an exact
  substring of the text the model saw (the redacted CV for CVs).
The two fields that are classes get a class report (class_report: distribution, accuracy, macro-F1, per-class
precision / recall, majority baseline): education_min for postings (prefix education_) and the skill level of
matched CV facts (prefix level_, "None" = no level).
"""

from __future__ import annotations

import yaml

from ai.contracts import LLMError
from ai.extract import MAX_CV_CHARS, extract_facts, extract_requirements
from ai.llm import get_provider
from ai.prompts import load as load_prompt
from ai.redact import redact
from backend.app.config import REPO_ROOT
from evals.history import dataset_hash, make_run
from evals.metrics import class_report, set_prf
from ml.fixture_views import fixture_postings
from ml.taxonomy import canonical_set, canonicalize

DATASET = REPO_ROOT / "evals" / "datasets" / "extraction.yaml"
EXACT_FIELDS = ["education_min", "education_equivalent_experience", "years_experience_min"]
SET_FIELDS = ["languages_required", "languages_preferred", "licences_required"]
LIST_FIELDS = ["must_skills", "nice_skills", *SET_FIELDS]
SCALAR_FIELDS = [*EXACT_FIELDS, "work_authorization_text"]
ANY_VALUE_KINDS = {"experience", "authorization"}  # matched on kind only: their value is free text


def _langs(xs: list[str]) -> set[str]:
    """English is assumed for every job here, so it never counts as a requirement or a guess."""
    return {x.lower().strip() for x in xs if x.lower().strip() != "english"}


def _filled(value) -> bool:
    return value not in (None, [], "", {})


def load_dataset() -> tuple[list[dict], list[dict]]:
    """(postings, cvs) with `text` and gold filled in. Fixture ids take text and gold from postings.jsonl."""
    data = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    by_id = {p["source_id"]: p for p in fixture_postings()}
    postings = []
    for item in data["postings"]:
        if isinstance(item, str):
            postings.append({"id": item, "text": by_id[item]["description"], "gold": by_id[item]["requirements"]})
        else:
            postings.append(item)
    cvs = []
    for item in data.get("cvs", []):
        text = item.get("text") or (REPO_ROOT / item["file"]).read_text(encoding="utf-8")
        cvs.append({**item, "text": text})
    return postings, cvs


# ------------------------------------------------------------------ postings
def score_posting(gold: dict, pred: dict | None, text: str) -> dict[str, float]:
    """Field scores for one posting. `pred` is None when the reply was not valid JSON (all fields wrong)."""
    s: dict[str, float] = {"json_valid": float(pred is not None)}
    pred = pred or {}
    for field in ("must_skills", "nice_skills"):
        p, r, f1 = set_prf(canonical_set(pred.get(field) or []), canonical_set(gold.get(field) or []))
        s[f"{field}_precision"], s[f"{field}_recall"], s[f"{field}_f1"] = p, r, f1
    for f in EXACT_FIELDS:
        g, p = gold.get(f), pred.get(f)
        if f == "education_equivalent_experience":
            g, p = bool(g), bool(p)  # for matching, "not accepted" and "not stated" behave the same
        s[f] = float(g == p)
    s["_edu_pairs"] = [(str(gold.get("education_min")), str(pred.get("education_min")))]
    for f in SET_FIELDS:
        s[f] = float(_langs(pred.get(f) or []) == _langs(gold.get(f) or []))
    # Null-vs-guess: the label says unknown/absent, the model filled something.
    unknown = guesses = 0
    for f in LIST_FIELDS:
        g = _langs(gold.get(f) or []) if f in SET_FIELDS else set(gold.get(f) or [])
        p = _langs(pred.get(f) or []) if f in SET_FIELDS else set(pred.get(f) or [])
        if not g:
            unknown += 1
            guesses += bool(p)
    for f in SCALAR_FIELDS:
        if gold.get(f) is None:
            unknown += 1
            guesses += pred.get(f) is not None
    s["null_guess_errors"], s["_unknown"] = guesses, unknown
    evidence = pred.get("evidence") or {}
    filled = [f for f in [*LIST_FIELDS, *SCALAR_FIELDS, "domain"] if _filled(pred.get(f))]
    quotes = [q for q in evidence.values() if isinstance(q, str) and q.strip()]
    s["_filled"], s["_with_quote"] = len(filled), sum(1 for f in filled if (evidence.get(f) or "").strip())
    s["_quotes"], s["_valid_quotes"] = len(quotes), sum(1 for q in quotes if q in text)
    return s


def run_postings(postings: list[dict]) -> dict[str, float]:
    """Extract each posting with the LLM and aggregate scores; an LLMError counts as invalid JSON, not a crash."""
    rows = []
    for item in postings:
        try:
            pred = extract_requirements(item["text"]).model_dump()
        except LLMError:
            pred = None
        rows.append(score_posting(item["gold"], pred, item["text"]))
    metrics = _aggregate(rows, ["must_skills_f1", "nice_skills_f1", *EXACT_FIELDS, *SET_FIELDS])
    return metrics | _pairs_report(rows, "_edu_pairs", "education_")


# ------------------------------------------------------------------ CVs
def fact_key(kind: str, value: str) -> tuple[str, str]:
    if kind in ANY_VALUE_KINDS:
        return kind, "*"
    if kind == "skill":
        return kind, canonicalize(value)
    return kind, value.lower().strip()


def score_cv(gold_facts: list[list], pred_facts: list[dict] | None, seen_text: str) -> dict[str, float]:
    """Fact P/R/F1 on (kind, value); level and years on matched facts; null-vs-guess on level and years."""
    s: dict[str, float] = {"json_valid": float(pred_facts is not None)}
    pred_facts = pred_facts or []
    gold = {fact_key(k, v): {"level": lvl, "years": yrs} for k, v, lvl, yrs in gold_facts}
    pred: dict[tuple[str, str], dict] = {}
    for f in pred_facts:
        pred.setdefault(fact_key(f["kind"], f["value"]), f)
    s["fact_precision"], s["fact_recall"], s["fact_f1"] = set_prf(set(pred), set(gold))
    matched = set(pred) & set(gold)
    level_ok = years_ok = unknown = guesses = 0
    s["_level_pairs"] = [(str(gold[k]["level"]), str(pred[k].get("level"))) for k in sorted(matched)]
    for key in matched:
        for attr in ("level", "years"):
            g, p = gold[key][attr], pred[key].get(attr)
            ok = (g is None and p is None) or (g is not None and p is not None and float(g) == float(p))
            if attr == "level":
                level_ok += ok
            else:
                years_ok += ok
            if g is None:
                unknown += 1
                guesses += p is not None
    n = len(matched)
    s["level_accuracy"] = level_ok / n if n else 0.0
    s["years_accuracy"] = years_ok / n if n else 0.0
    s["null_guess_errors"], s["_unknown"] = guesses, unknown
    quotes = [f.get("evidence_quote") or "" for f in pred_facts]
    s["_filled"], s["_with_quote"] = len(quotes), sum(1 for q in quotes if q.strip())
    s["_quotes"], s["_valid_quotes"] = s["_with_quote"], sum(1 for q in quotes if q.strip() and q in seen_text)
    return s


def run_cvs(cvs: list[dict]) -> dict[str, float]:
    """As run_postings for CVs; quotes are checked against the redacted, truncated text the model saw."""
    rows = []
    for item in cvs:
        try:
            facts, _ = extract_facts(item["text"])
            pred = [f.model_dump() for f in facts]
        except LLMError:
            pred = None
        seen_text, _ = redact(item["text"][:MAX_CV_CHARS])  # what the model saw: quotes must come from it
        rows.append(score_cv(item["facts"], pred, seen_text))
    metrics = _aggregate(rows, ["fact_f1", "level_accuracy", "years_accuracy"])
    return metrics | _pairs_report(rows, "_level_pairs", "level_")


# ------------------------------------------------------------------ shared
def _pairs_report(rows: list[dict], key: str, prefix: str) -> dict[str, float]:
    """Class report over the (gold, predicted) pairs collected under `key` in every row.

    Its accuracy is renamed <prefix>pooled_accuracy (all pairs together), so it never overwrites
    level_accuracy, which stays the mean of the per-CV accuracies.
    """
    pairs = [pair for r in rows for pair in r.get(key, [])]
    rep = class_report([g for g, _ in pairs], [p for _, p in pairs])
    return {(f"{prefix}pooled_accuracy" if k == "accuracy" else f"{prefix}{k}"): v for k, v in rep.items()}


def _aggregate(rows: list[dict], accuracy_keys: list[str]) -> dict[str, float]:
    keys = [k for k in rows[0] if not k.startswith("_") and k != "null_guess_errors"]
    metrics = {k: sum(r[k] for r in rows) / len(rows) for k in keys}
    metrics["field_accuracy"] = sum(metrics[k] for k in accuracy_keys) / len(accuracy_keys)
    total = lambda k: sum(r[k] for r in rows)  # noqa: E731
    metrics["null_guess_errors"] = float(total("null_guess_errors"))
    metrics["null_guess_rate"] = total("null_guess_errors") / total("_unknown") if total("_unknown") else 0.0
    metrics["evidence_coverage"] = total("_with_quote") / total("_filled") if total("_filled") else 1.0
    metrics["evidence_valid"] = total("_valid_quotes") / total("_quotes") if total("_quotes") else 1.0
    return metrics


def run(run_id: str) -> list:
    """Return one EvalRun per prompt family (job_extract on postings, cv_extract on CVs if any). Calls the LLM."""
    postings, cvs = load_dataset()
    provider = get_provider()
    data_hash = dataset_hash(DATASET)
    runs = []
    variant = f"{provider.name}:{provider.model}/job_extract.v{load_prompt('job_extract').version}"
    runs.append(make_run("extraction", variant, DATASET.name, data_hash, len(postings), run_postings(postings),
                         run_id))
    if cvs:
        variant = f"{provider.name}:{provider.model}/cv_extract.v{load_prompt('cv_extract').version}"
        runs.append(make_run("extraction", variant, DATASET.name, data_hash, len(cvs), run_cvs(cvs), run_id))
    return runs
