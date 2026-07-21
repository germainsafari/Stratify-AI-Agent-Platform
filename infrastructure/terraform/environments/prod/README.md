# Production environment

Promote the reviewed development module into this directory with a remote S3
state backend, DynamoDB locking, TLS listener, Route 53 record, WAF, organization
tag policy, multi-account CI role, at least two NAT gateways, larger RDS/Redis
classes, deletion protection and approved backup/retention values. Production
is intentionally not deployable by copying unreviewed development variables.

