from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent_platform.api.auth import issue_token
from agent_platform.config.settings import Settings


def auth(
    settings: Settings, user: str, tenant: str, roles: set[str], scopes: set[str]
) -> dict[str, str]:
    token = issue_token(settings, user=user, tenant=tenant, roles=roles, scopes=scopes)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.security
def test_idempotency_does_not_duplicate_run(
    client: TestClient, incident_payload: dict[str, Any]
) -> None:
    first = client.post("/api/v1/runs", json=incident_payload).json()
    second = client.post("/api/v1/runs", json=incident_payload).json()
    assert first["run_id"] == second["run_id"]


@pytest.mark.security
def test_cross_tenant_run_read_is_hidden(
    client: TestClient, settings: Settings, incident_payload: dict[str, Any]
) -> None:
    alpha = auth(settings, "alice", "alpha", {"operator"}, {"workflow:run"})
    beta = auth(settings, "bob", "beta", {"viewer"}, {"agent:read"})
    created = client.post("/api/v1/runs", json=incident_payload, headers=alpha).json()
    response = client.get(created["links"]["self"], headers=beta)
    assert response.status_code == 404


@pytest.mark.security
def test_missing_workflow_scope_is_denied(
    client: TestClient, settings: Settings, incident_payload: dict[str, Any]
) -> None:
    viewer = auth(settings, "viewer", "demo", {"viewer"}, {"agent:read"})
    response = client.post("/api/v1/runs", json=incident_payload, headers=viewer)
    assert response.status_code == 403
    assert response.json()["code"] == "POLICY_DENIED"


@pytest.mark.security
def test_approval_replay_is_rejected(client: TestClient, incident_payload: dict[str, Any]) -> None:
    created = client.post("/api/v1/runs", json=incident_payload).json()
    run = client.get(created["links"]["self"]).json()
    approval = next(
        item for item in client.get("/api/v1/approvals").json() if item["run_id"] == run["run_id"]
    )
    path = f"/api/v1/approvals/{approval['approval_id']}/decision"
    decision = {"approve": True, "reason": "Reviewed evidence"}
    assert client.post(path, json=decision).status_code == 200
    replay = client.post(path, json=decision)
    assert replay.status_code == 409
    assert replay.json()["code"] == "CONCURRENCY_CONFLICT"


@pytest.mark.security
def test_unauthorized_approver_is_denied(
    client: TestClient, settings: Settings, incident_payload: dict[str, Any]
) -> None:
    created = client.post("/api/v1/runs", json=incident_payload).json()
    run = client.get(created["links"]["self"]).json()
    approval = next(
        item for item in client.get("/api/v1/approvals").json() if item["run_id"] == run["run_id"]
    )
    operator = auth(settings, "op", "demo", {"operator"}, {"approval:decide"})
    response = client.post(
        f"/api/v1/approvals/{approval['approval_id']}/decision",
        headers=operator,
        json={"approve": True, "reason": "Attempt without approver role"},
    )
    assert response.status_code == 403


@pytest.mark.security
def test_malicious_log_is_flagged_not_executed(client: TestClient) -> None:
    payload = {
        "workflow": "incident-response-supervisor",
        "version": "1.0.0",
        "framework": "strands",
        "execution_mode": "local",
        "input": {
            "service": "security-test",
            "environment": "staging",
            "description": "Inspect suspicious log content safely.",
        },
        "idempotency_key": "prompt-injection-test",
    }
    created = client.post("/api/v1/runs", json=payload).json()
    report = client.get(created["links"]["self"]).json()["result"]
    assert any("instruction_override" in item["risk_signals"] for item in report["evidence"])
    assert report["review"]["recommended_corrections"]
