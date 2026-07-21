# Developer guide

Run `uv sync --extra dev`, `cd ui && npm ci`, then start the API with
`uv run uvicorn agent_platform.api.app:app --reload`. Vite can run separately
with `npm run dev`; its `/api` proxy targets port 8000.

Definitions live under `configs/` and use strict `extra="forbid"` schemas.
Validate them with `uv run agent-platform config validate`. Add domain behavior
behind internal protocols; framework imports are limited to adapters. Tests
must use deterministic models/tools unless explicitly marked for AWS.

Before a pull request, run Ruff, mypy, pytest with coverage, the UI lint/type
checks/build, config validation and `scripts/verify_repo.py`.

