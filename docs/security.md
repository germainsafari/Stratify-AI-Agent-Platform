# Security model

Tools are deny-by-default and require both a workflow allowlist and an
authorized role/scope. Arguments are validated before transport, outputs are
size-bounded, redacted, scanned for instruction override/exfiltration/tool
escalation patterns, and preserved as untrusted evidence. Tool output cannot
change prompts, policies or allowlists.

All run, approval and definition repository queries are tenant scoped. JWTs
validate issuer, audience, expiry and required claims. Production must use OIDC
or IAM/SigV4, TLS, private subnets, Secrets Manager/KMS, immutable images and
metadata-only tracing. Development's implicit principal is never production
safe.

