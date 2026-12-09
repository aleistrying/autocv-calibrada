"""LLM, embedding and agent contracts (owner: Brayan). See docs/CONTRACTS.md §4."""

from typing import Literal, Protocol

from pydantic import BaseModel

TOOLS = ["search_jobs", "explain_match", "search_postings", "skill_gaps", "update_application"]
WRITE_TOOLS = {"update_application"}
MAX_AGENT_STEPS = 4
NO_MATCH_TEXT = "I couldn't find that in your jobs or profile."


class LLMRequest(BaseModel):
    prompt_name: str
    prompt_version: str
    system: str
    user: str
    temperature: float = 0.0
    json_schema: dict | None = None  # when set, the reply must validate (1 retry, then LLMError)


class LLMResponse(BaseModel):
    text: str
    parsed: dict | None = None
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int = 0
    cache_hit: bool = False
    cost_usd: float | None = None  # only providers that know a price (bedrock) fill it


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, req: LLMRequest) -> LLMResponse: ...


class LLMError(RuntimeError):
    """Raised when a provider fails or its JSON stays invalid after one retry."""


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...  # L2-normalized


class Source(BaseModel):
    kind: Literal["posting", "fact"]
    id: int
    title: str
    quote: str


class ToolCall(BaseModel):
    tool: str
    args: dict
    why: str


class AgentAnswer(BaseModel):
    answer: str
    tools_used: list[ToolCall]
    sources: list[Source]
    no_match: bool
    confidence: Literal["high", "medium", "low"]
    proposed_action: dict | None = None  # write tools only; executed after the user clicks Approve
    run_id: int | None = None  # agent_runs.id; /v1/agent/approve takes it (additive field)
