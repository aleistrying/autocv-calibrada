"""Read a labels CSV (user, posting_source_id, label) the same way everywhere: ml/train.py, evals/model_zoo.py,
evals/threshold_sweep.py.

A sheet saved by Excel ("CSV UTF-8") starts with a byte-order mark, which hid the first column's name; a label
typed in a sheet can carry spaces or capitals (" Strong "). So: utf-8-sig, column names and cells trimmed, and the
label in lower case. Rows are otherwise unchanged.
"""

from __future__ import annotations

import csv
from pathlib import Path


def read_label_rows(path: str | Path) -> list[dict]:
    """Rows of a labels CSV, read as utf-8-sig, with trimmed column names and cells and a lower-case `label`."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]
    for row in rows:
        if "label" in row:
            row["label"] = row["label"].lower()
    return rows
