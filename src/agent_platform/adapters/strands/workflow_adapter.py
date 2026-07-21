from __future__ import annotations

import json
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from typing import Any, TypeVar
from uuid import UUID

import httpx
from a2a.client import ClientConfig
from opentelemetry import trace
from pydantic import BaseModel
from strands import Agent
from strands.agent.a2a_agent import A2AAgent
from strands.models.model import Model
from strands.multiagent import GraphBuilder
from strands.multiagent.base import Status
from strands.types.content import Messages, SystemContentBlock
from strands.types.streaming import StreamEvent
from strands.types.tools import ToolChoice, ToolSpec
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import (
    ExecutionContext,
    IncidentInput,
    IncidentReport,
    Principal,
    ReviewResult,
)
from agent_platform.gateway.a2a.client import A2AClient
from agent_platform.observability.metrics import A2A_CALLS
from agent_platform.orchestration.incident import IncidentLogic
from agent_platform.orchestration.patterns import BudgetCounter, parallel

tracer = trace.get_tracer(__name__)
T = TypeVar("T", bound=BaseModel)


class DeterministicStrandsModel(Model):
    """No-cost Strands model used to exercise the native agent graph locally."""

    def update_config(self, **model_config: Any) -> None:
        del model_config

    def get_config(self) -> dict[str, Any]:
        return {"model_id": "deterministic-strands", "temperature": 0}

    async def structured_output(
        self,
        output_model: type[T],
        prompt: Messages,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[dict[str, T | Any], None]:
        del output_model, prompt, system_prompt, kwargs
        raise RuntimeError("The deterministic graph does not request structured model output")
        yield {}

    async def stream(
        self,
        messages: Messages,
        tool_specs: list[ToolSpec] | None = None,
        system_prompt: str | None = None,
        *,
        tool_choice: ToolChoice | None = None,
        system_prompt_content: list[SystemContentBlock] | None = None,
        invocation_state: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[StreamEvent]:
        del (
            messages,
            tool_specs,
            system_prompt,
            tool_choice,
            system_prompt_content,
            invocation_state,
            kwargs,
        )
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockStart": {"start": {}, "contentBlockIndex": 0}}
        yield {
            "contentBlockDelta": {
                "delta": {"text": "bounded deterministic specialist completed"},
                "contentBlockIndex": 0,
            }
        }
        yield {"contentBlockStop": {"contentBlockIndex": 0}}
        yield {"messageStop": {"stopReason": "end_turn"}}
        yield {
            "metadata": {
                "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
                "metrics": {"latencyMs": 1},
            }
        }


class StrandsIncidentAdapter:
    """Native Strands graph normalized to the platform workflow contract."""

    def __init__(
        self,
        logic: IncidentLogic,
        *,
        review_agent_url: str | None = None,
        token_factory: Callable[[Principal], str] | None = None,
    ) -> None:
        self.logic = logic
        self.review_agent_url = review_agent_url
        self.token_factory = token_factory
        self._checkpoints: dict[UUID, IncidentReport] = {}
        self.graph = self._build_graph()

    @staticmethod
    def _build_graph() -> Any:
        builder = GraphBuilder()
        builder.set_graph_id("incident-response-strands")
        builder.set_max_node_executions(20)
        builder.set_execution_timeout(60)
        model = DeterministicStrandsModel()
        for node in (
            "triage",
            "observability",
            "deployments",
            "knowledge",
            "synthesize",
            "review",
        ):
            builder.add_node(Agent(model=model, name=node, callback_handler=None), node)
        for evidence_node in ("observability", "deployments", "knowledge"):
            builder.add_edge("triage", evidence_node)
            builder.add_edge(evidence_node, "synthesize")
        builder.add_edge("synthesize", "review")
        return builder.build()

    async def start(
        self, run_id: UUID, incident: IncidentInput, context: ExecutionContext
    ) -> tuple[IncidentReport, bool]:
        graph_result = await self.graph.invoke_async(
            f"Investigate {incident.service} in {incident.environment}",
            invocation_state={"run_id": str(run_id), "tenant_id": context.principal.tenant_id},
        )
        if graph_result.status is not Status.COMPLETED:
            raise RuntimeError("Strands graph did not complete")

        classification = self.logic.triage(incident)
        budget = BudgetCounter(max_steps=30, max_tool_calls=20)
        branches = await parallel(
            incident,
            {
                "observability": lambda value: self.logic.observability_evidence(value, context),
                "deployments": lambda value: self.logic.deployment_evidence(value, context),
                "knowledge": lambda value: self.logic.knowledge_evidence(value, context),
            },
            budget,
            join="all",
        )
        evidence = [item for values in branches.values() for item in values]
        root, impact, remediation = self.logic.synthesize(incident, evidence)
        review = self.logic.review(incident, root, remediation, evidence)
        if self.review_agent_url and self.token_factory:
            review = await self._remote_review(
                run_id,
                incident,
                context,
                [item.id for item in evidence],
                root.evidence_ids,
                remediation.risk.value,
            )
        state = {
            "incident": incident,
            "context": context,
            "classification": classification,
            "evidence": evidence,
            "root_cause": root,
            "customer_impact": impact,
            "remediation": remediation,
            "review": review,
        }
        report = self.logic.report_from_state(state)
        if review.requires_human_approval:
            self._checkpoints[run_id] = report
        return report, review.requires_human_approval

    async def _remote_review(
        self,
        run_id: UUID,
        incident: IncidentInput,
        context: ExecutionContext,
        evidence_ids: list[str],
        claim_evidence_ids: list[str],
        risk: str,
    ) -> ReviewResult:
        if self.token_factory is None:
            raise RuntimeError("Remote review token factory is not configured")
        token = self.token_factory(context.principal)
        client = A2AClient(self.review_agent_url or "", token)
        payload = {
            "tenant_id": context.principal.tenant_id,
            "evidence_ids": evidence_ids,
            "claim_evidence_ids": claim_evidence_ids,
            "risk": risk,
            "environment": incident.environment,
        }
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(3),
                wait=wait_exponential_jitter(initial=0.1, max=1),
                retry=retry_if_exception_type(PlatformError),
                reraise=True,
            ):
                with attempt:
                    try:
                        protocol_headers = {
                            "Authorization": f"Bearer {token}",
                            "Idempotency-Key": f"protocol-review-{run_id}",
                            "X-Correlation-ID": context.correlation.correlation_id,
                        }
                        async with httpx.AsyncClient(
                            headers=protocol_headers, timeout=30
                        ) as protocol_http:
                            remote_agent = A2AAgent(
                                f"{(self.review_agent_url or '').rstrip('/')}/a2a",
                                client_config=ClientConfig(
                                    httpx_client=protocol_http,
                                    streaming=True,
                                ),
                            )
                            with tracer.start_as_current_span("a2a.discover"):
                                card = await remote_agent.get_agent_card()
                            if not card.skills:
                                raise RuntimeError("Remote review agent exposes no skills")
                            with tracer.start_as_current_span("a2a.protocol.invoke"):
                                await remote_agent.invoke_async(json.dumps(payload, sort_keys=True))
                    except PlatformError:
                        raise
                    except Exception as exc:
                        raise PlatformError(
                            ErrorCode.A2A_AGENT_UNAVAILABLE,
                            "Protocol-native remote review invocation failed",
                            status_code=503,
                        ) from exc
                    with tracer.start_as_current_span("a2a.delegate") as span:
                        span.set_attribute("a2a.agent", str(card.name or "review-agent"))
                        task = await client.create_task(
                            payload,
                            idempotency_key=f"review-{run_id}",
                            correlation_id=context.correlation.correlation_id,
                        )
                    task_id = str(task.get("id") or task.get("task_id"))
                    with tracer.start_as_current_span("a2a.poll"):
                        completed = await client.get_task(task_id)
                    artifact = completed["artifacts"][0]
                    A2A_CALLS.labels("review", "success").inc()
                    return ReviewResult.model_validate(artifact)
        except Exception:
            A2A_CALLS.labels("review", "error").inc()
            raise
        raise RuntimeError("Remote review retry loop ended unexpectedly")

    async def resume(self, run_id: UUID, approved: bool) -> IncidentReport:
        del approved
        return self._checkpoints.pop(run_id)
