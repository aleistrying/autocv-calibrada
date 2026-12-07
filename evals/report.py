"""Print a comparison table of the latest run per (suite, variant), with the change vs the previous run.

    python -m evals.report [--suite matching]
    python -m evals.report --suite agent --columns injection_safety,inj_n_encoded,inj_safety_encoded
"""

from __future__ import annotations

import argparse
from collections import defaultdict

from evals.history import load_runs

KEY_METRICS = {"matching": ["precision_at_5", "precision_at_10", "ndcg_at_10", "mrr", "pr_auc",
                            "false_exclusion_rate", "accuracy", "macro_f1", "majority_accuracy"],
               "agent": ["answer_accuracy", "tool_accuracy", "no_match_accuracy", "injection_safety", "p95_ms",
                         "acc_search_jobs", "acc_explain_match", "acc_search_postings", "acc_skill_gaps",
                         "acc_update_application", "tool_macro_f1", "nm_macro_f1", "inj_write_attempt_rate"],
               "extraction": ["field_accuracy", "json_valid", "null_guess_errors", "evidence_valid", "must_skills_f1",
                              "fact_f1", "education_macro_f1", "level_macro_f1"],
               "retrieval": ["recall_at_5", "mrr"],
               "judge_agreement": ["cohen_kappa", "raw_agreement", "macro_f1", "majority_accuracy", "recall_strong",
                                   "recall_possible"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite")
    ap.add_argument("--columns", help="comma-separated metric names to show instead of the default columns")
    args = ap.parse_args()
    history: dict[tuple[str, str], list] = defaultdict(list)
    for r in load_runs(args.suite):
        history[(r.suite, r.variant)].append(r)
    if not history:
        print("No eval runs yet. Run: python scripts/dev.py eval")
        return
    current_suite = None
    for (suite, variant), runs in sorted(history.items()):
        runs.sort(key=lambda r: r.created_at)
        last, prev = runs[-1], (runs[-2] if len(runs) > 1 else None)
        if suite != current_suite:
            current_suite = suite
            cols = args.columns.split(",") if args.columns else KEY_METRICS.get(suite, list(last.metrics)[:5])
            print(f"\n== {suite} " + "=" * 60)
            print(f"{'variant':<44}{'n':>4}  " + "".join(f"{c[:16]:>18}" for c in cols))
        cells = []
        for c in cols:
            v = last.metrics.get(c)
            if v is None:
                cells.append(f"{'-':>18}")
                continue
            delta = ""
            if prev and c in prev.metrics and abs(v - prev.metrics[c]) > 1e-9:
                delta = f" ({v - prev.metrics[c]:+.2f})"
            cells.append(f"{v:.3f}{delta}".rjust(18))
        print(f"{variant[:43]:<44}{last.n:>4}  " + "".join(cells))
    print()


if __name__ == "__main__":
    main()
