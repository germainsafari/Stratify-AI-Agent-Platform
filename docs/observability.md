# Observability

FastAPI emits OTLP traces and Prometheus metrics. Compose routes traces through
the collector to Jaeger and metrics to Prometheus/Grafana. The collector removes
end-user and prompt/completion attributes. Never place run IDs or user IDs in
metric labels. Production uses ADOT with X-Ray/CloudWatch and an approved
retention policy.

