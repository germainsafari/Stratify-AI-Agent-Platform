#!/usr/bin/env bash
set -euo pipefail
command -v uv >/dev/null 2>&1 || python -m pip install --user uv
uv sync --extra dev
cd ui && npm ci

