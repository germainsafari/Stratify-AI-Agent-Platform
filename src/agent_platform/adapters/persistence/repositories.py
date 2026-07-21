from __future__ import annotations

from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from agent_platform.adapters.persistence.database import Database
from agent_platform.adapters.persistence.models import (
    AgentDefinitionRow,
    ApprovalDecisionRow,
    ApprovalRequestRow,
    AuditEventRow,
    CheckpointRow,
    OutboxEventRow,
    RunEventRow,
    RunRow,
    WorkflowDefinitionRow,
)
from agent_platform.config.loader import content_hash
from agent_platform.config.models import AgentDefinition, Definition
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import (
    AgentEvent,
    ApprovalDecision,
    ApprovalRequest,
    Framework,
    IncidentInput,
    IncidentReport,
    Principal,
    RunBudget,
    RunRecord,
    RunStatus,
    utc_now,
)

event_adapter: TypeAdapter[AgentEvent] = TypeAdapter(AgentEvent)


class PlatformRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def create_or_get_run(self, run: RunRecord) -> tuple[RunRecord, bool]:
        async with self.database.session() as session:
            try:
                async with session.begin():
                    session.add(
                        RunRow(
                            run_id=str(run.run_id),
                            tenant_id=run.tenant_id,
                            workflow=run.workflow,
                            workflow_version=run.version,
                            framework=run.framework.value,
                            status=run.status.value,
                            input=run.input.model_dump(mode="json"),
                            result=None,
                            trace_id=run.trace_id,
                            correlation_id=run.correlation_id,
                            idempotency_key=run.idempotency_key,
                            budget=run.budget.model_dump(mode="json"),
                            created_at=run.created_at,
                            updated_at=run.updated_at,
                            version_number=run.version_number,
                        )
                    )
                    session.add(
                        OutboxEventRow(
                            id=str(uuid4()),
                            aggregate_id=str(run.run_id),
                            event_type="run.created",
                            payload={"run_id": str(run.run_id), "tenant_id": run.tenant_id},
                        )
                    )
            except IntegrityError:
                if not run.idempotency_key:
                    raise
                existing = await session.scalar(
                    select(RunRow).where(
                        RunRow.tenant_id == run.tenant_id,
                        RunRow.idempotency_key == run.idempotency_key,
                    )
                )
                if existing is None:
                    raise
                return self._run_from_row(existing), False
        return run, True

    async def get_run(self, run_id: UUID, tenant_id: str) -> RunRecord:
        async with self.database.session() as session:
            row = await session.scalar(
                select(RunRow).where(RunRow.run_id == str(run_id), RunRow.tenant_id == tenant_id)
            )
        if row is None:
            raise PlatformError(ErrorCode.NOT_FOUND, "Run not found", status_code=404)
        return self._run_from_row(row)

    async def update_run(
        self,
        run_id: UUID,
        tenant_id: str,
        status: RunStatus,
        *,
        result: IncidentReport | None = None,
    ) -> RunRecord:
        async with self.database.session() as session, session.begin():
            row = await session.scalar(
                select(RunRow)
                .where(RunRow.run_id == str(run_id), RunRow.tenant_id == tenant_id)
                .with_for_update()
            )
            if row is None:
                raise PlatformError(ErrorCode.NOT_FOUND, "Run not found", status_code=404)
            row.status = status.value
            row.result = result.model_dump(mode="json") if result else row.result
            row.updated_at = utc_now()
            row.version_number += 1
            session.add(
                OutboxEventRow(
                    id=str(uuid4()),
                    aggregate_id=str(run_id),
                    event_type=f"run.{status.value}",
                    payload={"run_id": str(run_id), "status": status.value},
                )
            )
        return self._run_from_row(row)

    async def add_event(self, event: AgentEvent) -> None:
        payload = event.model_dump(mode="json")
        async with self.database.session() as session, session.begin():
            session.add(
                RunEventRow(
                    id=str(event.id),
                    run_id=str(event.run_id),
                    sequence=event.sequence,
                    event_type=event.type,
                    payload=payload,
                )
            )

    async def list_events(self, run_id: UUID, tenant_id: str) -> list[AgentEvent]:
        await self.get_run(run_id, tenant_id)
        async with self.database.session() as session:
            rows = list(
                (
                    await session.scalars(
                        select(RunEventRow)
                        .where(RunEventRow.run_id == str(run_id))
                        .order_by(RunEventRow.sequence)
                    )
                ).all()
            )
        return [event_adapter.validate_python(row.payload) for row in rows]

    async def list_events_with_status(
        self, run_id: UUID, tenant_id: str
    ) -> tuple[list[AgentEvent], RunStatus]:
        """Load a tenant-scoped stream snapshot in one database round trip."""
        async with self.database.session() as session:
            rows = list(
                (
                    await session.execute(
                        select(RunRow.status, RunEventRow.payload)
                        .outerjoin(RunEventRow, RunEventRow.run_id == RunRow.run_id)
                        .where(
                            RunRow.run_id == str(run_id),
                            RunRow.tenant_id == tenant_id,
                        )
                        .order_by(RunEventRow.sequence)
                    )
                ).all()
            )
        if not rows:
            raise PlatformError(ErrorCode.NOT_FOUND, "Run not found", status_code=404)
        events = [event_adapter.validate_python(row.payload) for row in rows if row.payload]
        return events, RunStatus(rows[0].status)

    async def put_checkpoint(self, run_id: UUID, state: dict[str, Any]) -> None:
        async with self.database.session() as session, session.begin():
            row = await session.get(CheckpointRow, str(run_id))
            if row:
                row.state = state
                row.updated_at = utc_now()
            else:
                session.add(CheckpointRow(run_id=str(run_id), state=state))

    async def get_checkpoint(self, run_id: UUID) -> dict[str, Any] | None:
        async with self.database.session() as session:
            row = await session.get(CheckpointRow, str(run_id))
            return row.state if row else None

    async def create_approval(self, approval: ApprovalRequest) -> ApprovalRequest:
        async with self.database.session() as session, session.begin():
            session.add(
                ApprovalRequestRow(
                    approval_id=str(approval.approval_id),
                    run_id=str(approval.run_id),
                    tenant_id=approval.tenant_id,
                    risk=approval.risk.value,
                    action=approval.action,
                    status=approval.status,
                    created_at=approval.created_at,
                )
            )
        return approval

    async def list_approvals(self, tenant_id: str) -> list[ApprovalRequest]:
        async with self.database.session() as session:
            rows = list(
                (
                    await session.scalars(
                        select(ApprovalRequestRow)
                        .where(ApprovalRequestRow.tenant_id == tenant_id)
                        .order_by(ApprovalRequestRow.created_at.desc())
                    )
                ).all()
            )
        return [
            ApprovalRequest(
                approval_id=UUID(row.approval_id),
                run_id=UUID(row.run_id),
                tenant_id=row.tenant_id,
                risk=row.risk,
                action=row.action,
                status=row.status,
                created_at=row.created_at,
            )
            for row in rows
        ]

    async def decide_approval(
        self,
        approval_id: UUID,
        principal: Principal,
        decision: ApprovalDecision,
    ) -> ApprovalRequest:
        if not principal.roles.intersection({"approver", "platform_admin"}):
            raise PlatformError(ErrorCode.POLICY_DENIED, "Approver role required", status_code=403)
        async with self.database.session() as session, session.begin():
            row = await session.scalar(
                select(ApprovalRequestRow)
                .where(
                    ApprovalRequestRow.approval_id == str(approval_id),
                    ApprovalRequestRow.tenant_id == principal.tenant_id,
                )
                .with_for_update()
            )
            if row is None:
                raise PlatformError(ErrorCode.NOT_FOUND, "Approval not found", status_code=404)
            existing = await session.scalar(
                select(ApprovalDecisionRow).where(
                    ApprovalDecisionRow.approval_id == str(approval_id)
                )
            )
            if existing or row.status != "pending":
                raise PlatformError(
                    ErrorCode.CONCURRENCY_CONFLICT,
                    "Approval decision already recorded",
                    status_code=409,
                )
            row.status = "approved" if decision.approve else "rejected"
            session.add(
                ApprovalDecisionRow(
                    approval_id=str(approval_id),
                    principal_id=principal.id,
                    approved=decision.approve,
                    reason=decision.reason,
                )
            )
        return ApprovalRequest(
            approval_id=UUID(row.approval_id),
            run_id=UUID(row.run_id),
            tenant_id=row.tenant_id,
            risk=row.risk,
            action=row.action,
            status=row.status,
            created_at=row.created_at,
        )

    async def audit(
        self,
        principal: Principal,
        event_name: str,
        payload: dict[str, Any],
        run_id: UUID | None = None,
    ) -> str:
        audit_id = str(uuid4())
        async with self.database.session() as session, session.begin():
            session.add(
                AuditEventRow(
                    id=audit_id,
                    tenant_id=principal.tenant_id,
                    principal_id=principal.id,
                    run_id=str(run_id) if run_id else None,
                    event_name=event_name,
                    payload=payload,
                )
            )
        return audit_id

    async def publish_definition(
        self, definition: Definition, tenant_id: str
    ) -> tuple[Definition, str, bool]:
        row_type = cast(
            Any,
            AgentDefinitionRow
            if isinstance(definition, AgentDefinition)
            else WorkflowDefinitionRow,
        )
        digest = content_hash(definition)
        async with self.database.session() as session, session.begin():
            row = await session.scalar(
                select(row_type).where(
                    row_type.tenant_id == tenant_id,
                    row_type.name == definition.metadata.name,
                    row_type.version == definition.metadata.version,
                )
            )
            if row:
                if row.content_hash != digest:
                    raise PlatformError(
                        ErrorCode.CONCURRENCY_CONFLICT,
                        "Name and version already exist with different content",
                        status_code=409,
                    )
                return definition, digest, False
            session.add(
                row_type(
                    tenant_id=tenant_id,
                    name=definition.metadata.name,
                    version=definition.metadata.version,
                    content_hash=digest,
                    content=definition.model_dump(mode="json", by_alias=True),
                )
            )
        return definition, digest, True

    async def list_definitions(self, kind: str, tenant_id: str) -> list[dict[str, Any]]:
        row_type = cast(Any, AgentDefinitionRow if kind == "Agent" else WorkflowDefinitionRow)
        async with self.database.session() as session:
            rows = list(
                (
                    await session.scalars(
                        select(row_type)
                        .where(row_type.tenant_id == tenant_id, row_type.deleted_at.is_(None))
                        .order_by(row_type.name, row_type.version)
                    )
                ).all()
            )
        return [row.content | {"content_hash": row.content_hash} for row in rows]

    async def get_definition(
        self, kind: str, name: str, version: str, tenant_id: str
    ) -> dict[str, Any]:
        row_type = cast(Any, AgentDefinitionRow if kind == "Agent" else WorkflowDefinitionRow)
        async with self.database.session() as session:
            row = await session.scalar(
                select(row_type).where(
                    row_type.tenant_id == tenant_id,
                    row_type.name == name,
                    row_type.version == version,
                    row_type.deleted_at.is_(None),
                )
            )
        if row is None:
            code = ErrorCode.AGENT_NOT_FOUND if kind == "Agent" else ErrorCode.WORKFLOW_NOT_FOUND
            raise PlatformError(code, f"{kind} definition not found", status_code=404)
        return cast(dict[str, Any], row.content | {"content_hash": row.content_hash})

    @staticmethod
    def _run_from_row(row: RunRow) -> RunRecord:
        return RunRecord(
            run_id=UUID(row.run_id),
            tenant_id=row.tenant_id,
            workflow=row.workflow,
            version=row.workflow_version,
            framework=Framework(row.framework),
            status=RunStatus(row.status),
            input=IncidentInput.model_validate(row.input),
            result=IncidentReport.model_validate(row.result) if row.result else None,
            trace_id=row.trace_id,
            correlation_id=row.correlation_id,
            idempotency_key=row.idempotency_key,
            budget=RunBudget.model_validate(row.budget),
            created_at=row.created_at,
            updated_at=row.updated_at,
            version_number=row.version_number,
        )
