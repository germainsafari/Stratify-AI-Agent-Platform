# Remote agent unavailable

Validate the agent card, audience-bound service token, tenant claim and trace
headers. Check A2A task status by idempotency key before retrying. Use local
review only if policy explicitly permits the degraded path; otherwise fail safe.

