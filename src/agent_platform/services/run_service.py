from __future__ import annotations

import json
from uuid import UUID

import structlog

from agent_platform.adapters.cache.redis_queue import RedisLeaseQueue
from agent_platform.adapters.langgraph.workflow_adapter import LangGraphIncidentAdapter
from agent_platform.adapters.persistence.repositories import PlatformRepository
from agent_platform.adapters.strands.workflow_adapter import StrandsIncidentAdapter
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import (
    ApprovalDecision,
    ApprovalEvent,
    ApprovalRequest,
    ExecutionContext,
    Framework,
    Principal,
    RunCreate,
    RunRecord,
    RunStatus,
    StatusEvent,
    StepEvent,
)

logger = structlog.get_logger(__name__)


class RunService:
    def __init__(
        self,
        repository: PlatformRepository,
        langgraph: LangGraphIncidentAdapter,
        strands: StrandsIncidentAdapter,
        queue: RedisLeaseQueue | None = None,
    ) -> None:
        self.repository = repository
        self.queue = queue
        self.adapters: dict[Framework, LangGraphIncidentAdapter | StrandsIncidentAdapter] = {
            Framework.LANGGRAPH: langgraph,
            Framework.STRANDS: strands,
        }

    async def start(self, request: RunCreate, principal: Principal) -> RunRecord:
        if "workflow:run" not in principal.scopes and "platform_admin" not in principal.roles:
            raise PlatformError(
                ErrorCode.POLICY_DENIED, "workflow:run scope required", status_code=403
            )
        if request.workflow not in {
            "incident-response-supervisor",
            "incident-response-supervisor-strands",
        }:
            raise PlatformError(ErrorCode.WORKFLOW_NOT_FOUND, "Workflow not found", status_code=404)
        run = RunRecord(
            tenant_id=principal.tenant_id,
            workflow=request.workflow,
            version=request.version,
            framework=request.framework,
            status=RunStatus.QUEUED,
            input=request.input,
            idempotency_key=request.idempotency_key,
        )
        run, created = await self.repository.create_or_get_run(run)
        if not created:
            return run
        if request.execution_mode == "worker":
            if self.queue is None:
                raise PlatformError(
                    ErrorCode.CONCURRENCY_CONFLICT,
                    "Worker execution is not configured",
                    status_code=503,
                )
            await self.queue.enqueue(
                {
                    "run_id": str(run.run_id),
                    "principal": principal.model_dump(mode="json"),
                },
                job_id=str(run.run_id),
            )
            return run
        return await self.execute_existing(run.run_id, principal)

    async def execute_existing(self, run_id: UUID, principal: Principal) -> RunRecord:
        """Execute a persisted queued run; used by both inline and Redis workers."""
        run = await self.repository.get_run(run_id, principal.tenant_id)
        if run.status not in {RunStatus.QUEUED, RunStatus.RETRYING}:
            return run
        context = ExecutionContext(principal=principal, run_id=run.run_id)
        context.correlation.trace_id = run.trace_id
        context.correlation.correlation_id = run.correlation_id
        await self._status(run, RunStatus.RUNNING, "Investigation started", sequence=1)
        await self.repository.add_event(
            StepEvent(
                run_id=run.run_id,
                sequence=2,
                node="triage-and-evidence",
                outcome="started",
                detail="Triage and parallel evidence collection started",
            )
        )
        try:
            report, requires_approval = await self.adapters[run.framework].start(
                run.run_id, run.input, context
            )
            await self.repository.add_event(
                StepEvent(
                    run_id=run.run_id,
                    sequence=3,
                    node="triage-and-evidence",
                    outcome="completed",
                    detail=f"Collected {len(report.evidence)} cited evidence records",
                )
            )
            await self.repository.audit(
                principal,
                "workflow.investigated",
                {"framework": run.framework.value, "evidence_count": len(report.evidence)},
                run.run_id,
            )
            if requires_approval:
                approval = ApprovalRequest(
                    run_id=run.run_id,
                    tenant_id=run.tenant_id,
                    risk=report.remediation.risk,
                    action=json.dumps(report.remediation.rollback_plan),
                )
                await self.repository.put_checkpoint(
                    run.run_id, {"report": report.model_dump(mode="json")}
                )
                await self.repository.create_approval(approval)
                await self.repository.update_run(
                    run.run_id,
                    run.tenant_id,
                    RunStatus.WAITING_FOR_APPROVAL,
                    result=report,
                )
                await self.repository.add_event(
                    ApprovalEvent(
                        run_id=run.run_id,
                        sequence=4,
                        approval_id=approval.approval_id,
                        status="requested",
                    )
                )
                return await self.repository.get_run(run.run_id, run.tenant_id)
            await self.repository.update_run(
                run.run_id, run.tenant_id, RunStatus.SUCCEEDED, result=report
            )
            await self.repository.add_event(
                StatusEvent(
                    run_id=run.run_id,
                    sequence=4,
                    status=RunStatus.SUCCEEDED,
                    message="Investigation completed",
                )
            )
            return await self.repository.get_run(run.run_id, run.tenant_id)
        except Exception:
            await self.repository.update_run(run.run_id, run.tenant_id, RunStatus.FAILED)
            await self.repository.add_event(
                StatusEvent(
                    run_id=run.run_id,
                    sequence=4,
                    status=RunStatus.FAILED,
                    message="Investigation failed safely",
                )
            )
            raise

    async def decide(
        self,
        approval_id: UUID,
        decision: ApprovalDecision,
        principal: Principal,
    ) -> RunRecord:
        approval = await self.repository.decide_approval(approval_id, principal, decision)
        run = await self.repository.get_run(approval.run_id, principal.tenant_id)
        if run.status is not RunStatus.WAITING_FOR_APPROVAL:
            raise PlatformError(
                ErrorCode.CONCURRENCY_CONFLICT, "Run is not waiting for approval", status_code=409
            )
        report = run.result
        if report is None:
            checkpoint = await self.repository.get_checkpoint(run.run_id)
            if not checkpoint:
                raise PlatformError(ErrorCode.CONCURRENCY_CONFLICT, "Run checkpoint is missing")
            from agent_platform.domain.models import IncidentReport

            report = IncidentReport.model_validate(checkpoint["report"])
        if decision.approve:
            try:
                report = await self.adapters[run.framework].resume(run.run_id, True)
            except (KeyError, ValueError) as exc:
                # Durable report is the recovery source after a process restart.
                logger.info(
                    "workflow.resume.recovered_from_checkpoint",
                    run_id=str(run.run_id),
                    error_type=type(exc).__name__,
                )
            status = RunStatus.SUCCEEDED
        else:
            status = RunStatus.REJECTED
        await self.repository.update_run(run.run_id, run.tenant_id, status, result=report)
        events = await self.repository.list_events(run.run_id, run.tenant_id)
        await self.repository.add_event(
            ApprovalEvent(
                run_id=run.run_id,
                sequence=len(events) + 1,
                approval_id=approval_id,
                status="approved" if decision.approve else "rejected",
            )
        )
        await self.repository.audit(
            principal,
            "approval.decided",
            {"approval_id": str(approval_id), "approved": decision.approve},
            run.run_id,
        )
        return await self.repository.get_run(run.run_id, run.tenant_id)

    async def cancel(self, run_id: UUID, principal: Principal) -> RunRecord:
        if "run:cancel" not in principal.scopes and "platform_admin" not in principal.roles:
            raise PlatformError(
                ErrorCode.POLICY_DENIED, "run:cancel scope required", status_code=403
            )
        run = await self.repository.get_run(run_id, principal.tenant_id)
        if run.status in {
            RunStatus.SUCCEEDED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
            RunStatus.REJECTED,
            RunStatus.TIMED_OUT,
            RunStatus.DEAD_LETTERED,
        }:
            raise PlatformError(
                ErrorCode.CONCURRENCY_CONFLICT, "Terminal run cannot be cancelled", status_code=409
            )
        return await self.repository.update_run(run.run_id, run.tenant_id, RunStatus.CANCELLED)

    async def _status(
        self, run: RunRecord, status: RunStatus, message: str, *, sequence: int
    ) -> None:
        await self.repository.update_run(run.run_id, run.tenant_id, status)
        await self.repository.add_event(
            StatusEvent(run_id=run.run_id, sequence=sequence, status=status, message=message)
        )
