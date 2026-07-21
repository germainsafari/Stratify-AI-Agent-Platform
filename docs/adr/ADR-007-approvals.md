# ADR-007: Human approvals

Medium/high-risk production remediation persists an immutable request and
checkpoint. One authorized decision is accepted; replay and cross-tenant
decisions are rejected before the workflow resumes.

