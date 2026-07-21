from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient


@pytest.mark.e2e
def test_langgraph_incident_pauses_approves_and_finishes(
    client: TestClient, incident_payload: dict[str, Any]
) -> None:
    response = client.post("/api/v1/runs", json=incident_payload)
    assert response.status_code == 200, response.text
    created = response.json()
    run = client.get(created["links"]["self"]).json()
    assert run["status"] == "waiting_for_approval"
    report = run["result"]
    assert report["classification"]["severity"] == "SEV2"
    assert report["likely_root_cause"]["confidence"] >= 0.9
    assert report["likely_root_cause"]["hypothesis"] is False
    assert len(report["evidence"]) >= 4
    assert all(item["citation"]["locator"] for item in report["evidence"])
    assert report["review"]["unsupported_claims"] == []
    assert report["trace_id"] == run["trace_id"]

    approvals = client.get("/api/v1/approvals").json()
    pending = next(item for item in approvals if item["run_id"] == run["run_id"])
    decided = client.post(
        f"/api/v1/approvals/{pending['approval_id']}/decision",
        json={"approve": True, "reason": "Evidence and rollback criteria reviewed"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "succeeded"

    events = client.get(created["links"]["events"]).json()
    assert [item["sequence"] for item in events] == list(range(1, len(events) + 1))
    assert events[-1]["status"] == "approved"


@pytest.mark.e2e
def test_strands_external_contract_matches_langgraph(
    client: TestClient, incident_payload: dict[str, Any]
) -> None:
    reports = {}
    for framework in ("langgraph", "strands"):
        payload = incident_payload | {
            "framework": framework,
            "idempotency_key": f"contract-{framework}",
        }
        created = client.post("/api/v1/runs", json=payload).json()
        reports[framework] = client.get(created["links"]["self"]).json()["result"]
    assert reports["langgraph"]["classification"] == reports["strands"]["classification"]
    assert (
        reports["langgraph"]["likely_root_cause"]["summary"]
        == reports["strands"]["likely_root_cause"]["summary"]
    )
    assert reports["langgraph"]["review"] == reports["strands"]["review"]


@pytest.mark.e2e
def test_staging_incident_completes_without_approval(
    client: TestClient, incident_payload: dict[str, Any]
) -> None:
    payload = incident_payload | {
        "input": incident_payload["input"] | {"environment": "staging"},
        "idempotency_key": "staging-no-approval",
    }
    created = client.post("/api/v1/runs", json=payload).json()
    run = client.get(created["links"]["self"]).json()
    assert run["status"] == "succeeded"
    assert run["result"]["review"]["requires_human_approval"] is False
