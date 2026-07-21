from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from time import perf_counter
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import ExecutionContext, ToolDescriptor, ToolResult
from agent_platform.gateway.mcp.data import ARCHITECTURE, DEPLOYMENTS, LOGS, METRICS, RUNBOOKS
from agent_platform.governance.pii import redact
from agent_platform.governance.policy_engine import Decision, PolicyEngine
from agent_platform.governance.prompt_injection import (
    detect_prompt_injection,
    sanitize_untrusted_text,
)


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WindowArgs(Args):
    service: str = Field(min_length=1, max_length=100)
    environment: str = Field(min_length=1, max_length=50)
    start_time: str | None = None
    end_time: str | None = None


class MetricsArgs(WindowArgs):
    metric: str = "all"


class LogsArgs(WindowArgs):
    query: str = "*"
    limit: int = Field(default=100, ge=1, le=500)


class TraceArgs(Args):
    trace_id: str = Field(min_length=3, max_length=100)


class DeploymentIdArgs(Args):
    deployment_id: str = Field(min_length=3, max_length=100)


class SearchRunbookArgs(Args):
    query: str = Field(default="", max_length=500)
    service: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=10, ge=1, le=50)


class RunbookIdArgs(Args):
    runbook_id: str = Field(min_length=3, max_length=100)


class ServiceArgs(Args):
    service: str = Field(min_length=1, max_length=100)


Handler = Callable[[BaseModel], Awaitable[dict[str, Any]]]


async def _query_metrics(args: BaseModel) -> dict[str, Any]:
    args = cast(MetricsArgs, args)
    return {
        "service": args.service,
        "environment": args.environment,
        "metrics": METRICS.get(args.service, {}),
    }


async def _search_logs(args: BaseModel) -> dict[str, Any]:
    args = cast(LogsArgs, args)
    rows = LOGS.get(args.service, [])[: args.limit]
    return {"service": args.service, "environment": args.environment, "logs": rows}


async def _get_trace(args: BaseModel) -> dict[str, Any]:
    args = cast(TraceArgs, args)
    return {"trace_id": args.trace_id, "spans": []}


async def _list_deployments(args: BaseModel) -> dict[str, Any]:
    args = cast(WindowArgs, args)
    values = [
        row
        for row in DEPLOYMENTS.values()
        if row["service"] == args.service and row["environment"] == args.environment
    ]
    return {"deployments": values}


async def _get_deployment(args: BaseModel) -> dict[str, Any]:
    args = cast(DeploymentIdArgs, args)
    return {"deployment": DEPLOYMENTS.get(args.deployment_id)}


async def _get_config_diff(args: BaseModel) -> dict[str, Any]:
    args = cast(DeploymentIdArgs, args)
    deployment = DEPLOYMENTS.get(args.deployment_id)
    return {
        "deployment_id": args.deployment_id,
        "changes": deployment.get("changes", {}) if deployment else {},
    }


async def _search_runbooks(args: BaseModel) -> dict[str, Any]:
    args = cast(SearchRunbookArgs, args)
    values = [row for row in RUNBOOKS.values() if row["service"] == args.service][: args.limit]
    return {"runbooks": values}


async def _get_runbook(args: BaseModel) -> dict[str, Any]:
    args = cast(RunbookIdArgs, args)
    return {"runbook": RUNBOOKS.get(args.runbook_id)}


async def _get_architecture(args: BaseModel) -> dict[str, Any]:
    args = cast(ServiceArgs, args)
    return {
        "architecture": ARCHITECTURE.get(
            args.service, {"service": args.service, "dependencies": []}
        )
    }


class ToolRegistration:
    def __init__(
        self, descriptor: ToolDescriptor, args_model: type[BaseModel], handler: Handler
    ) -> None:
        self.descriptor = descriptor
        self.args_model = args_model
        self.handler = handler


def _descriptor(name: str, server: str, description: str, model: type[BaseModel]) -> ToolDescriptor:
    return ToolDescriptor(
        name=name, server=server, description=description, input_schema=model.model_json_schema()
    )


