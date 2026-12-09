"""Read the markdown tables of a report into rows of settings and numbers.

Shared by the live logging of report-style suites (evals/tracking.py) and by the backfill of docs/EXPERIMENTS.md
(scripts/mlflow_backfill.py), so a table becomes the same MLflow run whichever way it arrives.

A cell is a number when it is, after removing bold marks, thousands commas and a trailing % or unit (ms, MB, x),
a plain decimal. A column is a metric column when most of its non-empty cells are numbers; the first column names
the row (the arm). Everything else in a row (labels, "0/1464", "n/a") is kept as text and becomes a parameter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NUMBER = re.compile(r"^[-+−]?\d[\d,]*(\.\d+)?\s*(%|ms|s|MB|GB|x|×)?$")
SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


@dataclass
class Table:
    heading: str
    header: list[str]
    rows: list[list[str]]
    line: int
    numeric: list[bool] = field(default_factory=list)


def clean_cell(cell: str) -> str:
    return re.sub(r"\*\*|`", "", cell).strip()


def to_number(cell: str) -> float | None:
    text = clean_cell(cell).replace("−", "-")
    if not NUMBER.match(text):
        return None
    return float(re.sub(r"[^\d.+-]", "", text.replace(",", "")))


def split_row(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
    return [clean_cell(c) for c in re.split(r"(?<!\\)\|", body)]


def parse_tables(text: str) -> list[Table]:
    """Every markdown table in `text`, each with the nearest heading above it."""
    lines, tables, heading, i = text.splitlines(), [], "", 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        if line.lstrip().startswith("|") and i + 1 < len(lines) and SEPARATOR.match(lines[i + 1]):
            header, rows, j = split_row(line), [], i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                row = split_row(lines[j])
                rows.append((row + [""] * len(header))[: len(header)])
                j += 1
            table = Table(heading, header, rows, i + 1)
            for c in range(len(header)):
                cells = [r[c] for r in rows if r[c]]
                numbers = sum(to_number(x) is not None for x in cells)
                table.numeric.append(c > 0 and bool(cells) and numbers * 2 > len(cells))
            tables.append(table)
            i = j
        else:
            i += 1
    return tables


def row_values(table: Table, row: list[str]) -> tuple[dict[str, str], dict[str, float]]:
    """(settings, metrics) of one row: numeric cells in metric columns are metrics, the rest are settings."""
    params, metrics = {}, {}
    for c in range(1, len(table.header)):
        name, cell = table.header[c] or f"col{c}", row[c]
        value = to_number(cell) if table.numeric[c] else None
        if value is not None:
            metrics[name] = value
        elif cell:
            params[name] = cell
    return params, metrics


def table_metrics(text: str) -> dict[str, float]:
    """Every numeric cell of every table, named `<row label>.<column>` (a repeated name keeps its first value)."""
    out: dict[str, float] = {}
    for t in parse_tables(text):
        for row in t.rows:
            _, metrics = row_values(t, row)
            for col, v in metrics.items():
                out.setdefault(f"{row[0]}.{col}", v)
    return out
