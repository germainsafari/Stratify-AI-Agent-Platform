from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Header, Request

from agent_platform.adapters.persistence.repositories import PlatformRepository
from agent_platform.api.auth import DEFAULT_SCOPES, decode_token
from agent_platform.config.settings import Settings
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import Principal
from agent_platform.gateway.mcp.gateway import MCPGateway
from agent_platform.services.run_service import RunService


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_repository(request: Request) -> PlatformRepository:
    return cast(PlatformRepository, request.app.state.repository)


def get_run_service(request: Request) -> RunService:
    return cast(RunService, request.app.state.run_service)


def get_gateway(request: Request) -> MCPGateway:
    return cast(MCPGateway, request.app.state.gateway)


def get_principal(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> Principal:
    settings: Settings = request.app.state.settings
    if authorization and authorization.startswith("Bearer "):
        return decode_token(settings, authorization.removeprefix("Bearer ").strip())
    if settings.environment in {"local", "test"}:
        return Principal(
            id="local-operator",
            tenant_id="demo",
            roles={"operator", "approver", "agent_developer", "viewer"},
            scopes=DEFAULT_SCOPES,
        )
    raise PlatformError(ErrorCode.POLICY_DENIED, "Bearer token required", status_code=401)


PrincipalDep = Annotated[Principal, Depends(get_principal)]
RepositoryDep = Annotated[PlatformRepository, Depends(get_repository)]
RunServiceDep = Annotated[RunService, Depends(get_run_service)]
GatewayDep = Annotated[MCPGateway, Depends(get_gateway)]


def require_scope(principal: Principal, scope: str) -> None:
    if scope not in principal.scopes and "platform_admin" not in principal.roles:
        raise PlatformError(ErrorCode.POLICY_DENIED, f"{scope} scope required", status_code=403)
