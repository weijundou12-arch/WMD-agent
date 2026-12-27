from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.egress import ToolCategory
from app.schemas.chat import (
    AgentMode,
    ChatResponse,
    ConfidenceLabel,
    ConversationTurn,
    EvidenceItem,
    RetrievalLevel,
    SearchFilters,
    TraceStep,
)


SkillCategory = Literal[
    "planning",
    "retrieval",
    "ranking",
    "verification",
    "synthesis",
    "publishing",
]
SkillRisk = Literal["read_only", "controlled_write", "high_impact"]
HarnessStatus = Literal["completed", "needs_review", "insufficient", "failed"]
WikiStatus = Literal["draft", "published"]


class SkillDefinition(BaseModel):
    id: str
    name: str
    description: str
    version: str = "1.0.0"
    category: SkillCategory
    triggers: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    input_contract: list[str] = Field(default_factory=list)
    output_contract: list[str] = Field(default_factory=list)
    risk: SkillRisk = "read_only"
    source_path: str
    disclosure: Literal["summary", "active"] = "summary"
    instructions: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class TaskTemplate(BaseModel):
    id: str
    title: str
    description: str
    category: Literal["research", "medical", "verification", "knowledge"]
    default_mode: AgentMode
    default_retrieval_level: RetrievalLevel = "advanced"
    skill_ids: list[str]
    pipeline: list[str]
    deliverables: list[str]
    suggested_questions: list[str] = Field(default_factory=list)
    publish_to_wiki: bool = True
    research_profile: Literal["agent_engineering"] | None = None


class HarnessPolicy(BaseModel):
    max_tool_calls: int = Field(default=36, ge=1, le=60)
    max_sources: int = Field(default=12, ge=1, le=30)
    max_retries: int = Field(default=3, ge=0, le=6)
    max_runtime_seconds: int = Field(default=180, ge=15, le=900)
    minimum_confidence: float = Field(default=0.70, ge=0, le=1)
    require_citations: bool = True
    allow_web_fallback: bool = True
    human_review_for_write: bool = True
    allowed_tools: set[ToolCategory] | None = None


class HarnessRunRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    task_id: str = "deep-research-brief"
    selected_skill_ids: list[str] = Field(default_factory=list)
    language: str = "zh"
    filters: SearchFilters = Field(default_factory=SearchFilters)
    conversation_history: list[ConversationTurn] = Field(default_factory=list)
    policy: HarnessPolicy = Field(default_factory=HarnessPolicy)
    publish_to_wiki: bool | None = None


class HarnessPlanStep(BaseModel):
    id: str
    label: str
    skill_id: str | None = None
    status: Literal["pending", "running", "completed", "warning", "skipped"] = "pending"
    detail: str = ""


class HarnessGuardrailResult(BaseModel):
    name: str
    status: Literal["passed", "warning", "blocked"]
    detail: str


class HarnessBudgetUsage(BaseModel):
    tool_calls: int = 0
    sources: int = 0
    retries: int = 0
    elapsed_ms: int = 0
    estimated_tokens: int = 0
    denied_calls: int = 0
    requests_by_tool: dict[str, int] = Field(default_factory=dict)
    model_input_tokens: int | None = None
    model_output_tokens: int | None = None


class WikiSection(BaseModel):
    id: str
    heading: str
    content: str
    citation_ids: list[str] = Field(default_factory=list)


class WikiPage(BaseModel):
    id: str
    slug: str
    title: str
    question: str
    summary: str
    status: WikiStatus = "published"
    confidence: ConfidenceLabel
    confidence_score: float = Field(ge=0, le=1)
    sections: list[WikiSection]
    evidence: list[EvidenceItem]
    tags: list[str] = Field(default_factory=list)
    task_id: str
    skill_ids: list[str]
    source_trace_id: str
    source_workflow_id: str | None = None
    model_version: str | None = None
    research_trace: list[TraceStep] = Field(default_factory=list)
    version: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WikiVersion(BaseModel):
    version: int
    status: WikiStatus
    source_trace_id: str
    updated_at: datetime


class HarnessRun(BaseModel):
    id: str
    task: TaskTemplate
    activated_skills: list[SkillDefinition]
    status: HarnessStatus
    plan: list[HarnessPlanStep]
    guardrails: list[HarnessGuardrailResult]
    budget: HarnessBudgetUsage
    response: ChatResponse
    wiki_page: WikiPage | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WikiGenerateRequest(HarnessRunRequest):
    task_id: str = "wiki-topic-builder"
    publish_to_wiki: bool | None = True


WorkflowStatus = Literal[
    "running", "paused", "awaiting_review", "completed", "insufficient",
    "published", "rejected", "failed",
]


class WorkflowReview(BaseModel):
    decision: Literal["approve", "reject"]


class WorkflowSummary(BaseModel):
    id: str
    title: str
    task_id: str
    status: WorkflowStatus
    created_at: datetime


class WorkflowJob(WorkflowSummary):
    run: HarnessRun | None = None
    error: str | None = None
