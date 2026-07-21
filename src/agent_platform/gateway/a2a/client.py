from __future__ import annotations

from typing import Any

import httpx

from agent_platform.domain.errors import ErrorCode, PlatformError


class A2AClient:
    def __init__(self, endpoint: str, token: str, *, timeout: float = 30) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.token = token
        self.timeout = timeout

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def discover(self) -> dict[str, Any]:
        return await self._request("GET", "/.well-known/agent-card.json")

    async def create_task(
        self, payload: dict[str, Any], *, idempotency_key: str, correlation_id: str
    ) -> dict[str, Any]:
        headers = self.headers | {
            "Idempotency-Key": idempotency_key,
            "X-Correlation-ID": correlation_id,
        }
        return await self._request("POST", "/tasks", json=payload, headers=headers)

    async def get_task(self, task_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/tasks/{task_id}", headers=self.headers)

    async def cancel_task(self, task_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/tasks/{task_id}/cancel", headers=self.headers)

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.request(method, f"{self.endpoint}{path}", **kwargs)
            response.raise_for_status()
            return self._object(response)
        except httpx.HTTPError as exc:
            raise PlatformError(
                ErrorCode.A2A_AGENT_UNAVAILABLE, "Remote review agent unavailable", status_code=503
            ) from exc

    @staticmethod
    def _object(response: httpx.Response) -> dict[str, Any]:
        payload = response.json()
        if not isinstance(payload, dict):
            raise PlatformError(ErrorCode.A2A_AGENT_UNAVAILABLE, "Invalid A2A response")
        return payload
