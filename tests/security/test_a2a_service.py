from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from a2a.client import ClientConfig
from fastapi.testclient import TestClient
from strands.agent.a2a_agent import A2AAgent

from agent_platform.api.auth import issue_token
from agent_platform.config.settings import Settings


@pytest.fixture
def review_service() -> tuple[ModuleType, TestClient]:
    path = Path("services/remote-review-agent/app.py").resolve()
    spec = importlib.util.spec_from_file_location("remote_review_agent_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.tasks.clear()
    module.idempotency.clear()
    return module, TestClient(module.app)


def service_token(tenant: str = "demo", *, scopes: set[str] | None = None) -> str:
    settings = Settings(jwt_secret="development-only-change-me-at-deploy")
    return issue_token(
        settings,
        user="platform-worker",
        tenant=tenant,
        roles={"service"},
        scopes=scopes if scopes is not None else {"a2a:review"},
        audience="remote-review-agent",
        issuer="agent-platform-local",
    )


def task_payload() -> dict[str, Any]:
    return {
        "tenant_id": "demo",
        "evidence_ids": ["ev-1", "ev-2"],
        "claim_evidence_ids": ["ev-1"],
        "risk": "medium",
        "environment": "production",
    }


@pytest.mark.security
def test_a2a_agent_card_authentication_idempotency_and_artifact(
    review_service: tuple[ModuleType, TestClient],
) -> None:
    _, client = review_service
    card = client.get("/.well-known/agent-card.json")
    assert card.status_code == 200
    assert card.json()["skills"][0]["id"] == "incident-review"

    assert (
        client.post("/tasks", json=task_payload(), headers={"Idempotency-Key": "x"}).status_code
        == 401
    )
    assert (
        client.post(
            "/tasks",
            json=task_payload(),
            headers={"Authorization": "Bearer forged", "Idempotency-Key": "x"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/tasks",
            json=task_payload(),
            headers={
                "Authorization": f"Bearer {service_token(scopes={'workflow:run'})}",
                "Idempotency-Key": "x",
            },
        ).status_code
        == 403
    )

    headers = {
        "Authorization": f"Bearer {service_token()}",
        "Idempotency-Key": "review-1",
        "X-Correlation-ID": "trace-1",
    }
    first = client.post("/tasks", json=task_payload(), headers=headers)
    assert first.status_code == 200
    assert first.json()["artifacts"][0]["verdict"] == "approved"
    assert first.json()["artifacts"][0]["requires_human_approval"] is True
    repeated = client.post("/tasks", json=task_payload(), headers=headers)
    assert repeated.json()["id"] == first.json()["id"]
    assert (
        client.get(
            f"/tasks/{first.json()['id']}",
            headers={"Authorization": f"Bearer {service_token()}"},
        ).status_code
        == 200
    )


@pytest.mark.security
def test_a2a_tenant_boundaries_status_and_cancellation(
    review_service: tuple[ModuleType, TestClient],
) -> None:
    module, client = review_service
    headers = {
        "Authorization": f"Bearer {service_token()}",
        "Idempotency-Key": "review-2",
    }
    task = client.post("/tasks", json=task_payload(), headers=headers).json()
    other_headers = {"Authorization": f"Bearer {service_token('other')}"}
    assert client.get(f"/tasks/{task['id']}", headers=other_headers).status_code == 403
    assert client.get("/tasks/missing", headers=headers).status_code == 404
    assert client.post(f"/tasks/{task['id']}/cancel", headers=headers).status_code == 409
    module.tasks[task["id"]]["status"] = "working"
    cancelled = client.post(f"/tasks/{task['id']}/cancel", headers=headers)
    assert cancelled.json()["status"] == "cancelled"

    wrong_tenant = client.post(
        "/tasks",
        json=task_payload() | {"tenant_id": "other"},
        headers=headers | {"Idempotency-Key": "review-3"},
    )
    assert wrong_tenant.status_code == 403


@pytest.mark.asyncio
@pytest.mark.security
@pytest.mark.integration
async def test_protocol_native_strands_a2a_invocation(
    review_service: tuple[ModuleType, TestClient],
) -> None:
    module, _ = review_service
    token = service_token()
    transport = httpx.ASGITransport(app=module.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://review.test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        remote = A2AAgent(
            "http://review.test/a2a",
            client_config=ClientConfig(httpx_client=client, streaming=True),
        )
        card = await remote.get_agent_card()
        assert card.name == "review-agent"
        assert card.skills[0].id == "incident-review"
        result = await remote.invoke_async("Review the cited incident evidence")
        assert "bounded deterministic specialist completed" in str(result)
