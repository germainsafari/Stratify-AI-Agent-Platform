from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from agent_platform.gateway.mcp.data import LOGS, METRICS

mcp = FastMCP(
    "observability",
    host="0.0.0.0",
    port=int(os.getenv("PORT", "8101")),
    json_response=True,
    stateless_http=True,
)


@mcp.tool()
def query_metrics(
    service: str, environment: str, metric: str, start_time: str | None, end_time: str | None
) -> dict[str, Any]:
    """Query deterministic service metrics."""
    return {"service": service, "environment": environment, "metrics": METRICS.get(service, {})}


@mcp.tool()
def search_logs(
    service: str,
    environment: str,
    query: str,
    start_time: str | None,
    end_time: str | None,
    limit: int = 100,
) -> dict[str, Any]:
    """Search deterministic service logs."""
    return {"service": service, "environment": environment, "logs": LOGS.get(service, [])[:limit]}


@mcp.tool()
def get_trace(trace_id: str) -> dict[str, Any]:
    """Return a deterministic trace envelope."""
    return {"trace_id": trace_id, "spans": []}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
