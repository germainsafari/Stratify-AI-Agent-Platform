from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import FastAPI, Header, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import ValidationError

from agent_platform.adapters.cache.redis_queue import RedisLeaseQueue
from agent_platform.adapters.langgraph.workflow_adapter import LangGraphIncidentAdapter
from agent_platform.adapters.persistence.database import Database
from agent_platform.adapters.persistence.repositories import PlatformRepository
from agent_platform.adapters.strands.workflow_adapter import StrandsIncidentAdapter
from agent_platform.api.auth import issue_token
from agent_platform.api.dependencies import (
    GatewayDep,
    PrincipalDep,
    RepositoryDep,
    RunServiceDep,
    require_scope,
)
from agent_platform.api.errors import platform_error_handler
from agent_platform.config.loader import content_hash, validate_directory
from agent_platform.config.models import AgentDefinition, WorkflowDefinition
from agent_platform.config.settings import Settings, get_settings
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import (
    ApprovalDecision,
    Framework,
    RunCreate,
    RunResponse,
    RunStatus,
)
from agent_platform.evaluation.runner import EvaluationRunner
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.governance.policy_engine import PolicyEngine
from agent_platform.observability.logging import configure_logging
from agent_platform.observability.metrics import EVALUATION_PASS_RATE, REQUEST_DURATION, REQUESTS
from agent_platform.observability.telemetry import configure_telemetry
from agent_platform.orchestration.incident import IncidentLogic
from agent_platform.services.run_service import RunService


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    source_root = Path(__file__).resolve().parents[3]
    project_root = next(
        (candidate for candidate in (Path.cwd(), source_root) if (candidate / "configs").is_dir()),
        source_root,
    )
    configure_logging(settings.environment)
    configure_telemetry(settings.environment, settings.otel_endpoint)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(
            settings.database_url,
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
        )
        await database.initialize()
        repository = PlatformRepository(database)
        policy = PolicyEngine()
        gateway = MCPGateway(policy, max_response_bytes=settings.max_tool_response_bytes)
        logic = IncidentLogic(gateway, policy)
        queue = RedisLeaseQueue(settings.redis_url)

        def review_token(principal: Any) -> str:
            return issue_token(
                settings,
                user="platform-api",
                tenant=principal.tenant_id,
                roles={"service"},
                scopes={"a2a:review"},
                audience=settings.a2a_jwt_audience,
                issuer=settings.a2a_jwt_issuer,
                expires_minutes=5,
            )

        app.state.settings = settings
        app.state.database = database
        app.state.repository = repository
        app.state.gateway = gateway
        app.state.run_service = RunService(
            repository,
            LangGraphIncidentAdapter(logic),
            StrandsIncidentAdapter(
                logic,
                review_agent_url=settings.review_agent_url,
                token_factory=review_token if settings.review_agent_url else None,
            ),
            queue,
        )
        app.state.evaluation_runner = EvaluationRunner(app.state.run_service.adapters)
        app.state.evaluations = {}
        if settings.environment in {"local", "test"}:
            config_root = project_root / "configs"
            for _, definition, _ in validate_directory(config_root):
                await repository.publish_definition(definition, "demo")
        yield
        await queue.close()
        await database.close()

    app = FastAPI(
        title="Enterprise Agent Platform",
        version="0.1.0",
        description="Governed, evidence-first multi-framework incident response platform.",
        lifespan=lifespan,
    )
    app.add_exception_handler(PlatformError, platform_error_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Correlation-ID",
            "traceparent",
            "tracestate",
        ],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any) -> Response:
        started = perf_counter()
        correlation_id = request.headers.get("X-Correlation-ID", "")
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
        response: Response = await call_next(request)
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        REQUESTS.labels(request.method, route_path, str(response.status_code)).inc()
        REQUEST_DURATION.labels(route_path).observe(perf_counter() - started)
        if correlation_id:
            response.headers["X-Correlation-ID"] = correlation_id
        return response

    router_prefix = "/api/v1"

    @app.get(f"{router_prefix}/health/live", tags=["health"])
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(f"{router_prefix}/health/ready", tags=["health"])
    async def ready(request: Request) -> dict[str, str]:
        if not hasattr(request.app.state, "repository"):
            raise PlatformError(
                ErrorCode.CONCURRENCY_CONFLICT, "Application is starting", status_code=503
            )
        return {"status": "ready"}

    @app.get(f"{router_prefix}/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post(f"{router_prefix}/dev/token", tags=["development"])
    async def dev_token(request: Request, payload: dict[str, Any]) -> dict[str, str]:
        if settings.environment not in {"local", "test"}:
            raise PlatformError(
                ErrorCode.POLICY_DENIED, "Development token endpoint disabled", status_code=404
            )
        return {
            "token": issue_token(
                request.app.state.settings,
                user=str(payload.get("user", "alice")),
                tenant=str(payload.get("tenant", "demo")),
                roles=set(payload.get("roles", ["operator", "approver"])),
            )
        }

    @app.post(f"{router_prefix}/agents/validate", tags=["definitions"])
    async def validate_agent(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            definition = AgentDefinition.model_validate(payload)
        except ValidationError as exc:
            raise PlatformError(
                ErrorCode.CONFIG_INVALID,
                "Agent definition invalid",
                safe_details={"errors": exc.errors(include_url=False)},
            ) from exc
        return {"valid": True, "content_hash": content_hash(definition)}

    @app.post(f"{router_prefix}/agents", tags=["definitions"])
    async def publish_agent(
        payload: dict[str, Any], principal: PrincipalDep, repository: RepositoryDep
    ) -> dict[str, Any]:
        require_scope(principal, "agent:publish")
        definition = AgentDefinition.model_validate(payload)
        _, digest, created = await repository.publish_definition(definition, principal.tenant_id)
        return {"created": created, "content_hash": digest, "definition": definition}

    @app.get(f"{router_prefix}/agents", tags=["definitions"])
    async def list_agents(
        principal: PrincipalDep, repository: RepositoryDep
    ) -> list[dict[str, Any]]:
        return await repository.list_definitions("Agent", principal.tenant_id)

    @app.get(f"{router_prefix}/agents/{{name}}/versions/{{version}}", tags=["definitions"])
    async def get_agent_version(
        name: str, version: str, principal: PrincipalDep, repository: RepositoryDep
    ) -> dict[str, Any]:
        return await repository.get_definition("Agent", name, version, principal.tenant_id)

    @app.post(f"{router_prefix}/workflows/validate", tags=["definitions"])
    async def validate_workflow(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            definition = WorkflowDefinition.model_validate(payload)
        except ValidationError as exc:
            raise PlatformError(
                ErrorCode.CONFIG_INVALID,
                "Workflow definition invalid",
                safe_details={"errors": exc.errors(include_url=False)},
            ) from exc
        return {"valid": True, "content_hash": content_hash(definition)}

    @app.post(f"{router_prefix}/workflows", tags=["definitions"])
    async def publish_workflow(
        payload: dict[str, Any], principal: PrincipalDep, repository: RepositoryDep
    ) -> dict[str, Any]:
        require_scope(principal, "agent:publish")
        definition = WorkflowDefinition.model_validate(payload)
        _, digest, created = await repository.publish_definition(definition, principal.tenant_id)
        return {"created": created, "content_hash": digest, "definition": definition}

    @app.get(f"{router_prefix}/workflows", tags=["definitions"])
    async def list_workflows(
        principal: PrincipalDep, repository: RepositoryDep
    ) -> list[dict[str, Any]]:
        return await repository.list_definitions("Workflow", principal.tenant_id)

    @app.get(f"{router_prefix}/workflows/{{name}}/versions/{{version}}", tags=["definitions"])
    async def get_workflow_version(
        name: str, version: str, principal: PrincipalDep, repository: RepositoryDep
    ) -> dict[str, Any]:
        return await repository.get_definition("Workflow", name, version, principal.tenant_id)

    @app.post(f"{router_prefix}/runs", tags=["runs"], response_model=RunResponse)
    async def create_run(
        payload: RunCreate,
        principal: PrincipalDep,
        service: RunServiceDep,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> RunResponse:
        if idempotency_key:
            payload = payload.model_copy(update={"idempotency_key": idempotency_key})
        run = await service.start(payload, principal)
        base = f"{router_prefix}/runs/{run.run_id}"
        return RunResponse(
            run_id=run.run_id,
            status=run.status,
            trace_id=run.trace_id,
            created_at=run.created_at,
            links={"self": base, "events": f"{base}/events", "stream": f"{base}/stream"},
        )

    @app.get(f"{router_prefix}/runs/{{run_id}}", tags=["runs"])
    async def get_run(run_id: UUID, principal: PrincipalDep, repository: RepositoryDep) -> Any:
        return await repository.get_run(run_id, principal.tenant_id)

    @app.get(f"{router_prefix}/runs/{{run_id}}/events", tags=["runs"])
    async def get_events(run_id: UUID, principal: PrincipalDep, repository: RepositoryDep) -> Any:
        return await repository.list_events(run_id, principal.tenant_id)

    @app.get(f"{router_prefix}/runs/{{run_id}}/stream", tags=["runs"])
    async def stream_events(
        run_id: UUID, principal: PrincipalDep, repository: RepositoryDep
    ) -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            delivered = 0
            for _ in range(300):
                events, status = await repository.list_events_with_status(
                    run_id, principal.tenant_id
                )
                for event in events[delivered:]:
                    yield f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"
                delivered = len(events)
                if status in {
                    RunStatus.SUCCEEDED,
                    RunStatus.FAILED,
                    RunStatus.CANCELLED,
                    RunStatus.REJECTED,
                    RunStatus.TIMED_OUT,
                    RunStatus.DEAD_LETTERED,
                    RunStatus.WAITING_FOR_APPROVAL,
                }:
                    break
                await asyncio.sleep(0.2)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post(f"{router_prefix}/runs/{{run_id}}/cancel", tags=["runs"])
    async def cancel_run(run_id: UUID, principal: PrincipalDep, service: RunServiceDep) -> Any:
        return await service.cancel(run_id, principal)

    @app.post(f"{router_prefix}/runs/{{run_id}}/resume", tags=["runs"])
    async def resume_run(
        run_id: UUID,
        decision: ApprovalDecision,
        principal: PrincipalDep,
        service: RunServiceDep,
        repository: RepositoryDep,
    ) -> Any:
        approvals = await repository.list_approvals(principal.tenant_id)
        approval = next(
            (item for item in approvals if item.run_id == run_id and item.status == "pending"), None
        )
        if not approval:
            raise PlatformError(ErrorCode.NOT_FOUND, "Pending approval not found", status_code=404)
        return await service.decide(approval.approval_id, decision, principal)

    @app.get(f"{router_prefix}/approvals", tags=["approvals"])
    async def list_approvals(principal: PrincipalDep, repository: RepositoryDep) -> Any:
        return await repository.list_approvals(principal.tenant_id)

    @app.post(f"{router_prefix}/approvals/{{approval_id}}/decision", tags=["approvals"])
    async def decide_approval(
        approval_id: UUID,
        decision: ApprovalDecision,
        principal: PrincipalDep,
        service: RunServiceDep,
    ) -> Any:
        return await service.decide(approval_id, decision, principal)

    @app.get(f"{router_prefix}/tools", tags=["tools"])
    async def list_tools(principal: PrincipalDep, gateway: GatewayDep) -> Any:
        del principal
        return gateway.descriptors()

    @app.post(f"{router_prefix}/evaluations", tags=["evaluations"])
    async def create_evaluation(
        request: Request,
        principal: PrincipalDep,
        payload: dict[str, Any],
    ) -> Any:
        require_scope(principal, "evaluation:run")
        framework = Framework(str(payload.get("framework", "langgraph")))
        dataset = project_root / "evals" / "datasets" / "incident-response.jsonl"
        summary = await request.app.state.evaluation_runner.run(dataset, framework)
        request.app.state.evaluations[summary["evaluation_id"]] = summary
        EVALUATION_PASS_RATE.set(summary["pass_rate"])
        return summary

    @app.get(f"{router_prefix}/evaluations/{{evaluation_id}}", tags=["evaluations"])
    async def get_evaluation(evaluation_id: str, request: Request, principal: PrincipalDep) -> Any:
        del principal
        summary = request.app.state.evaluations.get(evaluation_id)
        if summary is None:
            raise PlatformError(ErrorCode.NOT_FOUND, "Evaluation not found", status_code=404)
        return summary

    ui_dist = project_root / "ui" / "dist"
    if ui_dist.exists():
        app.mount("/assets", StaticFiles(directory=ui_dist / "assets"), name="ui-assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def ui(path: str) -> Response:
            candidate = ui_dist / path
            if path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(ui_dist / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        async def root() -> JSONResponse:
            return JSONResponse(
                {
                    "name": "Enterprise Agent Platform",
                    "docs": "/docs",
                    "health": f"{router_prefix}/health/ready",
                }
            )

    FastAPIInstrumentor.instrument_app(app)
    return app


app = create_app()
