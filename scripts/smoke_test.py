from __future__ import annotations

import httpx


def main() -> None:
    with httpx.Client(base_url="http://localhost:8000", timeout=10) as client:
        ready = client.get("/api/v1/health/ready")
        ready.raise_for_status()
        assert ready.json()["status"] == "ready"
        assert client.get("/openapi.json").status_code == 200
    print("smoke test passed")


if __name__ == "__main__":
    main()
