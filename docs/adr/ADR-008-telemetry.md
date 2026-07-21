# ADR-008: Telemetry data handling

Traces export metadata by default. Prompts and tool payloads are excluded;
identifiers are hashed where appropriate and PII/secrets are redacted before
logging or export.

