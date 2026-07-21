from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import TypeAdapter, ValidationError

from agent_platform.config.models import AgentDefinition, Definition, WorkflowDefinition
from agent_platform.domain.errors import ErrorCode, PlatformError

ENV_PATTERN = re.compile(r"^\$\{ENV:([A-Z][A-Z0-9_]*)\}$")


def _resolve_env(value: Any) -> Any:
    if isinstance(value, str):
        match = ENV_PATTERN.fullmatch(value)
        if match:
            name = match.group(1)
            if name not in os.environ:
                raise PlatformError(
                    ErrorCode.CONFIG_INVALID, f"Environment variable {name} is unset"
                )
            return os.environ[name]
        if "${" in value:
            raise PlatformError(ErrorCode.CONFIG_INVALID, "Invalid environment interpolation")
        return value
    if isinstance(value, list):
        return [_resolve_env(item) for item in value]
    if isinstance(value, dict):
        return {key: _resolve_env(item) for key, item in value.items()}
    return value


def load_definition(path: Path) -> Definition:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PlatformError(ErrorCode.CONFIG_INVALID, f"Cannot load {path.name}") from exc
    if not isinstance(raw, dict):
        raise PlatformError(ErrorCode.CONFIG_INVALID, "Definition must be a mapping")
    resolved = _resolve_env(raw)
    try:
        if resolved.get("kind") == "Agent":
            return AgentDefinition.model_validate(resolved)
        if resolved.get("kind") == "Workflow":
            return WorkflowDefinition.model_validate(resolved)
        raise PlatformError(ErrorCode.CONFIG_INVALID, "Unsupported definition kind")
    except ValidationError as exc:
        raise PlatformError(
            ErrorCode.CONFIG_INVALID,
            "Definition validation failed",
            safe_details={"errors": exc.errors(include_url=False)},
        ) from exc


def content_hash(definition: Definition) -> str:
    payload = definition.model_dump(mode="json", by_alias=True, exclude_none=True)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def validate_directory(root: Path) -> list[tuple[Path, Definition, str]]:
    results: list[tuple[Path, Definition, str]] = []
    for path in sorted(root.rglob("*.yaml")):
        if "environments" in path.parts or "policies" in path.parts:
            continue
        definition = load_definition(path)
        results.append((path, definition, content_hash(definition)))
    TypeAdapter(list[Definition]).validate_python([item[1] for item in results])
    return results
