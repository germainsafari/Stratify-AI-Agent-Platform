from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_platform.domain.models import Framework


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Metadata(ConfigModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,62}$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(min_length=3, max_length=500)
    labels: dict[str, str] = Field(default_factory=dict)


class ModelConfig(ConfigModel):
    provider: Literal["fake", "bedrock"] = "fake"
    model_id: str
    temperature: float = Field(default=0, ge=0, le=2)
    max_output_tokens: int = Field(default=1200, ge=1, le=32000)


class PromptConfig(ConfigModel):
    system_template: str
    version: str


class ToolAllowlist(ConfigModel):
    allow: list[str] = Field(default_factory=list)


class LimitsConfig(ConfigModel):
    max_steps: int = Field(default=8, ge=1, le=100)
    max_model_calls: int = Field(default=6, ge=0, le=50)
    max_tool_calls: int = Field(default=5, ge=0, le=50)
    timeout_seconds: int = Field(default=60, ge=1, le=3600)
    max_input_tokens: int = Field(default=16000, ge=1)
    max_output_tokens: int = Field(default=4000, ge=1)


class ObservabilityConfig(ConfigModel):
    trace_content: Literal["metadata_only", "full"] = "metadata_only"
    capture_tool_payloads: bool = False


class AgentSpec(ConfigModel):
    framework: Framework
    pattern: Literal["react", "supervisor", "sequential", "hierarchical"]
    model: ModelConfig
    prompt: PromptConfig
    tools: ToolAllowlist = Field(default_factory=ToolAllowlist)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    policies: list[str] = Field(default_factory=list)
    output_schema: str
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)


class AgentDefinition(ConfigModel):
    api_version: Literal["platform.ai/v1"]
    kind: Literal["Agent"]
    metadata: Metadata
    spec: AgentSpec


class WorkflowNode(ConfigModel):
    type: Literal["agent", "approval_gate"]
    ref: str | None = None
    policy: str | None = None

    @model_validator(mode="after")
    def validate_reference(self) -> WorkflowNode:
        if self.type == "agent" and not self.ref:
            raise ValueError("agent nodes require ref")
        if self.type == "approval_gate" and not self.policy:
            raise ValueError("approval gates require policy")
        return self


class WorkflowEdge(ConfigModel):
    from_: str | list[str] = Field(alias="from")
    to: str | list[str] | None = None
    mode: Literal["parallel"] | None = None
    join: Literal["all", "all_successful", "first_success", "quorum"] | None = None
    route: dict[str, object] | None = None


class WorkflowLimits(ConfigModel):
    max_total_steps: int = Field(default=30, ge=1, le=200)
    max_duration_seconds: int = Field(default=300, ge=1, le=3600)
    max_total_model_calls: int = Field(default=20, ge=0, le=100)
    max_total_tool_calls: int = Field(default=20, ge=0, le=100)


class WorkflowSpec(ConfigModel):
    framework: Framework
    pattern: Literal["supervisor", "sequential", "hierarchical"]
    entrypoint: str
    state_schema: str
    nodes: dict[str, WorkflowNode]
    edges: list[WorkflowEdge]
    limits: WorkflowLimits = Field(default_factory=WorkflowLimits)


class WorkflowDefinition(ConfigModel):
    api_version: Literal["platform.ai/v1"]
    kind: Literal["Workflow"]
    metadata: Metadata
    spec: WorkflowSpec


Definition = AgentDefinition | WorkflowDefinition
