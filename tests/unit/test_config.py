from __future__ import annotations

from pathlib import Path

import pytest

from agent_platform.config.loader import content_hash, load_definition, validate_directory
from agent_platform.config.models import AgentDefinition
from agent_platform.domain.errors import ErrorCode, PlatformError


def test_all_declarative_definitions_are_valid_and_hashed() -> None:
    definitions = validate_directory(Path("configs"))
    assert len(definitions) == 8
    assert all(len(digest) == 64 for _, _, digest in definitions)


def test_hash_is_stable_for_same_definition() -> None:
    definition = load_definition(Path("configs/agents/triage-agent.v1.yaml"))
    assert content_hash(definition) == content_hash(definition.model_copy(deep=True))


def test_extra_fields_are_rejected() -> None:
    definition = load_definition(Path("configs/agents/triage-agent.v1.yaml"))
    payload = definition.model_dump(mode="json")
    payload["unsafe_python"] = "os.system"
    with pytest.raises(ValueError):
        AgentDefinition.model_validate(payload)


def test_unsafe_yaml_constructor_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "dangerous.yaml"
    path.write_text("!!python/object/apply:os.system ['echo unsafe']", encoding="utf-8")
    with pytest.raises(PlatformError) as error:
        load_definition(path)
    assert error.value.code is ErrorCode.CONFIG_INVALID


def test_invalid_environment_interpolation_is_rejected(tmp_path: Path) -> None:
    source = Path("configs/agents/triage-agent.v1.yaml").read_text(encoding="utf-8")
    path = tmp_path / "invalid.yaml"
    path.write_text(source.replace("deterministic-triage", "${MISSING}"), encoding="utf-8")
    with pytest.raises(PlatformError) as error:
        load_definition(path)
    assert error.value.code is ErrorCode.CONFIG_INVALID
