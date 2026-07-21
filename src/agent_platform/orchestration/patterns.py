from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal

from agent_platform.domain.errors import ErrorCode, PlatformError

AsyncNode = Callable[[Any], Awaitable[Any]]


@dataclass
class BudgetCounter:
    max_steps: int
    max_tool_calls: int
    steps: int = 0
    tool_calls: int = 0

    def step(self) -> None:
        self.steps += 1
        if self.steps > self.max_steps:
            raise PlatformError(ErrorCode.BUDGET_EXCEEDED, "Workflow step budget exceeded")

    def tool_call(self) -> None:
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise PlatformError(ErrorCode.BUDGET_EXCEEDED, "Tool call budget exceeded")


async def sequential(value: Any, nodes: Iterable[AsyncNode], budget: BudgetCounter) -> Any:
    result = value
    for node in nodes:
        budget.step()
        result = await node(result)
    return result


async def parallel(
    value: Any,
    nodes: dict[str, AsyncNode],
    budget: BudgetCounter,
    *,
    join: Literal["all", "all_successful", "first_success", "quorum"] = "all",
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    failures: dict[str, BaseException] = {}

    async def execute(name: str, node: AsyncNode) -> None:
        budget.step()
        try:
            results[name] = await node(value)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            failures[name] = exc

    async with asyncio.TaskGroup() as group:
        for name, node in nodes.items():
            group.create_task(execute(name, node))
    if join == "all" and failures:
        first = next(iter(failures.values()))
        raise RuntimeError("parallel branch failed") from first
    if join == "first_success" and results:
        name = next(iter(results))
        return {name: results[name]}
    if join == "quorum" and len(results) < (len(nodes) // 2 + 1):
        raise RuntimeError("parallel quorum was not reached")
    return results


async def bounded_react(
    initial: Any,
    reason: AsyncNode,
    act: AsyncNode,
    is_final: Callable[[Any], bool],
    budget: BudgetCounter,
) -> Any:
    current = initial
    seen_actions: set[str] = set()
    while not is_final(current):
        budget.step()
        proposed = await reason(current)
        fingerprint = repr(proposed)
        if fingerprint in seen_actions:
            raise PlatformError(ErrorCode.BUDGET_EXCEEDED, "Repeated action detected")
        seen_actions.add(fingerprint)
        budget.tool_call()
        current = await act(proposed)
    return current


async def hierarchical(
    value: Any,
    manager: Callable[[Any], Awaitable[list[AsyncNode]]],
    budget: BudgetCounter,
) -> list[Any]:
    budget.step()
    workers = await manager(value)
    output = await parallel(value, {f"worker-{i}": node for i, node in enumerate(workers)}, budget)
    return list(output.values())
