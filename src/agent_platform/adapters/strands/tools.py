from __future__ import annotations

from strands import tool


@tool
def evidence_summary(source: str, fact: str, citation: str) -> dict[str, str]:
    """Create a normalized evidence record without changing its content."""
    return {"source": source, "fact": fact, "citation": citation}


@tool
def approval_required(environment: str, risk: str) -> bool:
    """Return whether an incident action requires a human approval."""
    return environment == "production" and risk in {"medium", "high"}
