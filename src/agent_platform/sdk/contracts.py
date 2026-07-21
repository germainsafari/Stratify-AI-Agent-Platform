from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Protocol
from uuid import UUID

from agent_platform.domain.models import (
    AgentEvent,
    ExecutionContext,
    IncidentReport,
    RunRecord,
    ToolDescriptor,
    ToolResult,
)


class Agent(Protocol):
    @property
    def metadata(self) -> dict[str, str]: ...

    async def invoke(
        self, request: dict[str, Any], context: ExecutionContext
    ) -> dict[str, Any]: ...

    def stream(
        self, request: dict[str, Any], context: ExecutionContext
    ) -> AsyncIterator[AgentEvent]: ...


class Workflow(Protocol):
    async def start(self, run: RunRecord, context: ExecutionContext) -> RunRecord: ...

    async def resume(
        self, run_id: UUID, approved: bool, context: ExecutionContext
    ) -> IncidentReport: ...

    async def cancel(self, run_id: UUID, context: ExecutionContext) -> None: ...


class Tool(Protocol):
    @property
    def descriptor(self) -> ToolDescriptor: ...

    async def execute(self, arguments: dict[str, Any], context: ExecutionContext) -> ToolResult: ...


class ChatModel(Protocol):
    async def complete(
        self, request: dict[str, Any], context: ExecutionContext
    ) -> dict[str, Any]: ...

    def stream(
        self, request: dict[str, Any], context: ExecutionContext
    ) -> AsyncIterator[dict[str, Any]]: ...
