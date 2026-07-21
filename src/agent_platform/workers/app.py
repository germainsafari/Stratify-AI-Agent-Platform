from __future__ import annotations

import asyncio
import os
import signal
import socket
from uuid import UUID

import structlog

from agent_platform.adapters.cache.redis_queue import RedisLeaseQueue
from agent_platform.adapters.langgraph.workflow_adapter import LangGraphIncidentAdapter
from agent_platform.adapters.persistence.database import Database
from agent_platform.adapters.persistence.repositories import PlatformRepository
from agent_platform.adapters.strands.workflow_adapter import StrandsIncidentAdapter
from agent_platform.api.auth import issue_token
from agent_platform.config.settings import get_settings
from agent_platform.domain.models import Principal, RunStatus
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.governance.policy_engine import PolicyEngine
from agent_platform.observability.logging import configure_logging
from agent_platform.orchestration.incident import IncidentLogic
from agent_platform.services.run_service import RunService


async def serve() -> None:
    settings = get_settings()
    configure_logging(settings.environment)
    logger = structlog.get_logger()
    queue = RedisLeaseQueue(settings.redis_url)
    database = Database(
        settings.database_url,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
    )
    await database.initialize()
    repository = PlatformRepository(database)
    policy = PolicyEngine()
    logic = IncidentLogic(MCPGateway(policy), policy)

    def review_token(principal: Principal) -> str:
        return issue_token(
            settings,
            user="platform-worker",
            tenant=principal.tenant_id,
            roles={"service"},
            scopes={"a2a:review"},
            audience=settings.a2a_jwt_audience,
            issuer=settings.a2a_jwt_issuer,
            expires_minutes=5,
        )

    service = RunService(
        repository,
        LangGraphIncidentAdapter(logic),
        StrandsIncidentAdapter(
            logic,
            review_agent_url=settings.review_agent_url,
            token_factory=review_token if settings.review_agent_url else None,
        ),
        queue,
    )
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for event in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(event, stopped.set)
        except NotImplementedError:
            continue
    logger.info("worker.started", worker_id=worker_id)
    try:
        while not stopped.is_set():
            claimed = await queue.claim(worker_id)
            if not claimed:
                await asyncio.sleep(0.1)
                continue
            job_id, payload = claimed
            run_id = UUID(payload["run_id"])
            principal = Principal.model_validate(payload["principal"])
            try:
                logger.info("worker.job.received", job_id=job_id, run_id=payload.get("run_id"))
                await service.execute_existing(run_id, principal)
                await queue.ack(job_id)
            except Exception:
                logger.exception("worker.job.failed", job_id=job_id)
                dead_lettered = await queue.fail(job_id)
                await repository.update_run(
                    run_id,
                    principal.tenant_id,
                    RunStatus.DEAD_LETTERED if dead_lettered else RunStatus.RETRYING,
                )
    finally:
        await queue.close()
        await database.close()
        logger.info("worker.stopped", worker_id=worker_id)


if __name__ == "__main__":
    asyncio.run(serve())
