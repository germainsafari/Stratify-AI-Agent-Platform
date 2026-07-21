from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from agent_platform.domain.models import Principal, RiskLevel, ToolDescriptor


class Decision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"
    ALLOW_WITH_REDACTION = "allow_with_redaction"


@dataclass(frozen=True)
class PolicyDecision:
    decision: Decision
    reason_codes: tuple[str, ...]
    obligations: tuple[str, ...] = ()


class PolicyEngine:
    """Small typed policy engine with an intentionally deny-by-default posture."""

    _read_roles = frozenset({"platform_admin", "operator", "service_agent"})

    def evaluate_tool(
        self,
        principal: Principal,
        descriptor: ToolDescriptor,
        arguments: dict[str, Any],
        allowlist: set[str],
    ) -> PolicyDecision:
        if descriptor.name not in allowlist:
            return PolicyDecision(Decision.DENY, ("TOOL_NOT_ALLOWLISTED",))
        if not principal.roles.intersection(self._read_roles):
            return PolicyDecision(Decision.DENY, ("ROLE_NOT_AUTHORIZED",))
        if not descriptor.read_only and "tool:invoke:write" not in principal.scopes:
            return PolicyDecision(Decision.DENY, ("WRITE_SCOPE_REQUIRED",))
        if arguments.get("environment") == "production" and not descriptor.read_only:
            return PolicyDecision(Decision.REQUIRE_APPROVAL, ("PRODUCTION_MUTATION",))
        return PolicyDecision(
            Decision.ALLOW,
            ("ALLOWLIST_AND_ROLE_MATCH",),
            ("validate_arguments", "redact_secrets", "record_audit"),
        )

    def evaluate_remediation(self, environment: str, risk: RiskLevel) -> PolicyDecision:
        if environment == "production" and risk in {RiskLevel.MEDIUM, RiskLevel.HIGH}:
            return PolicyDecision(Decision.REQUIRE_APPROVAL, ("PRODUCTION_RISK_THRESHOLD",))
        return PolicyDecision(Decision.ALLOW, ("LOW_RISK_OR_NON_PRODUCTION",))
