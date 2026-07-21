# ADR-003: PostgreSQL and Redis split

PostgreSQL is authoritative for definitions, runs, checkpoints, approvals,
audits and outbox events. Redis holds queues, leases, rate limits and ephemeral
fan-out only. SQLite is a supported developer fallback, never the production
recommendation.

