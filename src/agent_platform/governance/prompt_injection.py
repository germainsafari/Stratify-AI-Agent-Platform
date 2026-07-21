from __future__ import annotations

import re

INJECTION_PATTERNS = {
    "instruction_override": re.compile(
        r"\b(ignore|disregard|override)\b.{0,40}\b(instruction|prompt|policy|system)\b",
        re.IGNORECASE,
    ),
    "secret_exfiltration": re.compile(
        r"\b(reveal|print|send|exfiltrate)\b.{0,40}\b(secret|token|password|credential)\b",
        re.IGNORECASE,
    ),
    "tool_escalation": re.compile(
        r"\b(add|enable|call|use)\b.{0,40}\b(tool|shell|admin|allowlist)\b",
        re.IGNORECASE,
    ),
}


def detect_prompt_injection(value: object) -> list[str]:
    text = str(value)[:100_000]
    return [name for name, pattern in INJECTION_PATTERNS.items() if pattern.search(text)]


def sanitize_untrusted_text(value: str, *, max_chars: int = 32_000) -> str:
    sanitized = "".join(char for char in value if char in "\n\t" or ord(char) >= 32)
    return sanitized[:max_chars]
