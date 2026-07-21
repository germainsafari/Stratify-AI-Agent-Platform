from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from agent_platform.domain.models import (
    Evidence,
    ExecutionContext,
    IncidentClassification,
    IncidentInput,
    IncidentReport,
    RemediationPlan,
    ReviewResult,
    RootCause,
)
from agent_platform.orchestration.incident import IncidentLogic


class IncidentState(TypedDict, total=False):
    incident: IncidentInput
    context: ExecutionContext
    classification: IncidentClassification
    evidence: Annotated[list[Evidence], operator.add]
    root_cause: RootCause
    customer_impact: str
    remediation: RemediationPlan
    review: ReviewResult
    approved: bool
    audit_id: str
    report: IncidentReport


class LangGraphIncidentAdapter:
    def __init__(self, logic: IncidentLogic) -> None:
        self.logic = logic
        self.checkpointer = InMemorySaver()
        self.graph = self._build_graph()

    def _build_graph(self) -> Any:
        logic = self.logic

        async def triage(state: IncidentState) -> dict[str, Any]:
            return {"classification": logic.triage(state["incident"])}

        async def observability(state: IncidentState) -> dict[str, Any]:
            return {
                "evidence": await logic.observability_evidence(state["incident"], state["context"])
            }

        async def deployments(state: IncidentState) -> dict[str, Any]:
            return {
                "evidence": await logic.deployment_evidence(state["incident"], state["context"])
            }

        async def knowledge(state: IncidentState) -> dict[str, Any]:
            return {"evidence": await logic.knowledge_evidence(state["incident"], state["context"])}

        async def synthesize(state: IncidentState) -> dict[str, Any]:
            root, impact, remediation = logic.synthesize(
                state["incident"], state.get("evidence", [])
            )
            return {"root_cause": root, "customer_impact": impact, "remediation": remediation}

        async def review(state: IncidentState) -> dict[str, Any]:
            return {
                "review": logic.review(
                    state["incident"],
                    state["root_cause"],
                    state["remediation"],
                    state.get("evidence", []),
                )
            }

        def route_review(state: IncidentState) -> str:
            return "approval" if state["review"].requires_human_approval else "finalize"

        def approval(state: IncidentState) -> dict[str, Any]:
            approved = interrupt(
                {
                    "question": "Approve the production rollback plan?",
                    "risk": state["remediation"].risk,
                    "action": state["remediation"].rollback_plan,
                }
            )
            return {"approved": bool(approved)}

        async def finalize(state: IncidentState) -> dict[str, Any]:
            return {"report": logic.report_from_state(dict(state))}

        builder = StateGraph(IncidentState)
        builder.add_node("triage", triage)
        builder.add_node("observability", observability)
        builder.add_node("deployments", deployments)
        builder.add_node("knowledge", knowledge)
        builder.add_node("synthesize", synthesize)
        builder.add_node("review", review)
        builder.add_node("approval", approval)
        builder.add_node("finalize", finalize)
        builder.add_edge(START, "triage")
        builder.add_edge("triage", "observability")
        builder.add_edge("triage", "deployments")
        builder.add_edge("triage", "knowledge")
        builder.add_edge(["observability", "deployments", "knowledge"], "synthesize")
        builder.add_edge("synthesize", "review")
        builder.add_conditional_edges(
            "review", route_review, {"approval": "approval", "finalize": "finalize"}
        )
        builder.add_edge("approval", "finalize")
        builder.add_edge("finalize", END)
        return builder.compile(checkpointer=self.checkpointer)

    async def start(
        self, run_id: UUID, incident: IncidentInput, context: ExecutionContext
    ) -> tuple[IncidentReport, bool]:
        config = {"configurable": {"thread_id": str(run_id)}}
        result = await self.graph.ainvoke(
            {"incident": incident, "context": context, "evidence": []}, config=config
        )
        interrupted = bool(result.get("__interrupt__"))
        report = result.get("report") or self.logic.report_from_state(result)
        return report, interrupted

    async def resume(self, run_id: UUID, approved: bool) -> IncidentReport:
        config = {"configurable": {"thread_id": str(run_id)}}
        result = await self.graph.ainvoke(Command(resume=approved), config=config)
        return result.get("report") or self.logic.report_from_state(result)
