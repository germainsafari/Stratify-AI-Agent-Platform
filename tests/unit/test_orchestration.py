from __future__ import annotations

import asyncio

import pytest

from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.orchestration.patterns import (
    BudgetCounter,
    bounded_react,
    hierarchical,
    parallel,
    sequential,
)


@pytest.mark.asyncio
async def test_sequential_pipeline_passes_typed_output() -> None:
    async def add_one(value: int) -> int:
        return value + 1

    result = await sequential(1, [add_one, add_one], BudgetCounter(3, 0))
    assert result == 3


@pytest.mark.asyncio
async def test_parallel_runs_all_branches() -> None:
    started = asyncio.Event()

    async def branch(value: int) -> int:
        started.set()
        await asyncio.sleep(0)
        return value + 1

    result = await parallel(1, {"a": branch, "b": branch}, BudgetCounter(3, 0))
    assert started.is_set()
    assert result == {"a": 2, "b": 2}


@pytest.mark.asyncio
async def test_parallel_first_success_and_quorum_failure() -> None:
    async def good(value: int) -> int:
        return value

    async def bad(value: int) -> int:
        raise ValueError(value)

    result = await parallel(
        3, {"bad": bad, "good": good}, BudgetCounter(3, 0), join="first_success"
    )
    assert result == {"good": 3}
    with pytest.raises(RuntimeError, match="quorum"):
        await parallel(
            3, {"bad": bad, "bad2": bad, "good": good}, BudgetCounter(4, 0), join="quorum"
        )


@pytest.mark.asyncio
async def test_bounded_react_detects_repeated_action() -> None:
    async def same(value: object) -> str:
        return "same"

    with pytest.raises(PlatformError) as error:
        await bounded_react(None, same, same, lambda value: False, BudgetCounter(5, 5))
    assert error.value.code is ErrorCode.BUDGET_EXCEEDED


@pytest.mark.asyncio
async def test_hierarchical_manager_dispatches_workers() -> None:
    async def manager(value: int):
        async def worker(item: int) -> int:
            return item * 2

        return [worker, worker]

    assert await hierarchical(4, manager, BudgetCounter(4, 0)) == [8, 8]


def test_budget_counter_enforces_step_and_tool_limits() -> None:
    budget = BudgetCounter(1, 1)
    budget.step()
    budget.tool_call()
    with pytest.raises(PlatformError):
        budget.step()
    with pytest.raises(PlatformError):
        budget.tool_call()
