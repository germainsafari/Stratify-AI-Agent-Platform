# Operations

Start with `docker compose up --build -d --wait`. Check API readiness, queue
depth, PostgreSQL connectivity, MCP endpoints and OTEL export. Jaeger should
show one connected trace and Grafana should show bounded-cardinality metrics.

Operational rules:

- never replay an approval; a 409 is the expected protection;
- cancel nonterminal runs through the API rather than deleting queue entries;
- preserve PostgreSQL before manipulating Redis; Redis is not authoritative;
- drain workers before database migrations and verify outbox publication;
- rotate the local JWT secret immediately in any shared environment.

Scenario-specific instructions are under `docs/runbooks/`.

