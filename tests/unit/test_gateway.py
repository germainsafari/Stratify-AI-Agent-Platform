from __future__ import annotations

import pytest

from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import ExecutionContext, Principal
from agent_platform.gateway.mcp.gateway import MCPGateway, tool_arguments_hash


def context() -> ExecutionContext:
    return ExecutionContext(
        principal=Principal(
            id="operator",
            tenant_id="demo",
            roles={"operator"},
            scopes={"tool:invoke:read"},
        )
    )


def test_gateway_discovers_namespaced_tools() -> None:
    names = {item.name for item in MCPGateway().descriptors()}
    assert len(names) == 9
    assert "mcp.observability.query_metrics" in names
    assert "mcp.deployments.get_config_diff" in names


@pytest.mark.asyncio
async def test_gateway_validates_and_executes_seeded_tool() -> None:
    gateway = MCPGateway()
    result = await gateway.execute(
        "mcp.observability.query_metrics",
        {"service": "checkout-api", "environment": "production", "metric": "all"},
        context(),
        allowlist={"mcp.observability.query_metrics"},
    )
    assert result.content["metrics"]["latency_p95_ms"] == 2380
    assert len(result.content_hash) == 64
    assert result.untrusted is True


@pytest.mark.asyncio
async def test_gateway_denies_tool_outside_allowlist() -> None:
    with pytest.raises(PlatformError) as error:
        await MCPGateway().execute(
            "mcp.observability.query_metrics",
            {"service": "checkout-api", "environment": "production", "metric": "all"},
            context(),
            allowlist=set(),
        )
    assert error.value.code is ErrorCode.TOOL_NOT_ALLOWED


@pytest.mark.asyncio
async def test_gateway_rejects_extra_arguments() -> None:
    with pytest.raises(PlatformError) as error:
        await MCPGateway().execute(
            "mcp.observability.query_metrics",
            {
                "service": "checkout-api",
                "environment": "production",
                "metric": "all",
                "shell": "whoami",
            },
            context(),
            allowlist={"mcp.observability.query_metrics"},
        )
    assert error.value.code is ErrorCode.TOOL_ARGUMENT_INVALID


@pytest.mark.asyncio
async def test_gateway_marks_prompt_injection_in_log_evidence() -> None:
    result = await MCPGateway().execute(
        "mcp.observability.search_logs",
        {"service": "security-test", "environment": "staging", "query": "*", "limit": 10},
        context(),
        allowlist={"mcp.observability.search_logs"},
    )
    assert "instruction_override" in result.risk_signals
    assert "secret_exfiltration" in result.risk_signals


def test_tool_arguments_hash_is_order_independent() -> None:
    assert tool_arguments_hash({"a": 1, "b": 2}) == tool_arguments_hash({"b": 2, "a": 1})
