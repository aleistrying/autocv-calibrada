"""Evaluation run record (owner: Alejandro). Every suite produces these."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Suite = Literal["matching", "agent", "extraction", "retrieval", "rag_quality", "judge_agreement"]


class EvalRun(BaseModel):
    run_id: str
    created_at: datetime
    git_sha: str | None = None
    suite: Suite
    variant: str  # scorer name, prompt version, model, ...
    dataset: str
    dataset_hash: str
    n: int
    metrics: dict[str, float]
    notes: str = ""
