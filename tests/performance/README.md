# Local performance scenarios

The k6 suite exercises 50 concurrent queued submissions, 100 concurrent event
streams, worker completion throughput, MCP tool discovery, and persisted-run
queries. It enforces the initial API and event p95 targets from the platform
specification and fails on any response or worker-completion check.

Run it against the Compose stack:

```bash
docker compose up --build -d --wait
make test-performance
docker compose down
```

The target measures API/stream latency with the worker paused so background
execution cannot distort request latency, then restarts the worker and runs the
throughput phase against the queued burst. It always restarts the worker if the
latency phase fails.

Results are developer-laptop baselines, not production capacity guarantees.
Run the same script against a protected staging URL by overriding `BASE_URL`.
