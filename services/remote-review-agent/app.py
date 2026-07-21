from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import jwt
from a2a.types import AgentSkill
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from strands import Agent
from strands.multiagent.a2a import A2AServer

from agent_platform.adapters.strands.workflow_adapter import DeterministicStrandsModel

app = FastAPI(title="Remote review agent", version="1.0.0")
tasks: dict[str, dict[str, Any]] = {}
idempotency: dict[str, str] = {}


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    evidence_ids: list[str] = Field(default_factory=list)
    claim_evidence_ids: list[str] = Field(default_factory=list)
    risk: str
    environment: str


def authenticate(authorization: str | None) -> dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")
    try:
        claims = jwt.decode(
            authorization.removeprefix("Bearer "),
            os.getenv("AGENT_PLATFORM_JWT_SECRET", "development-only-change-me-at-deploy"),
            algorithms=["HS256"],
            audience=os.getenv("AGENT_PLATFORM_A2A_JWT_AUDIENCE", "remote-review-agent"),
            issuer=os.getenv("AGENT_PLATFORM_A2A_JWT_ISSUER", "agent-platform-local"),
        )
        if "a2a:review" not in str(claims.get("scope", "")).split():
            raise HTTPException(status_code=403, detail="A2A review scope required")
        return claims
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid service token") from exc


@app.middleware("http")
async def protect_protocol(request: Request, call_next: Any) -> Any:
    if request.url.path.startswith("/a2a"):
        authenticate(request.headers.get("Authorization"))
    return await call_next(request)


@app.get("/.well-known/agent-card.json")
async def agent_card() -> dict[str, Any]:
    return {
        "name": "review-agent",
        "description": "Evidence and policy review for incident reports",
        "version": "1.0.0",
        "url": os.getenv("PUBLIC_URL", "http://localhost:8200"),
        "capabilities": {"streaming": False, "cancellation": True},
        "skills": [{"id": "incident-review", "name": "Incident evidence review"}],
    }


@app.post("/tasks")
async def create_task(
    payload: TaskRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict[str, Any]:
    claims = authenticate(authorization)
    if claims.get("tenant") != payload.tenant_id:
        raise HTTPException(status_code=403, detail="Tenant mismatch")
    if idempotency_key in idempotency:
        return tasks[idempotency[idempotency_key]]
    task_id = str(uuid4())
    unsupported = sorted(set(payload.claim_evidence_ids) - set(payload.evidence_ids))
    artifact = {
        "verdict": "needs_changes" if unsupported else "approved",
        "unsupported_claims": unsupported,
        "missing_evidence": [],
        "policy_violations": [],
        "recommended_corrections": [],
        "requires_human_approval": payload.environment == "production"
        and payload.risk in {"medium", "high"},
        "confidence": 0.98 if not unsupported else 0.5,
    }
    task = {
        "id": task_id,
        "tenant_id": payload.tenant_id,
        "context_id": request.headers.get("X-Correlation-ID", str(uuid4())),
        "status": "completed",
        "created_at": datetime.now(UTC).isoformat(),
        "artifacts": [artifact],
    }
    tasks[task_id] = task
    idempotency[idempotency_key] = task_id
    return task


@app.get("/tasks/{task_id}")
async def get_task(
    task_id: str, authorization: str | None = Header(default=None)
) -> dict[str, Any]:
    claims = authenticate(authorization)
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    if tasks[task_id]["tenant_id"] != claims.get("tenant"):
        raise HTTPException(status_code=403, detail="Tenant mismatch")
    return tasks[task_id]


@app.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: str, authorization: str | None = Header(default=None)
) -> dict[str, Any]:
    claims = authenticate(authorization)
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    if tasks[task_id]["tenant_id"] != claims.get("tenant"):
        raise HTTPException(status_code=403, detail="Tenant mismatch")
    if tasks[task_id]["status"] == "completed":
        raise HTTPException(status_code=409, detail="Completed task cannot be cancelled")
    tasks[task_id]["status"] = "cancelled"
    return tasks[task_id]


def build_review_agent(context_id: str) -> Agent:
    return Agent(
        model=DeterministicStrandsModel(),
        name="review-agent",
        description="Evidence and policy review for incident reports",
        callback_handler=None,
        state={"a2a_context_id": context_id},
    )


public_url = os.getenv("PUBLIC_URL", "http://localhost:8200").rstrip("/")
a2a_server = A2AServer(
    agent_factory=build_review_agent,
    host="0.0.0.0",
    port=8200,
    http_url=f"{public_url}/a2a",
    serve_at_root=True,
    version="1.0.0",
    skills=[
        AgentSkill(
            id="incident-review",
            name="Incident evidence review",
            description="Review evidence coverage, policy, and approval requirements",
            tags=["incident", "governance"],
        )
    ],
    max_contexts=1000,
    enable_a2a_compliant_streaming=True,
)
app.mount("/a2a", a2a_server.to_fastapi_app())
