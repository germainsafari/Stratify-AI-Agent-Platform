# Operations UI

The Vite/React UI uses the platform API at `/api/v1`. During local UI
development, Vite proxies that path to `http://localhost:8000`. The production
Docker image builds the static assets and serves them from the FastAPI process.

