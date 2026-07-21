# Deployment guide: AWS ECS/Fargate

ECS/Fargate is the primary path because the API, worker, MCP, A2A, and ADOT
services are standard containers. The Terraform development baseline creates
networking, ECR, RDS, ElastiCache, Secrets Manager, KMS, ECS/Fargate, private
service discovery, ALB, logs, alarms, and autoscaling. Applying it creates
billable resources.

## 1. Validate locally

From a clean checkout:

```bash
uv sync --extra dev
uv run ruff check .
uv run mypy src/agent_platform
uv run pytest --cov=agent_platform --cov-fail-under=85
cd ui && npm ci && npm run lint && npm run typecheck && npm run build && cd ..
docker compose up --build -d --wait
uv run python scripts/smoke_test.py
uv run agent-platform demo run --json
docker compose down
```

Do not continue until both frameworks complete the approval flow, remote A2A
review succeeds, and the evaluation quality gate passes.

## 2. Prepare the AWS account

Choose a non-production account and region with two availability zones. Create
an OIDC-federated CI deployment role; do not create long-lived access keys.
Decide DNS, ACM certificate, WAF, CloudTrail, budgets, log retention, backups,
RTO/RPO, OIDC issuer/audience, and incident contacts. The baseline HTTP listener
must be replaced by HTTPS before external access.

## 3. Review Terraform without applying

```bash
cp infrastructure/terraform/environments/dev/terraform.tfvars.example \
   infrastructure/terraform/environments/dev/terraform.tfvars
terraform -chdir=infrastructure/terraform/environments/dev init
terraform -chdir=infrastructure/terraform/environments/dev fmt -check
terraform -chdir=infrastructure/terraform/environments/dev validate
terraform -chdir=infrastructure/terraform/environments/dev plan -out=tfplan
terraform -chdir=infrastructure/terraform/environments/dev show tfplan
```

Store the database password in an approved secret input mechanism, not the
committed tfvars file. Review every resource, replacement, IAM action, and
monthly cost. Wildcard resources are limited to AWS APIs that do not support
resource scoping: ECR authorization, X-Ray writes, and CloudWatch metric writes.

## 4. Bootstrap ECR and publish immutable images

With explicit account/cost approval, create only the ECR bootstrap target. Then
build and push the application image and create a fresh full plan. Keep
`services_enabled=false` until the migration succeeds.

```bash
terraform -chdir=infrastructure/terraform/environments/dev plan \
  -target=module.platform.aws_ecr_repository.this -out=tfplan.bootstrap
terraform -chdir=infrastructure/terraform/environments/dev apply tfplan.bootstrap

ECR_URL=$(terraform -chdir=infrastructure/terraform/environments/dev output -raw ecr_repository_url)
RELEASE_TAG=$(git rev-parse --short=12 HEAD)
aws ecr get-login-password --region eu-central-1 | \
  docker login --username AWS --password-stdin ACCOUNT.dkr.ecr.eu-central-1.amazonaws.com
docker build -t agent-platform:release .
docker tag agent-platform:release "$ECR_URL:$RELEASE_TAG"
docker push "$ECR_URL:$RELEASE_TAG"
DIGEST=$(aws ecr describe-images --repository-name agent-platform-dev \
  --image-ids imageTag="$RELEASE_TAG" \
  --query 'imageDetails[0].imageDigest' --output text)
echo "Set container_image in terraform.tfvars to $ECR_URL@$DIGEST"
```

Resolve a reviewed official ADOT release tag to a digest and set `adot_image`
the same way. Never deploy `latest`. Create, inspect, and apply a new full plan:

```bash
terraform -chdir=infrastructure/terraform/environments/dev plan -out=tfplan.release
terraform -chdir=infrastructure/terraform/environments/dev show tfplan.release
terraform -chdir=infrastructure/terraform/environments/dev apply tfplan.release
```

## 5. Configure identity and runtime

Terraform supplies the complete SQLAlchemy URL and internal service-token key
from Secrets Manager, the Redis TLS URL, and local ADOT sidecar endpoints. For
external identity, set `jwt_issuer`, `jwt_audience`, `jwt_algorithm`, and
`jwt_jwks_url` to the approved OIDC provider. Also review CORS, DNS/TLS, model
region, and feature flags. Keep Bedrock and AgentCore off until separately
tested and approved.

