# A2A review

The remote review service publishes an agent card plus task creation, status,
cancellation, and structured artifacts. Strands emits discover, delegate, and
poll spans through the A2A client. Calls use short-lived audience-bound JWTs,
an `a2a:review` scope, tenant checks, idempotency keys, correlation headers,
bounded retries, and stable `A2A_AGENT_UNAVAILABLE` transport errors. Context
IDs are correlation mechanisms, never authentication boundaries.
