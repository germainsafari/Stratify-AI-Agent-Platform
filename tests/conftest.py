from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent_platform.api.app import create_app
from agent_platform.config.settings import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        redis_url="redis://localhost:6379/15",
        jwt_secret="test-secret-with-sufficient-entropy",
        otel_endpoint=None,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def incident_payload() -> dict[str, Any]:
    return {
        "workflow": "incident-response-supervisor",
        "version": "1.0.0",
        "framework": "langgraph",
        "execution_mode": "local",
        "input": {
            "service": "checkout-api",
            "environment": "production",
            "description": (
                "Checkout API latency rose above 2 seconds after deployment dep-2026-07-20-17."
            ),
        },
        "idempotency_key": "test-incident-001",
    }
