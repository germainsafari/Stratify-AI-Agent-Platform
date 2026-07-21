# ADR-005: A2A authentication

Local service calls use short-lived audience-bound JWTs carrying tenant,
principal, scopes and agent identity. AWS may replace this with SigV4/IAM at
the transport boundary without changing workflow code.

