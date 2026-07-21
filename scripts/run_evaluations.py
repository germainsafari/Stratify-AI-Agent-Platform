from __future__ import annotations

import asyncio
import json
from pathlib import Path

from agent_platform.adapters.langgraph.workflow_adapter import LangGraphIncidentAdapter
from agent_platform.adapters.strands.workflow_adapter import StrandsIncidentAdapter
from agent_platform.domain.models import Framework
from agent_platform.evaluation.runner import EvaluationRunner
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.orchestration.incident import IncidentLogic


async def evaluate() -> dict[str, object]:
    logic = IncidentLogic(MCPGateway())
    runner = EvaluationRunner(
        {
            Framework.LANGGRAPH: LangGraphIncidentAdapter(logic),
            Framework.STRANDS: StrandsIncidentAdapter(logic),
        }
    )
    dataset = Path("evals/datasets/incident-response.jsonl")
    artifact_root = Path("artifacts/evaluations")
    summaries: dict[str, object] = {}
    failed = False
    for framework in Framework:
        summary = await runner.run(dataset, framework)
        runner.write_reports(summary, artifact_root / framework.value)
        summaries[framework.value] = summary
        failed = failed or summary["pass_rate"] < 0.9
    if failed:
        raise SystemExit("deterministic evaluation quality gate failed")
    return summaries


def main() -> None:
    summaries = asyncio.run(evaluate())
    print(
        json.dumps(
            {
                framework: {
                    "cases": summary["cases"],
                    "pass_rate": summary["pass_rate"],
                }
                for framework, summary in summaries.items()
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
