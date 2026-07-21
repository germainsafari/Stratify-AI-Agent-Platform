from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from agent_platform.domain.errors import PlatformError


async def platform_error_handler(request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, PlatformError):
        raise error
    exc = error
    return JSONResponse(
        status_code=exc.status_code,
        media_type="application/problem+json",
        content={
            "type": f"https://errors.agent-platform.local/{exc.code.value}",
            "title": exc.code.value.replace("_", " ").title(),
            "status": exc.status_code,
            "detail": exc.message,
            "instance": str(request.url.path),
            "code": exc.code.value,
            **exc.safe_details,
        },
    )
