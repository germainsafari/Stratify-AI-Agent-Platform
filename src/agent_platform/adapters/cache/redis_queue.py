from __future__ import annotations

import json
from typing import Any, cast
from uuid import uuid4

from redis.asyncio import Redis


class RedisLeaseQueue:
    def __init__(self, redis_url: str, *, name: str = "agent-platform:runs") -> None:
        self.redis = Redis.from_url(redis_url, decode_responses=True)
        self.ready = f"{name}:ready"
        self.processing = f"{name}:processing"
        self.dead = f"{name}:dead"
        self.payloads = f"{name}:payloads"
        self.attempts = f"{name}:attempts"

    async def enqueue(self, payload: dict[str, Any], job_id: str | None = None) -> str:
        job_id = job_id or str(uuid4())
        created = await self.redis.hsetnx(self.payloads, job_id, json.dumps(payload))
        if created:
            await self.redis.lpush(self.ready, job_id)
        return job_id

    async def claim(
        self, worker_id: str, *, lease_seconds: int = 30
    ) -> tuple[str, dict[str, Any]] | None:
        raw_job_id = await self.redis.brpoplpush(self.ready, self.processing, timeout=1)
        job_id = cast(str | None, raw_job_id)
        if not job_id:
            return None
        lease_key = f"{self.processing}:lease:{job_id}"
        acquired = await self.redis.set(lease_key, worker_id, ex=lease_seconds, nx=True)
        if not acquired:
            await self.redis.lrem(self.processing, 1, job_id)
            await self.redis.lpush(self.ready, job_id)
            return None
        payload = await self.redis.hget(self.payloads, job_id)
        if payload is None:
            await self.ack(job_id)
            return None
        await self.redis.hincrby(self.attempts, job_id, 1)
        return job_id, json.loads(payload)

    async def heartbeat(self, job_id: str, worker_id: str, *, lease_seconds: int = 30) -> bool:
        lease_key = f"{self.processing}:lease:{job_id}"
        owner = await self.redis.get(lease_key)
        if owner != worker_id:
            return False
        return bool(await self.redis.expire(lease_key, lease_seconds))

    async def ack(self, job_id: str) -> None:
        await self.redis.lrem(self.processing, 0, job_id)
        await self.redis.delete(f"{self.processing}:lease:{job_id}")
        await self.redis.hdel(self.payloads, job_id)
        await self.redis.hdel(self.attempts, job_id)

    async def fail(self, job_id: str, *, max_attempts: int = 3) -> bool:
        attempts = int(await self.redis.hget(self.attempts, job_id) or 1)
        await self.redis.lrem(self.processing, 0, job_id)
        await self.redis.delete(f"{self.processing}:lease:{job_id}")
        if attempts >= max_attempts:
            await self.redis.lpush(self.dead, job_id)
            return True
        else:
            await self.redis.lpush(self.ready, job_id)
            return False

    async def depths(self) -> dict[str, int]:
        return {
            "ready": await self.redis.llen(self.ready),
            "processing": await self.redis.llen(self.processing),
            "dead": await self.redis.llen(self.dead),
        }

    async def close(self) -> None:
        await self.redis.aclose()
