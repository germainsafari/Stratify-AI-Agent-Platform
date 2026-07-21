from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from agent_platform.api.app import create_app
from agent_platform.config.settings import Settings


def test_health_metrics_registry_and_static_ui(client: TestClient) -> None:
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    assert client.get("/api/v1/health/ready").json() == {"status": "ready"}
    metrics = client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    assert "agent_platform_requests_total" in metrics.text
    tools = client.get("/api/v1/tools").json()
    assert {tool["server"] for tool in tools} == {
        "observability",
        "deployments",
        "knowledge",
    }
    root = client.get("/")
    assert root.status_code == 200
    assert "Stratify" in root.text


def test_definition_validation_publish_get_and_conflict(client: TestClient) -> None:
    seeded_agent = client.get("/api/v1/agents").json()[0]
    seeded_agent.pop("content_hash")
    assert client.post("/api/v1/agents/validate", json=seeded_agent).json()["valid"] is True
    invalid = client.post("/api/v1/agents/validate", json={"kind": "Agent"})
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "CONFIG_INVALID"

    existing = client.post("/api/v1/agents", json=seeded_agent)
    assert existing.status_code == 200
    assert existing.json()["created"] is False
    metadata = seeded_agent["metadata"]
    fetched = client.get(f"/api/v1/agents/{metadata['name']}/versions/{metadata['version']}")
    assert fetched.status_code == 200
    assert fetched.json()["metadata"] == metadata
    assert client.get("/api/v1/agents/missing/versions/1.0.0").status_code == 404

    conflicting = seeded_agent | {
        "metadata": metadata | {"description": "A conflicting immutable version"}
    }
    response = client.post("/api/v1/agents", json=conflicting)
    assert response.status_code == 409
    assert response.json()["code"] == "CONCURRENCY_CONFLICT"

    workflow = client.get("/api/v1/workflows").json()[0]
    workflow.pop("content_hash")
    assert client.post("/api/v1/workflows/validate", json=workflow).json()["valid"] is True
    assert client.post("/api/v1/workflows/validate", json={}).status_code == 400
    name = workflow["metadata"]["name"]
    version = workflow["metadata"]["version"]
    assert client.get(f"/api/v1/workflows/{name}/versions/{version}").status_code == 200
    assert client.get("/api/v1/workflows/missing/versions/1.0.0").status_code == 404


def test_run_controls_stream_rejection_and_evaluations(
    client: TestClient, incident_payload: dict[str, Any]
) -> None:
    response = client.post(
        "/api/v1/runs",
        json=incident_payload | {"idempotency_key": "control-plane-run"},
        headers={"X-Correlation-ID": "corr-control"},
    )
    assert response.headers["X-Correlation-ID"] == "corr-control"
    created = response.json()
    stream = client.get(created["links"]["stream"])
    assert stream.status_code == 200
    assert "event: status" in stream.text

    run_id = created["run_id"]
    assert client.post(f"/api/v1/runs/{run_id}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/v1/runs/{run_id}/cancel").status_code == 409
    assert client.get("/api/v1/runs/00000000-0000-0000-0000-000000000000").status_code == 404

    rejected_created = client.post(
        "/api/v1/runs",
        json=incident_payload | {"idempotency_key": "rejected-control-run"},
    ).json()
    approval = next(
        item
        for item in client.get("/api/v1/approvals").json()
        if item["run_id"] == rejected_created["run_id"]
    )
    rejected = client.post(
        f"/api/v1/runs/{rejected_created['run_id']}/resume",
        json={"approve": False, "reason": "Rollback evidence needs another review"},
    )
    assert rejected.json()["status"] == "rejected"
    assert (
        client.post(
            f"/api/v1/approvals/{approval['approval_id']}/decision",
            json={"approve": True, "reason": "Duplicate decision must fail"},
        ).status_code
        == 409
    )

    no_pending = client.post(
        "/api/v1/runs",
        json=incident_payload
        | {
            "idempotency_key": "resume-without-approval",
            "input": incident_payload["input"] | {"environment": "staging"},
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/runs/{no_pending['run_id']}/resume",
            json={"approve": True, "reason": "There is no pending gate"},
        ).status_code
        == 404
    )

    evaluation = client.post("/api/v1/evaluations", json={"framework": "langgraph"})
    assert evaluation.status_code == 200
    evaluation_id = evaluation.json()["evaluation_id"]
    assert client.get(f"/api/v1/evaluations/{evaluation_id}").status_code == 200
    assert client.get("/api/v1/evaluations/missing").status_code == 404


def test_development_token_and_production_auth(tmp_path: Path) -> None:
    test_settings = Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'token.db'}",
        jwt_secret="test-token-secret-with-32-bytes-minimum",
        otel_endpoint=None,
    )
    with TestClient(create_app(test_settings)) as local:
        token = local.post(
            "/api/v1/dev/token",
            json={"user": "casey", "tenant": "demo", "roles": ["viewer"]},
        ).json()["token"]
        assert (
            local.get("/api/v1/agents", headers={"Authorization": f"Bearer {token}"}).status_code
            == 200
        )

    production = test_settings.model_copy(
        update={
            "environment": "production",
            "database_url": f"sqlite+aiosqlite:///{tmp_path / 'production.db'}",
        }
    )
    with TestClient(create_app(production)) as secured:
        assert secured.get("/api/v1/agents").status_code == 401
        assert secured.post("/api/v1/dev/token", json={}).status_code == 404