class MCPGateway:
    def __init__(
        self, policy: PolicyEngine | None = None, *, max_response_bytes: int = 262_144
    ) -> None:
        self.policy = policy or PolicyEngine()
        self.max_response_bytes = max_response_bytes
        self._tools: dict[str, ToolRegistration] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        definitions: list[tuple[str, str, str, type[BaseModel], Handler]] = [
            (
                "mcp.observability.query_metrics",
                "observability",
                "Query service metrics",
                MetricsArgs,
                _query_metrics,
            ),
            (
                "mcp.observability.search_logs",
                "observability",
                "Search service logs",
                LogsArgs,
                _search_logs,
            ),
            (
                "mcp.observability.get_trace",
                "observability",
                "Fetch a distributed trace",
                TraceArgs,
                _get_trace,
            ),
            (
                "mcp.deployments.list_deployments",
                "deployments",
                "List deployments",
                WindowArgs,
                _list_deployments,
            ),
            (
                "mcp.deployments.get_deployment",
                "deployments",
                "Get deployment details",
                DeploymentIdArgs,
                _get_deployment,
            ),
            (
                "mcp.deployments.get_config_diff",
                "deployments",
                "Get deployment config diff",
                DeploymentIdArgs,
                _get_config_diff,
            ),
            (
                "mcp.knowledge.search_runbooks",
                "knowledge",
                "Search approved runbooks",
                SearchRunbookArgs,
                _search_runbooks,
            ),
            (
                "mcp.knowledge.get_runbook",
                "knowledge",
                "Get an approved runbook",
                RunbookIdArgs,
                _get_runbook,
            ),
            (
                "mcp.knowledge.get_service_architecture",
                "knowledge",
                "Get service architecture",
                ServiceArgs,
                _get_architecture,
            ),
        ]
        for name, server, description, model, handler in definitions:
            self._tools[name] = ToolRegistration(
                _descriptor(name, server, description, model), model, handler
            )

    def descriptors(self) -> list[ToolDescriptor]:
        return [registration.descriptor for registration in self._tools.values()]

    async def execute(
        self,
        name: str,
        arguments: dict[str, Any],
        context: ExecutionContext,
        *,
        allowlist: set[str],
        timeout_seconds: float = 10,
    ) -> ToolResult:
        registration = self._tools.get(name)
        if registration is None:
            raise PlatformError(ErrorCode.NOT_FOUND, "Tool not registered", status_code=404)
        decision = self.policy.evaluate_tool(
            context.principal, registration.descriptor, arguments, allowlist
        )
        if decision.decision is not Decision.ALLOW:
            raise PlatformError(
                ErrorCode.TOOL_NOT_ALLOWED, "Tool invocation denied", status_code=403
            )
        try:
            validated = registration.args_model.model_validate(arguments)
        except ValidationError as exc:
            raise PlatformError(
                ErrorCode.TOOL_ARGUMENT_INVALID,
                "Tool arguments failed validation",
                safe_details={"errors": exc.errors(include_url=False)},
            ) from exc
        started = perf_counter()
        try:
            content = await asyncio.wait_for(registration.handler(validated), timeout_seconds)
        except TimeoutError as exc:
            raise PlatformError(
                ErrorCode.TOOL_TIMEOUT, "Tool deadline exceeded", status_code=504
            ) from exc
        serialized = json.dumps(content, sort_keys=True, default=str)
        if len(serialized.encode()) > self.max_response_bytes:
            raise PlatformError(
                ErrorCode.TOOL_ARGUMENT_INVALID, "Tool response exceeded size limit"
            )
        safe_serialized = redact(
            sanitize_untrusted_text(serialized, max_chars=self.max_response_bytes)
        )
        safe_content = json.loads(safe_serialized)
        risk_signals = detect_prompt_injection(safe_content)
        return ToolResult(
            tool_name=name,
            content=safe_content,
            content_hash=hashlib.sha256(safe_serialized.encode()).hexdigest(),
            latency_ms=(perf_counter() - started) * 1000,
            risk_signals=risk_signals,
        )


def tool_arguments_hash(arguments: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(arguments, sort_keys=True, default=str).encode()).hexdigest()
