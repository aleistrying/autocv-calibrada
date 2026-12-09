"""Judge agreement: Cohen's kappa between the LLM judge (judge_match prompt) and the labels in labels_sample.csv
(made by a rubric script, synthetic; the team's blind labels replace them when collected).

Kappa already corrects for chance; the run also reports the class distribution of those labels, macro-F1,
per-class precision / recall of the judge, and the always-"not" baseline, because most pairs are "not".
"""

from __future__ import annotations

import csv

from ai.judge import judge_match
from ai.llm import get_provider
from backend.app.config import REPO_ROOT
from evals.history import dataset_hash, make_run
from evals.metrics import class_report, kappa
from ml.fixture_views import posting_views, profile_view, source_id_to_view_id

LABELS = REPO_ROOT / "data" / "labels" / "labels_sample.csv"
CLASSES = ["strong", "possible", "not"]


def run(run_id: str, labels_path=LABELS) -> list:
    """Judge every labelled pair with judge_match (LLM call each) and compare with the label; pairs whose posting
    is not in the fixture views are skipped.
    """
    with open(labels_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    views = {v.id: v for v in posting_views()}
    id_map = source_id_to_view_id()
    profiles = {u: profile_view(u) for u in {r["user"] for r in rows}}
    human, judge = [], []
    for r in rows:
        vid = id_map.get(r["posting_source_id"])
        if vid not in views:
            continue
        human.append(r["label"])
        judge.append(judge_match(profiles[r["user"]], views[vid]).label)
    agree = sum(h == j for h, j in zip(human, judge, strict=True)) / len(human)
    provider = get_provider("judge")
    return [make_run("judge_agreement", f"{provider.name}:{provider.model}/judge_match.v1", labels_path.name,
                     dataset_hash(labels_path), len(human), {"cohen_kappa": kappa(human, judge),
                                                             "raw_agreement": agree,
                                                             **class_report(human, judge, labels=CLASSES)}, run_id)]