## 6. Run the migration gate

Run the version-matched Alembic task while all services remain at zero:

```bash
TF="terraform -chdir=infrastructure/terraform/environments/dev output"
CLUSTER=$($TF -raw cluster_name)
TASK_DEF=$($TF -raw migration_task_definition_arn)
SUBNETS=$($TF -json private_subnet_ids | jq -r 'join(",")')
SG=$($TF -raw application_security_group_id)
TASK_ARN=$(aws ecs run-task --cluster "$CLUSTER" --task-definition "$TASK_DEF" \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$SG],assignPublicIp=DISABLED}" \
  --query 'tasks[0].taskArn' --output text)
aws ecs wait tasks-stopped --cluster "$CLUSTER" --tasks "$TASK_ARN"
aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK_ARN" \
  --query 'tasks[0].containers[0].exitCode' --output text
```

Continue only when the exit code is `0`. Back up the database and keep the
migration rollback runbook ready. Set `services_enabled=true`, create and
review a new plan, then apply it to start API, worker, MCP, A2A, and ADOT tasks.

## 7. Configure the protected release workflow

The manual `.github/workflows/release.yml` workflow always builds and pushes
the commit-addressed image. Its `deploy` switch additionally registers new ECS
task revisions, runs and verifies the migration task, then updates the support,
worker, and API services. Configure GitHub OIDC and these environment values:

| GitHub setting | Development value/source |
| --- | --- |
| Secret `AWS_DEPLOY_ROLE_ARN` | ARN of the reviewed OIDC-federated deploy role |
| `AWS_REGION` | `eu-central-1` (or the selected region) |
| `ECR_REPOSITORY` | Terraform `ecr_repository_url` output |
| `ECR_REPOSITORY_NAME` | `agent-platform-dev` |
| `ECS_CLUSTER` | Terraform `cluster_name` output |
| `ECS_MIGRATION_TASK_FAMILY` | `agent-platform-dev-migration` |
| `ECS_API_TASK_FAMILY` | `agent-platform-dev-api` |
| `ECS_WORKER_TASK_FAMILY` | `agent-platform-dev-worker` |
| `ECS_SUPPORT_TASK_FAMILY` | `agent-platform-dev-support` |
| `ECS_API_SERVICE` | `agent-platform-dev-api` |
| `ECS_WORKER_SERVICE` | `agent-platform-dev-worker` |
| `ECS_SUPPORT_SERVICE` | `agent-platform-dev-support` |
| `ECS_PRIVATE_SUBNETS` | Comma-separated `private_subnet_ids` output |
| `ECS_SECURITY_GROUP` | `application_security_group_id` output |

Protect the GitHub `development` environment with required reviewers. First
run with `deploy=false`; inspect the immutable digest and security results. Use
`deploy=true` only after the Terraform migration gate and smoke-test plan have
been approved.

## 8. Smoke test and observe

Verify HTTPS readiness, OpenAPI access policy, token rejection, tenant
isolation, idempotency, approval replay protection, queued runs, both framework
runs, MCP/A2A authentication, CloudWatch logs, X-Ray traces, metrics/alarms,
and evaluation results. Roll back the ECS task definition if any gate fails.

## 9. Production hardening

Add remote encrypted Terraform state/locking, separate accounts, HTTPS-only
ALB, Route 53, WAF, VPC endpoints or per-AZ NAT, larger Multi-AZ RDS/Redis
sizing, Redis auth rotation, alert routing, restore/load tests, image signing,
SBOM generation, and reviewed retention/budget controls.

## Kubernetes alternative

`infrastructure/kubernetes/` supplies restricted API, worker, MCP, A2A, and
ADOT workloads, resources, probes, network policies, disruption budgets, and
HPA. Use it only in an existing EKS operating model. Replace both placeholder
image digests, provide managed RDS/ElastiCache endpoints through an external
secret controller, and grant the service account only X-Ray/CloudWatch write
permissions. Databases are intentionally not deployed inside the cluster.
