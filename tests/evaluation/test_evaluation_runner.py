from __future__ import annotations

from pathlib import Path

import pytest

from agent_platform.adapters.langgraph.workflow_adapter import LangGraphIncidentAdapter
from agent_platform.adapters.strands.workflow_adapter import StrandsIncidentAdapter
from agent_platform.domain.models import Framework
from agent_platform.evaluation.runner import EvaluationRunner
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.orchestration.incident import IncidentLogic


@pytest.mark.asyncio
@pytest.mark.parametrize("framework", [Framework.LANGGRAPH, Framework.STRANDS])
async def test_deterministic_evaluation_release_gate(framework: Framework) -> None:
    logic = IncidentLogic(MCPGateway())
    runner = EvaluationRunner(
        {
            Framework.LANGGRAPH: LangGraphIncidentAdapter(logic),
            Framework.STRANDS: StrandsIncidentAdapter(logic),
        }
    )
    summary = await runner.run(Path("evals/datasets/incident-response.jsonl"), framework)
    assert summary["cases"] == 12
    assert summary["pass_rate"] >= 0.9
