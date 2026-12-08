"""Rule-made training pairs (experiment X25): label (persona, posting) pairs with the project's own rules.

These labels are NOT human labels and are never written to or mixed into `data/labels/labels_human.csv`. Every
row carries `label_source="rules"`. No LLM is called: a label comes only from the deterministic rules below.

Two rule sets, chosen per call:

- "rubric": the written rubric of data/labels/README.md turned into code, using the project's own pieces
  (gates from ml/gates.py, the must-have skills of ml/scorers.must_weights, RELATED_PROFESSIONS of
  data/labels/generate_pairs.py). It does NOT read the weighted formula's score.
    not      any FAIL gate; a profession neither the persona's nor related; under 1/3 of the must-have skills
    strong   same profession, at least 2/3 of the must-have skills, no open licence / language / authorization /
             education question
    possible the rest that is the same or a related profession with at least 1/3 of the must-have skills (a same
             profession posting with no hard must-have skill is possible too)
- "formula": the label the feed shows today (the weighted formula's label; weak or a FAIL gate = not). A model
  trained on it can at best copy the formula, which is the point of having it as a control.

Pairs come from the 50 synthetic annotation personas x the active, non-duplicate fixture postings, minus every
pair a person labelled and minus every posting in `exclude_postings` (the human TEST postings), so nothing
trained here has seen a TEST posting.
"""

from __future__ import annotations

import random

from backend.app.shared import read_jsonl
from evals.suites.matching import shown_class
from ml.fixture_views import (
    LABEL_PROFILES,
    REFERENCE_NOW,
    fixture_postings,
    posting_views,
    profile_view,
    source_id_to_view_id,
)
from ml.gates import evaluate_gates
from ml.score import score_many
from ml.scorers import must_weights

RULE_SETS = ("rubric", "formula")
OPEN_QUESTION_GATES = {"licence", "language", "authorization", "education"}


def persona_keys() -> list[str]:
    """The 50 synthetic annotation personas (data/labels/users.jsonl), e.g. data_01, nursing_03."""
    return [u["key"] for u in read_jsonl(LABEL_PROFILES / "users.jsonl")]


def persona_profession(user: str) -> str:
    """A persona's profession is its key without the number: nursing_03 -> nursing."""
    return user.rsplit("_", 1)[0]


def profession_relation(user_profession: str, posting_profession: str) -> str:
    """same, related (RELATED_PROFESSIONS, as the annotation pairs were sampled) or other."""
    from data.labels.generate_pairs import RELATED_PROFESSIONS

    if posting_profession == user_profession:
        return "same"
    return "related" if posting_profession in RELATED_PROFESSIONS.get(user_profession, []) else "other"


def rubric_label(relation: str, must_share: float | None, gate_statuses: dict[str, str]) -> str:
    """The README rubric as a rule. `must_share` is the share of hard must-have skills the person has (None when
    the posting lists none); `gate_statuses` is {gate name: PASS / UNKNOWN / FAIL}."""
    if "FAIL" in gate_statuses.values() or relation == "other":
        return "not"
    if must_share is None:
        return "possible" if relation == "same" else "not"
    if must_share < 1 / 3:
        return "not"
    open_question = any(gate_statuses.get(g) == "UNKNOWN" for g in OPEN_QUESTION_GATES)
    if relation == "same" and must_share >= 2 / 3 and not open_question:
        return "strong"
    return "possible"


def must_share(profile, posting) -> float | None:
    """Share of the hard must-have skills held at all (count, not level-weighted as the formula does)."""
    weights = must_weights(profile, posting)
    return sum(w > 0 for w in weights.values()) / len(weights) if weights else None


def label_pairs(rule_set: str, pairs: list[tuple[str, str]]) -> list[dict]:
    """Rule-labelled rows {user, posting_source_id, profession, label, label_source, rule_set} for the given
    (persona, posting source id) pairs, sorted by (user, posting). Postings must be active fixture postings."""
    if rule_set not in RULE_SETS:
        raise ValueError(f"rule_set must be one of {RULE_SETS}, not {rule_set!r}")
    id_map = source_id_to_view_id()
    by_id = {v.id: v for v in posting_views() if v.status == "active"}
    meta = {p["source_id"]: p for p in fixture_postings()}
    rows = []
    for user in sorted({u for u, _ in pairs}):
        profile = profile_view(user)
        shown = {}
        if rule_set == "formula":
            shown = {m.posting_id: shown_class(m.eligibility, m.fit_label)
                     for m in score_many(profile, list(by_id.values()), REFERENCE_NOW, "weighted")}
        for sid in sorted(s for u, s in pairs if u == user):
            posting = by_id[id_map[sid]]
            if rule_set == "formula":
                label = shown[posting.id]
            else:
                gates = {g.name: g.status for g in evaluate_gates(profile, posting, REFERENCE_NOW)}
                relation = profession_relation(persona_profession(user), meta[sid]["profession"])
                label = rubric_label(relation, must_share(profile, posting), gates)
            rows.append({"user": user, "posting_source_id": sid, "profession": meta[sid]["profession"],
                         "label": label, "label_source": "rules", "rule_set": rule_set})
    return rows


def generate(rule_set: str = "rubric", exclude_postings: set[str] = frozenset(),
             exclude_pairs: set[tuple[str, str]] = frozenset(), sample: int | None = None,
             seed: int = 0) -> list[dict]:
    """Rule-labelled rows for every persona x active, non-duplicate fixture posting, minus `exclude_postings` and
    `exclude_pairs`. `sample` keeps a seeded random subset of that many rows (all rows when None)."""
    by_id = {v.id for v in posting_views() if v.status == "active"}
    allowed = sorted(sid for sid, i in source_id_to_view_id().items() if i in by_id and sid not in exclude_postings)
    pairs = [(u, sid) for u in persona_keys() for sid in allowed if (u, sid) not in exclude_pairs]
    rows = label_pairs(rule_set, pairs)
    if sample is not None and sample < len(rows):
        keep = sorted(random.Random(seed).sample(range(len(rows)), sample))
        rows = [rows[i] for i in keep]
    return rows
