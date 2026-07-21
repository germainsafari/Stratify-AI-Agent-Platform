# ADR-009: AgentCore deployment

AgentCore is an optional runtime adapter around the same platform entrypoint.
The primary full-platform AWS deployment is ECS/Fargate because the API,
worker and protocol services are conventional containers and do not require
Kubernetes operational overhead.

