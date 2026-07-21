from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from agent_platform.domain.models import ExecutionContext


class DeterministicFakeModel:
    """Programmable, recorded model used by local flows and tests."""

    def __init__(
        self,
        responses: list[dict[str, Any]] | None = None,
        *,
        latency_ms: int = 0,
        transient_failures: int = 0,
    ) -> None:
        self.responses = responses or [{"content": "deterministic response"}]
        self.latency_ms = latency_ms
        self.transient_failures = transient_failures
        self.calls: list[dict[str, Any]] = []

    async def complete(self, request: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        self.calls.append({"request": request, "trace_id": context.correlation.trace_id})
        if self.latency_ms:
            await asyncio.sleep(self.latency_ms / 1000)
        if self.transient_failures:
            self.transient_failures -= 1
            raise TimeoutError("injected transient model timeout")
        response = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)].copy()
        response.setdefault("usage", {"input_tokens": 10, "output_tokens": 10})
        return response

    async def stream(
        self, request: dict[str, Any], context: ExecutionContext
    ) -> AsyncIterator[dict[str, Any]]:
        response = await self.complete(request, context)
        content = str(response.get("content", ""))
        for token in content.split():
            yield {"type": "token", "text": token + " "}
        yield {"type": "usage", "usage": response["usage"]}
