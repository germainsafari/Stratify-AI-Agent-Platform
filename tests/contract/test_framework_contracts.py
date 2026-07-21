from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import respx

from agent_platform.adapters.langgraph.workflow_adapter import LangGraphIncidentAdapter
from agent_platform.adapters.strands.workflow_adapter import StrandsIncidentAdapter
from agent_platform.domain.models import ExecutionContext, IncidentInput, Principal
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.orchestration.incident import IncidentLogic


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter_type", [LangGraphIncidentAdapter, StrandsIncidentAdapter])
async def test_adapter_returns_internal_incident_contract(adapter_type: type) -> None:
    adapter = adapter_type(IncidentLogic(MCPGateway()))
    context = ExecutionContext(
        principal=Principal(
            id="contract",
            tenant_id="demo",
            roles={"operator"},
            scopes={"tool:invoke:read"},
        )
    )
    report, approval = await adapter.start(
        uuid4(),
        IncidentInput(
            service="checkout-api",
            environment="production",
            description="Checkout latency increased after deployment.",
        ),
        context,
    )
    assert report.classification.service == "checkout-api"
    assert report.evidence
    assert report.review.unsupported_claims == []
    assert approval is True


@pytest.mark.asyncio
@respx.mock
async def test_strands_delegates_review_over_authenticated_a2a(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint = "https://review.example"

    class FakeProtocolAgent:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def get_agent_card(self) -> object:
            return SimpleNamespace(name="review-agent", skills=[{"id": "incident-review"}])

        async def invoke_async(self, prompt: object) -> object:
            assert "tenant_id" in str(prompt)
            return object()

    monkeypatch.setattr(
        "agent_platform.adapters.strands.workflow_adapter.A2AAgent", FakeProtocolAgent
    )
    delegated = respx.post(f"{endpoint}/tasks").mock(
        return_value=httpx.Response(
            200,
            json={"id": "task-1", "status": "completed"},
        )
    )
    polled = respx.get(f"{endpoint}/tasks/task-1").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "task-1",
                "status": "completed",
                "artifacts": [
                    {
                        "verdict": "approved",
                        "unsupported_claims": [],
                        "missing_evidence": [],
                        "policy_violations": [],
                        "recommended_corrections": [],
                        "requires_human_approval": True,
                        "confidence": 0.99,
                    }
                ],
            },
        )
    )
    adapter = StrandsIncidentAdapter(
        IncidentLogic(MCPGateway()),
        review_agent_url=endpoint,
        token_factory=lambda principal: f"token-for-{principal.tenant_id}",
    )
    context = ExecutionContext(
        principal=Principal(
            id="contract",
            tenant_id="demo",
            roles={"operator"},
            scopes={"tool:invoke:read"},
        )
    )
    report, approval = await adapter.start(
        uuid4(),
        IncidentInput(
            service="checkout-api",
            environment="production",
            description="Checkout latency increased after deployment.",
        ),
        context,
    )
    assert report.review.confidence == 0.99
    assert approval is True
    assert delegated.called and polled.called
