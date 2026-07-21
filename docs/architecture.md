# Architecture

The domain, API, persistence and governance layers depend only on internal
Pydantic models and protocols. Framework-specific state/events remain inside
adapters. A run begins with tenant-scoped idempotent persistence, then executes
triage, three concurrent evidence branches, synthesis, review and a conditional
approval interrupt. State transitions and audit records are durable even when
the local framework checkpointer is process-local.

PostgreSQL is authoritative; Redis is transient. MCP content crosses an
explicit trust boundary and remains labeled untrusted. A2A calls carry tenant,
audience, expiry, scope and identity. Telemetry is metadata-only by default.

The ADRs in `docs/adr/` explain framework, storage, trust, worker, approval,
telemetry and AgentCore choices.

