from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("agent_platform_requests_total", "HTTP requests", ["method", "route", "status"])
REQUEST_DURATION = Histogram(
    "agent_platform_request_duration_seconds", "HTTP request duration", ["route"]
)
ACTIVE_RUNS = Gauge("agent_platform_active_runs", "Active workflow runs")
RUNS = Counter("agent_platform_runs_total", "Workflow terminal states", ["framework", "status"])
TOOL_CALLS = Counter("agent_platform_tool_calls_total", "Tool calls", ["server", "tool", "outcome"])
A2A_CALLS = Counter("agent_platform_a2a_calls_total", "A2A calls", ["agent", "outcome"])
POLICY_DENIES = Counter("agent_platform_policy_denies_total", "Policy denies", ["reason"])
EVALUATION_PASS_RATE = Gauge(
    "agent_platform_evaluation_pass_rate", "Latest deterministic evaluation pass rate"
)
UNSUPPORTED_CLAIM_RATE = Gauge("agent_platform_unsupported_claim_rate", "Unsupported claim rate")
