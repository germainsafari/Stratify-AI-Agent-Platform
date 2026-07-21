from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from agent_platform.gateway.mcp.data import ARCHITECTURE, RUNBOOKS

mcp = FastMCP(
    "knowledge",
    host="0.0.0.0",
    port=int(os.getenv("PORT", "8103")),
    json_response=True,
    stateless_http=True,
)


@mcp.tool()
def search_runbooks(query: str, service: str, limit: int = 10) -> dict[str, Any]:
    """Search approved deterministic runbooks."""
    return {"runbooks": [item for item in RUNBOOKS.values() if item["service"] == service][:limit]}


@mcp.tool()
def get_runbook(runbook_id: str) -> dict[str, Any]:
    """Get an approved runbook."""
    return {"runbook": RUNBOOKS.get(runbook_id)}


@mcp.tool()
def get_service_architecture(service: str) -> dict[str, Any]:
    """Get service architecture metadata."""
    return {"architecture": ARCHITECTURE.get(service, {"service": service, "dependencies": []})}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
