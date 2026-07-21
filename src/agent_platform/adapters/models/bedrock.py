from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import ExecutionContext


class BedrockChatModel:
    def __init__(self, model_id: str, region: str, *, enabled: bool = False) -> None:
        self.model_id = model_id
        self.region = region
        self.enabled = enabled

    def _client(self) -> Any:
        if not self.enabled:
            raise PlatformError(
                ErrorCode.MODEL_PROVIDER_UNAVAILABLE,
                "Bedrock provider is disabled",
                status_code=503,
            )
        return boto3.client("bedrock-runtime", region_name=self.region)

    async def complete(self, request: dict[str, Any], context: ExecutionContext) -> dict[str, Any]:
        del context

        def call() -> Any:
            return self._client().converse(
                modelId=self.model_id,
                messages=request["messages"],
                inferenceConfig=request.get("inference_config", {"temperature": 0}),
            )

        try:
            response = await asyncio.to_thread(call)
        except (BotoCoreError, ClientError) as exc:
            raise PlatformError(
                ErrorCode.MODEL_PROVIDER_UNAVAILABLE,
                "Bedrock model invocation failed",
                status_code=503,
            ) from exc
        return {
            "content": response["output"]["message"]["content"],
            "usage": response.get("usage", {}),
            "request_id": response.get("ResponseMetadata", {}).get("RequestId"),
        }

    async def stream(
        self, request: dict[str, Any], context: ExecutionContext
    ) -> AsyncIterator[dict[str, Any]]:
        response = await self.complete(request, context)
        yield {"type": "result", "data": json.loads(json.dumps(response, default=str))}
