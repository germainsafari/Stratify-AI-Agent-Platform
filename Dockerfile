# syntax=docker/dockerfile:1.7
FROM node:22.22.0-alpine AS ui-builder
WORKDIR /build/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

FROM python:3.12.11-slim AS python-builder
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /build
RUN python -m pip install --no-cache-dir uv==0.8.22
COPY pyproject.toml uv.lock README.md ./
COPY src/ src/
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12.11-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN groupadd --system --gid 10001 platform && useradd --system --uid 10001 --gid platform --home /app platform
COPY --from=python-builder --chown=platform:platform /opt/venv /opt/venv
COPY --chown=platform:platform src/ /app/src/
COPY --chown=platform:platform configs/ /app/configs/
COPY --chown=platform:platform prompts/ /app/prompts/
COPY --chown=platform:platform evals/ /app/evals/
COPY --chown=platform:platform services/ /app/services/
COPY --chown=platform:platform scripts/ /app/scripts/
COPY --chown=platform:platform migrations/ /app/migrations/
COPY --chown=platform:platform alembic.ini /app/alembic.ini
COPY --from=ui-builder --chown=platform:platform /build/ui/dist /app/ui/dist
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=3s --start-period=10s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2)"]
CMD ["uvicorn", "agent_platform.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
