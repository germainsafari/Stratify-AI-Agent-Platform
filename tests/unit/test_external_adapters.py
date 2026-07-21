from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import respx
from botocore.exceptions import ClientError

from agent_platform.adapters.cache.redis_queue import RedisLeaseQueue
from agent_platform.adapters.models.bedrock import BedrockChatModel
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import ExecutionContext, Principal
from agent_platform.gateway.a2a.client import A2AClient


def execution_context() -> ExecutionContext:
    return ExecutionContext(principal=Principal(id="agent", tenant_id="demo"))


@pytest.mark.asyncio
@respx.mock
async def test_a2a_client_discovery_task_lifecycle_and_invalid_response() -> None:
    endpoint = "https://review.example"
    respx.get(f"{endpoint}/.well-known/agent-card.json").mock(
        return_value=httpx.Response(200, json={"name": "review"})
    )
    respx.post(f"{endpoint}/tasks").mock(
        return_value=httpx.Response(200, json={"task_id": "task-1", "status": "completed"})
    )
    respx.get(f"{endpoint}/tasks/task-1").mock(
        return_value=httpx.Response(200, json={"task_id": "task-1"})
    )
    respx.post(f"{endpoint}/tasks/task-1/cancel").mock(
        return_value=httpx.Response(200, json={"status": "cancelled"})
    )
    client = A2AClient(endpoint + "/", "signed-token")
    assert client.headers["Authorization"] == "Bearer signed-token"
    assert (await client.discover())["name"] == "review"
    assert (await client.create_task({}, idempotency_key="idem", correlation_id="corr"))[
        "status"
    ] == "completed"
    assert (await client.get_task("task-1"))["task_id"] == "task-1"
    assert (await client.cancel_task("task-1"))["status"] == "cancelled"

    with pytest.raises(PlatformError) as invalid:
        A2AClient._object(httpx.Response(200, json=["not", "an", "object"]))
    assert invalid.value.code is ErrorCode.A2A_AGENT_UNAVAILABLE


@pytest.mark.asyncio
@respx.mock
async def test_a2a_create_task_normalizes_transport_failure() -> None:
    respx.post("https://review.example/tasks").mock(side_effect=httpx.ConnectError("offline"))
    with pytest.raises(PlatformError) as error:
        await A2AClient("https://review.example", "token").create_task(
            {}, idempotency_key="idem", correlation_id="corr"
        )
    assert error.value.code is ErrorCode.A2A_AGENT_UNAVAILABLE


def fake_redis(**overrides: Any) -> Mock:
    redis = Mock()
    defaults: dict[str, Any] = {
        "hsetnx": 1,
        "lpush": 1,
        "brpoplpush": None,
        "set": True,
        "lrem": 1,
        "hget": None,
        "hincrby": 1,
        "get": None,
        "expire": True,
        "delete": 1,
        "hdel": 1,
        "llen": 0,
        "aclose": None,
    }
    defaults.update(overrides)
    for name, result in defaults.items():
        setattr(
            redis,
            name,
            AsyncMock(side_effect=result)
            if isinstance(result, list)
            else AsyncMock(return_value=result),
        )
    return redis


@pytest.mark.asyncio
async def test_redis_queue_enqueue_claim_heartbeat_ack_fail_and_depths() -> None:
    queue = RedisLeaseQueue("redis://localhost:6379/15", name="test")
    queue.redis = fake_redis(hget=json.dumps({"run_id": "r1"}), get="worker-1")  # type: ignore[assignment]
    assert await queue.enqueue({"run_id": "r1"}, job_id="job-1") == "job-1"

    queue.redis.brpoplpush = AsyncMock(return_value="job-1")
    claimed = await queue.claim("worker-1")
    assert claimed == ("job-1", {"run_id": "r1"})
    assert await queue.heartbeat("job-1", "worker-1") is True
    await queue.ack("job-1")

    queue.redis.hget = AsyncMock(return_value="2")
    assert await queue.fail("job-1", max_attempts=3) is False
    queue.redis.hget = AsyncMock(return_value="3")
    assert await queue.fail("job-1", max_attempts=3) is True
    queue.redis.llen = AsyncMock(side_effect=[2, 1, 4])
    assert await queue.depths() == {"ready": 2, "processing": 1, "dead": 4}
    await queue.close()


@pytest.mark.asyncio
async def test_redis_queue_handles_empty_busy_missing_and_wrong_lease() -> None:
    queue = RedisLeaseQueue("redis://localhost:6379/15", name="branches")
    queue.redis = fake_redis()  # type: ignore[assignment]
    assert await queue.claim("worker") is None

    queue.redis.brpoplpush = AsyncMock(return_value="busy")
    queue.redis.set = AsyncMock(return_value=False)
    assert await queue.claim("worker") is None

    queue.redis.brpoplpush = AsyncMock(return_value="missing")
    queue.redis.set = AsyncMock(return_value=True)
    queue.redis.hget = AsyncMock(return_value=None)
    assert await queue.claim("worker") is None
    queue.redis.get = AsyncMock(return_value="different-worker")
    assert await queue.heartbeat("missing", "worker") is False


@pytest.mark.asyncio
async def test_bedrock_adapter_disabled_success_stream_and_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disabled = BedrockChatModel("model", "eu-central-1")
    with pytest.raises(PlatformError) as error:
        disabled._client()
    assert error.value.code is ErrorCode.MODEL_PROVIDER_UNAVAILABLE

    runtime = Mock()
    runtime.converse.return_value = {
        "output": {"message": {"content": [{"text": "ok"}]}},
        "usage": {"inputTokens": 2},
        "ResponseMetadata": {"RequestId": "request-1"},
    }
    monkeypatch.setattr(
        "agent_platform.adapters.models.bedrock.boto3.client", lambda *args, **kwargs: runtime
    )
    enabled = BedrockChatModel("model", "eu-central-1", enabled=True)
    result = await enabled.complete({"messages": []}, execution_context())
    assert result["request_id"] == "request-1"
    assert [event async for event in enabled.stream({"messages": []}, execution_context())][0][
        "type"
    ] == "result"

    runtime.converse.side_effect = ClientError(
        {"Error": {"Code": "Unavailable", "Message": "provider offline"}}, "Converse"
    )
    with pytest.raises(PlatformError) as provider_error:
        await enabled.complete({"messages": []}, execution_context())
    assert provider_error.value.code is ErrorCode.MODEL_PROVIDER_UNAVAILABLE
