from __future__ import annotations

from unittest.mock import Mock

import pytest

from agent_platform.adapters.models.fake import DeterministicFakeModel
from agent_platform.api.auth import decode_token, issue_token
from agent_platform.config.settings import Settings
from agent_platform.domain.errors import ErrorCode, PlatformError
from agent_platform.domain.models import ExecutionContext, Principal


def context() -> ExecutionContext:
    return ExecutionContext(principal=Principal(id="u", tenant_id="t"))


@pytest.mark.asyncio
async def test_fake_model_records_calls_streams_and_reports_usage() -> None:
    model = DeterministicFakeModel([{"content": "hello deterministic world"}])
    response = await model.complete({"messages": []}, context())
    assert response["usage"]["output_tokens"] == 10
    events = [item async for item in model.stream({"messages": []}, context())]
    assert events[-1]["type"] == "usage"
    assert len(model.calls) == 2


@pytest.mark.asyncio
async def test_fake_model_can_inject_transient_failure() -> None:
    model = DeterministicFakeModel(transient_failures=1)
    with pytest.raises(TimeoutError):
        await model.complete({}, context())
    assert (await model.complete({}, context()))["content"] == "deterministic response"


def test_development_token_round_trip() -> None:
    settings = Settings(jwt_secret="unit-test-secret-with-at-least-32-bytes")
    token = issue_token(settings, user="alice", tenant="demo", roles={"operator"})
    principal = decode_token(settings, token)
    assert principal.id == "alice"
    assert principal.tenant_id == "demo"
    assert "workflow:run" in principal.scopes


def test_invalid_token_is_rejected() -> None:
    with pytest.raises(PlatformError) as error:
        decode_token(Settings(jwt_secret="unit-test-secret-with-at-least-32-bytes"), "not-a-jwt")
    assert error.value.code is ErrorCode.POLICY_DENIED


def test_jwks_validation_path_and_asymmetric_configuration_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issuer = Settings(jwt_secret="jwks-test-secret-with-at-least-32-bytes")
    token = issue_token(issuer, user="alice", tenant="demo", roles={"viewer"})
    key = Mock(key=issuer.jwt_secret)
    client = Mock()
    client.get_signing_key_from_jwt.return_value = key
    monkeypatch.setattr("agent_platform.api.auth._jwks_client", lambda _: client)
    verifier = issuer.model_copy(update={"jwt_jwks_url": "https://identity.example/jwks"})
    assert decode_token(verifier, token).id == "alice"

    with pytest.raises(PlatformError) as missing_jwks:
        decode_token(issuer.model_copy(update={"jwt_algorithm": "RS256"}), token)
    assert missing_jwks.value.code is ErrorCode.CONFIG_INVALID
