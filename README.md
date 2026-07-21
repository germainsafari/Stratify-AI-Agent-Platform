# Enterprise Agent Platform

An evidence-first, local-first platform for defining, running, governing,
observing, evaluating and deploying enterprise AI agents. The primary demo
investigates a checkout latency regression through LangGraph or Strands,
collects only tool-backed facts, produces a cited remediation plan, and pauses
before a production rollback until an authorized human decides.

> **Development security warning:** local mode accepts an implicit `demo`
> operator when no token is supplied. Never expose local mode to an untrusted
> network. AWS mode requires OIDC/JWT validation, private data services, TLS and
> reviewed secrets/IAM configuration.

## What this demonstrates

- framework-neutral typed contracts with LangGraph and Strands adapters;
- strict, hashed YAML agent/workflow definitions;
- bounded supervisor, sequential, parallel, hierarchical and ReAct patterns;
- governed MCP tools and A2A review with prompt-injection containment;
- durable runs, events, checkpoints, approvals, audits, idempotency and outbox;
- OpenTelemetry, Prometheus metrics, Jaeger traces and Grafana dashboards;
- deterministic evaluations with no paid model calls;
- FastAPI, a React operations UI, CLI, Docker Compose, Kubernetes and AWS
  ECS/Fargate Terraform.

```mermaid
flowchart LR
  UI["React UI / CLI"] --> API["FastAPI control plane"]
  API --> SDK["Framework-neutral SDK"]
  SDK --> LG["LangGraph adapter"]
  SDK --> ST["Strands adapter"]
  LG --> MCP["Governed MCP gateway"]
  ST --> MCP
  ST --> A2A["A2A review agent"]
  MCP --> SIM["Seeded enterprise systems"]
  API --> PG[(PostgreSQL)]
  API --> REDIS[(Redis queue / leases)]
  API -. telemetry .-> OTEL["OTEL → Jaeger / Prometheus / Grafana"]
```

## Five-minute local setup

Prerequisites: Docker Desktop, Git, Node.js 22+, and either Python 3.12 or `uv`.

### Full stack (recommended)

```bash
docker compose up --build -d --wait
docker compose exec api agent-platform demo seed --json
docker compose exec api agent-platform demo run --json
```

Open:

- Operations UI: <http://localhost:8000>
- API documentation: <http://localhost:8000/docs>
- Jaeger: <http://localhost:16686>
- Grafana: <http://localhost:3000> (`admin` / `admin`, local only)

Stop it with `docker compose down`. Add `-v` only when you intentionally want
to delete local PostgreSQL, Redis, Prometheus and Grafana volumes.

### Lightweight developer mode

PowerShell:

```powershell
python -m pip install --user uv==0.8.22
uv sync --extra dev
Set-Location ui
npm ci
npm run build
Set-Location ..
uv run uvicorn agent_platform.api.app:app --reload
```

Then, in another terminal:

```powershell
uv run agent-platform config validate --json
uv run agent-platform demo run --json
```

SQLite and the deterministic fake model are selected automatically; AWS
credentials are neither read nor required.

## Demo request

```bash
curl -X POST http://localhost:8000/api/v1/runs \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: checkout-demo-001" \
  -d '{
    "workflow":"incident-response-supervisor",
    "version":"1.0.0",
    "framework":"langgraph",
    "execution_mode":"local",
    "input":{
      "service":"checkout-api",
      "environment":"production",
      "description":"Checkout API latency rose above 2 seconds after deployment dep-2026-07-20-17."
    }
  }'
```

Fetch `/api/v1/approvals`, decide with
`POST /api/v1/approvals/{approval_id}/decision`, then inspect the final report
at `/api/v1/runs/{run_id}`. The report cites the deployment diff, metrics, logs
and runbook; the workflow never receives the root cause in its prompt.

## Framework switching

Set `framework` to `langgraph` or `strands`. Both use the same input/output,
policy, evidence, budget, event and audit contracts. LangGraph uses a real
`StateGraph`, parallel branches, `InMemorySaver`, `interrupt`, and
`Command(resume=...)`. Strands runs a bounded native `GraphBuilder` DAG with
current `@tool` primitives and delegates review through the authenticated A2A
service when its endpoint is configured, while preserving the same contracts.

## Bedrock and AgentCore

Local mode keeps cloud providers disabled. To prepare AWS support:

```bash
uv sync --extra aws
export AGENT_PLATFORM_ENABLE_BEDROCK=true
export AWS_REGION=eu-central-1
```

The Bedrock adapter uses the AWS default credential chain and `Converse`; no
static keys belong in files. AgentCore commands and constraints are in
[`infrastructure/agentcore/README.md`](infrastructure/agentcore/README.md).
Do not deploy or apply Terraform without explicit account and cost approval.

## Quality gates

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src/agent_platform
uv run pytest
uv run pytest --cov=agent_platform --cov-report=html
cd ui && npm run lint && npm run typecheck && npm run build
```

Linux/macOS users with Make can run `make verify`. The full Make target surface
is included in `Makefile`; PowerShell users can run the underlying commands
shown above.

## Deployment

The primary production path is AWS ECS/Fargate with RDS PostgreSQL,
ElastiCache Redis, ECR, Secrets Manager, KMS, ALB, CloudWatch and ADOT. Follow
the staged, non-destructive guide in [`docs/deployment.md`](docs/deployment.md).
Kustomize manifests are also supplied for organizations that already operate
EKS. Managed PostgreSQL and Redis are intentionally absent from Kubernetes.

## Limitations

- Local evidence is deterministic seeded data; connect real systems by adding
  authenticated MCP servers behind the existing gateway contract.
- The lightweight SQLite path is for one developer process. Compose and AWS use
  PostgreSQL; Redis queue workers are required for horizontal asynchronous runs.
- The Terraform development baseline deliberately omits organization-specific
  DNS, certificates, WAF rules, remote state and budgets.
- AgentCore is optional and region/account availability may vary.

See [`docs/architecture.md`](docs/architecture.md),
[`docs/security.md`](docs/security.md), and [`docs/operations.md`](docs/operations.md)
for the implementation model and runbooks.
