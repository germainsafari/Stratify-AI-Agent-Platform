from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from agent_platform.gateway.mcp.data import DEPLOYMENTS

mcp = FastMCP(
    "deployments",
    host="0.0.0.0",
    port=int(os.getenv("PORT", "8102")),
    json_response=True,
    stateless_http=True,
)


@mcp.tool()
def list_deployments(
    service: str, environment: str, start_time: str | None, end_time: str | None
) -> dict[str, Any]:
    """List deterministic deployments."""
    return {
        "deployments": [
            item
            for item in DEPLOYMENTS.values()
            if item["service"] == service and item["environment"] == environment
        ]
    }


@mcp.tool()
def get_deployment(deployment_id: str) -> dict[str, Any]:
    """Get one deployment."""
    return {"deployment": DEPLOYMENTS.get(deployment_id)}


@mcp.tool()
def get_config_diff(deployment_id: str) -> dict[str, Any]:
    """Get the deployment configuration diff."""
    deployment = DEPLOYMENTS.get(deployment_id)
    return {
        "deployment_id": deployment_id,
        "changes": deployment.get("changes", {}) if deployment else {},
    }


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
