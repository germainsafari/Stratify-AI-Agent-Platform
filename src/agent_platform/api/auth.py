from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt
from jwt import PyJWKClient

from agent_platform.config.settings import Settings
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import Principal

DEFAULT_SCOPES = {
    "agent:read",
    "agent:publish",
    "workflow:run",
    "run:cancel",
    "approval:decide",
    "tool:invoke:read",
    "evaluation:run",
}


def issue_token(
    settings: Settings,
    *,
    user: str,
    tenant: str,
    roles: set[str],
    scopes: set[str] | None = None,
    audience: str | None = None,
    issuer: str | None = None,
    expires_minutes: int = 60,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user,
        "tenant": tenant,
        "roles": sorted(roles),
        "scope": " ".join(sorted(scopes or DEFAULT_SCOPES)),
        "iss": issuer or settings.jwt_issuer,
        "aud": audience or settings.jwt_audience,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(settings: Settings, token: str) -> Principal:
    try:
        if settings.jwt_jwks_url:
            signing_key = _jwks_client(settings.jwt_jwks_url).get_signing_key_from_jwt(token).key
        elif settings.jwt_algorithm == "HS256":
            signing_key = settings.jwt_secret
        else:
            raise PlatformError(
                ErrorCode.CONFIG_INVALID,
                "A JWKS URL is required for asymmetric JWT validation",
                status_code=500,
            )
        payload: dict[str, Any] = jwt.decode(
            token,
            signing_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["exp", "iat", "sub", "tenant"]},
        )
    except jwt.PyJWTError as exc:
        raise PlatformError(
            ErrorCode.POLICY_DENIED, "Invalid access token", status_code=401
        ) from exc
    return Principal(
        id=str(payload["sub"]),
        tenant_id=str(payload["tenant"]),
        roles=set(payload.get("roles", [])),
        scopes=set(str(payload.get("scope", "")).split()),
    )


@lru_cache(maxsize=8)
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True)
