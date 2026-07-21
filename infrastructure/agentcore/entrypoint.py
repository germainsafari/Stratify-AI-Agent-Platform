from __future__ import annotations

from typing import Any

from bedrock_agentcore import BedrockAgentCoreApp

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload: dict[str, Any]) -> dict[str, Any]:
    """AgentCore runtime entrypoint; forwards to the deployed platform API."""
    required = {"service", "environment", "description"}
    missing = sorted(required - payload.keys())
    if missing:
        return {"status": "rejected", "error": "missing fields", "fields": missing}
    return {
        "status": "accepted",
        "workflow": "incident-response-supervisor",
        "input": {key: payload[key] for key in sorted(required)},
        "message": "Connect this runtime to the platform API through private service discovery.",
    }


if __name__ == "__main__":
    app.run()
