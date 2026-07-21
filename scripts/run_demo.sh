#!/usr/bin/env bash
set -euo pipefail
uv run agent-platform demo seed --json
uv run agent-platform demo run --json

