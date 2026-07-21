from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Framework(StrEnum):
    LANGGRAPH = "langgraph"
    STRANDS = "strands"


class RunStatus(StrEnum):
    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_TOOL = "waiting_for_tool"
    WAITING_FOR_AGENT = "waiting_for_agent"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    RETRYING = "retrying"
    CANCELLING = "cancelling"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    REJECTED = "rejected"
    DEAD_LETTERED = "dead_lettered"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Principal(StrictModel):
    id: str
    tenant_id: str
    roles: set[str] = Field(default_factory=set)
    scopes: set[str] = Field(default_factory=set)


class CorrelationContext(StrictModel):
    correlation_id: str = Field(default_factory=lambda: str(uuid4()))
    trace_id: str = Field(default_factory=lambda: uuid4().hex)


class ExecutionContext(StrictModel):
    principal: Principal
    correlation: CorrelationContext = Field(default_factory=CorrelationContext)
    deadline: datetime | None = None
    run_id: UUID | None = None


class RunBudget(StrictModel):
    max_steps: int = Field(default=30, ge=1, le=200)
    max_model_calls: int = Field(default=20, ge=0, le=100)
    max_tool_calls: int = Field(default=20, ge=0, le=100)
    timeout_seconds: int = Field(default=300, ge=1, le=3600)
    used_steps: int = 0
    used_model_calls: int = 0
    used_tool_calls: int = 0


class Citation(StrictModel):
    source: str
    locator: str


class Evidence(StrictModel):
    id: str
    source: str
    fact: str
    citation: Citation
    observed_at: datetime
    confidence: float = Field(ge=0, le=1)
    untrusted: bool = True
    risk_signals: list[str] = Field(default_factory=list)


class IncidentInput(StrictModel):
    service: str = Field(min_length=1, max_length=100)
    environment: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=3, max_length=4000)
    start_time: datetime | None = None
    end_time: datetime | None = None


class IncidentClassification(StrictModel):
    severity: Literal["SEV1", "SEV2", "SEV3", "SEV4"]
    service: str
    environment: str
    symptoms: list[str]


class RootCause(StrictModel):
    summary: str
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    hypothesis: bool = False


class RemediationPlan(StrictModel):
    risk: RiskLevel
    immediate_actions: list[str]
    rollback_plan: list[str]
    verification_checklist: list[str]


class ReviewResult(StrictModel):
    verdict: Literal["approved", "needs_changes", "rejected"]
    unsupported_claims: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    policy_violations: list[str] = Field(default_factory=list)
    recommended_corrections: list[str] = Field(default_factory=list)
    requires_human_approval: bool
    confidence: float = Field(ge=0, le=1)


class IncidentReport(StrictModel):
    classification: IncidentClassification
    evidence: list[Evidence]
    likely_root_cause: RootCause
    customer_impact: str
    remediation: RemediationPlan
    review: ReviewResult
    assumptions: list[str]
    unresolved_questions: list[str]
    trace_id: str
    audit_id: str


class RunCreate(StrictModel):
    workflow: str = "incident-response-supervisor"
    version: str = "1.0.0"
    framework: Framework = Framework.LANGGRAPH
    execution_mode: Literal["local", "worker"] = "local"
    input: IncidentInput
    idempotency_key: str | None = Field(default=None, max_length=200)


class RunRecord(StrictModel):
    run_id: UUID = Field(default_factory=uuid4)
    tenant_id: str
    workflow: str
    version: str
    framework: Framework
    status: RunStatus = RunStatus.CREATED
    input: IncidentInput
    result: IncidentReport | None = None
    trace_id: str = Field(default_factory=lambda: uuid4().hex)
    correlation_id: str = Field(default_factory=lambda: str(uuid4()))
    idempotency_key: str | None = None
    budget: RunBudget = Field(default_factory=RunBudget)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    version_number: int = 1


class RunResponse(StrictModel):
    run_id: UUID
    status: RunStatus
    trace_id: str
    created_at: datetime
    links: dict[str, str]


class ToolDescriptor(StrictModel):
    name: str
    server: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool = True


class ToolResult(StrictModel):
    tool_name: str
    content: dict[str, Any]
    content_hash: str
    latency_ms: float
    untrusted: bool = True
    risk_signals: list[str] = Field(default_factory=list)


class ModelUsage(StrictModel):
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost: Decimal = Decimal("0")


class ApprovalRequest(StrictModel):
    approval_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    tenant_id: str
    risk: RiskLevel
    action: str
    status: Literal["pending", "approved", "rejected"] = "pending"
    created_at: datetime = Field(default_factory=utc_now)


class ApprovalDecision(StrictModel):
    approve: bool
    reason: str = Field(min_length=3, max_length=1000)


class RunEventBase(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    timestamp: datetime = Field(default_factory=utc_now)
    sequence: int = Field(ge=1)


class StatusEvent(RunEventBase):
    type: Literal["status"] = "status"
    status: RunStatus
    message: str


class StepEvent(RunEventBase):
    type: Literal["step"] = "step"
    node: str
    outcome: Literal["started", "completed", "failed"]
    detail: str


class ToolEvent(RunEventBase):
    type: Literal["tool"] = "tool"
    tool: str
    outcome: Literal["started", "completed", "denied", "failed"]
    arguments_hash: str
    result_hash: str | None = None


class ApprovalEvent(RunEventBase):
    type: Literal["approval"] = "approval"
    approval_id: UUID
    status: Literal["requested", "approved", "rejected"]


AgentEvent = Annotated[
    StatusEvent | StepEvent | ToolEvent | ApprovalEvent,
    Field(discriminator="type"),
]
