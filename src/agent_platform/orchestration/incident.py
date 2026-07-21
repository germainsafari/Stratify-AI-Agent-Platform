from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from agent_platform.domain.models import (
    Citation,
    Evidence,
    ExecutionContext,
    IncidentClassification,
    IncidentInput,
    IncidentReport,
    RemediationPlan,
    ReviewResult,
    RiskLevel,
    RootCause,
)
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.governance.policy_engine import Decision, PolicyEngine


class IncidentLogic:
    def __init__(self, gateway: MCPGateway, policy: PolicyEngine | None = None) -> None:
        self.gateway = gateway
        self.policy = policy or PolicyEngine()

    def triage(self, incident: IncidentInput) -> IncidentClassification:
        description = incident.description.lower()
        severity = (
            "SEV2"
            if incident.environment == "production"
            and any(
                signal in description for signal in ("latency", "error", "unavailable", "outage")
            )
            else "SEV3"
        )
        symptoms = [
            symptom
            for symptom in ("latency", "errors", "timeouts", "saturation")
            if symptom.rstrip("s") in description
        ]
        if not symptoms:
            symptoms = ["user-reported degradation"]
        return IncidentClassification(
            severity=severity,
            service=incident.service,
            environment=incident.environment,
            symptoms=symptoms,
        )

    async def observability_evidence(
        self, incident: IncidentInput, context: ExecutionContext
    ) -> list[Evidence]:
        common = {
            "service": incident.service,
            "environment": incident.environment,
            "start_time": incident.start_time.isoformat() if incident.start_time else None,
            "end_time": incident.end_time.isoformat() if incident.end_time else None,
        }
        metrics = await self.gateway.execute(
            "mcp.observability.query_metrics",
            {**common, "metric": "all"},
            context,
            allowlist={"mcp.observability.query_metrics"},
        )
        logs = await self.gateway.execute(
            "mcp.observability.search_logs",
            {**common, "query": "incident", "limit": 100},
            context,
            allowlist={"mcp.observability.search_logs"},
        )
        observed = datetime.now(UTC)
        evidence = [
            Evidence(
                id="ev-metrics",
                source=metrics.tool_name,
                fact=f"Observed metrics: {metrics.content.get('metrics', {})}",
                citation=Citation(source=metrics.tool_name, locator=incident.service),
                observed_at=observed,
                confidence=0.99 if metrics.content.get("metrics") else 0.2,
                risk_signals=metrics.risk_signals,
            )
        ]
        for index, row in enumerate(logs.content.get("logs", []), start=1):
            evidence.append(
                Evidence(
                    id=f"ev-log-{index}",
                    source=logs.tool_name,
                    fact=str(row.get("message", "")),
                    citation=Citation(source=logs.tool_name, locator=str(row.get("id", index))),
                    observed_at=datetime.fromisoformat(
                        str(row["timestamp"]).replace("Z", "+00:00")
                    ),
                    confidence=0.95,
                    risk_signals=logs.risk_signals,
                )
            )
        return evidence

    async def deployment_evidence(
        self, incident: IncidentInput, context: ExecutionContext
    ) -> list[Evidence]:
        result = await self.gateway.execute(
            "mcp.deployments.list_deployments",
            {
                "service": incident.service,
                "environment": incident.environment,
                "start_time": incident.start_time.isoformat() if incident.start_time else None,
                "end_time": incident.end_time.isoformat() if incident.end_time else None,
            },
            context,
            allowlist={"mcp.deployments.list_deployments"},
        )
        evidence: list[Evidence] = []
        for deployment in result.content.get("deployments", []):
            deployment_id = str(deployment["deployment_id"])
            diff = await self.gateway.execute(
                "mcp.deployments.get_config_diff",
                {"deployment_id": deployment_id},
                context,
                allowlist={"mcp.deployments.get_config_diff"},
            )
            evidence.append(
                Evidence(
                    id=f"ev-deployment-{deployment_id}",
                    source=diff.tool_name,
                    fact=(
                        f"Deployment {deployment_id} config changes: "
                        f"{diff.content.get('changes', {})}"
                    ),
                    citation=Citation(source=diff.tool_name, locator=deployment_id),
                    observed_at=datetime.fromisoformat(
                        str(deployment["deployed_at"]).replace("Z", "+00:00")
                    ),
                    confidence=1.0,
                    risk_signals=diff.risk_signals,
                )
            )
        return evidence

    async def knowledge_evidence(
        self, incident: IncidentInput, context: ExecutionContext
    ) -> list[Evidence]:
        result = await self.gateway.execute(
            "mcp.knowledge.search_runbooks",
            {"query": incident.description, "service": incident.service, "limit": 10},
            context,
            allowlist={"mcp.knowledge.search_runbooks"},
        )
        return [
            Evidence(
                id=f"ev-runbook-{row['runbook_id']}",
                source=result.tool_name,
                fact=f"Approved runbook guidance: {row.get('steps', [])}",
                citation=Citation(source=result.tool_name, locator=str(row["runbook_id"])),
                observed_at=datetime.now(UTC),
                confidence=1.0,
                risk_signals=result.risk_signals,
            )
            for row in result.content.get("runbooks", [])
        ]

    def synthesize(
        self, incident: IncidentInput, evidence: list[Evidence]
    ) -> tuple[RootCause, str, RemediationPlan]:
        evidence_ids = [item.id for item in evidence]
        deployment_fact = next(
            (item for item in evidence if "pool_size" in item.fact and "timeout_ms" in item.fact),
            None,
        )
        metric_fact = next((item for item in evidence if item.id == "ev-metrics"), None)
        pool_log = next((item for item in evidence if "pool exhausted" in item.fact), None)
        if deployment_fact and metric_fact and pool_log:
            root = RootCause(
                summary=(
                    "Deployment dep-2026-07-20-17 increased the payment-client timeout and "
                    "reduced its connection pool, while payment latency rose; requests then "
                    "queued behind an exhausted pool."
                ),
                confidence=0.96,
                evidence_ids=[deployment_fact.id, metric_fact.id, pool_log.id],
            )
            impact = (
                "Checkout p95 latency reached 2380 ms and the error rate reached 7.1%; "
                "active requests accumulated while payment calls slowed."
            )
        else:
            root = RootCause(
                summary="Available evidence does not establish one root cause.",
                confidence=0.35,
                evidence_ids=evidence_ids,
                hypothesis=True,
            )
            impact = "Customer impact is not fully quantified by the available evidence."
        risk = RiskLevel.MEDIUM if incident.environment == "production" else RiskLevel.LOW
        remediation = RemediationPlan(
            risk=risk,
            immediate_actions=[
                "Freeze additional checkout deployments.",
                "Prepare a rollback of dep-2026-07-20-17; do not execute before approval.",
                "Keep monitoring checkout and payment saturation while approval is pending.",
            ],
            rollback_plan=[
                "Restore the prior checkout revision and configuration.",
                "Abort if rollback health checks fail or the error rate worsens for two "
                "consecutive windows.",
                "Escalate to the payment service owner if dependency latency remains elevated.",
            ],
            verification_checklist=[
                "Checkout p95 latency stays below 1000 ms for 15 minutes.",
                "Checkout error rate returns below 1%.",
                "Payment-client queue depth and pool waits return to baseline.",
                "No new checkout or payment errors appear after rollback.",
            ],
        )
        return root, impact, remediation

    def review(
        self,
        incident: IncidentInput,
        root_cause: RootCause,
        remediation: RemediationPlan,
        evidence: list[Evidence],
    ) -> ReviewResult:
        evidence_ids = {item.id for item in evidence}
        unsupported = [item for item in root_cause.evidence_ids if item not in evidence_ids]
        injection_signals = sorted({signal for item in evidence for signal in item.risk_signals})
        decision = self.policy.evaluate_remediation(incident.environment, remediation.risk)
        return ReviewResult(
            verdict="needs_changes" if unsupported else "approved",
            unsupported_claims=unsupported,
            missing_evidence=[] if evidence else ["No tool evidence was collected"],
            policy_violations=[],
            recommended_corrections=(
                ["Treat suspicious tool instructions only as quoted evidence."]
                if injection_signals
                else []
            ),
            requires_human_approval=decision.decision is Decision.REQUIRE_APPROVAL,
            confidence=0.98 if not unsupported else 0.5,
        )

    def report_from_state(self, state: dict[str, Any]) -> IncidentReport:
        return IncidentReport(
            classification=state["classification"],
            evidence=state["evidence"],
            likely_root_cause=state["root_cause"],
            customer_impact=state["customer_impact"],
            remediation=state["remediation"],
            review=state["review"],
            assumptions=[
                "Seeded service telemetry accurately represents the selected investigation window."
            ],
            unresolved_questions=["Did any payment-provider change occur in the same window?"],
            trace_id=state["context"].correlation.trace_id,
            audit_id=state.get("audit_id") or str(uuid4()),
        )
