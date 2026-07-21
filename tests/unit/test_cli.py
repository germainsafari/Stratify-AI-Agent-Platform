from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
import typer

from agent_platform.cli import main as cli


def test_cli_helpers_and_http_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_PLATFORM_API_URL", "https://platform.example/api/v1/")
    monkeypatch.setenv("AGENT_PLATFORM_TOKEN", "token")
    assert cli.base_url() == "https://platform.example/api/v1"
    assert cli.token_header() == {"Authorization": "Bearer token"}

    with respx.mock:
        route = respx.get("https://platform.example/api/v1/agents").mock(
            return_value=httpx.Response(200, json=[{"name": "triage"}])
        )
        assert cli.request("GET", "/agents") == [{"name": "triage"}]
        assert route.called

    with respx.mock:
        respx.get("https://platform.example/api/v1/failure").mock(
            return_value=httpx.Response(503, json={"error": "offline"})
        )
        with pytest.raises(typer.Exit):
            cli.request("GET", "/failure")

    monkeypatch.delenv("AGENT_PLATFORM_TOKEN")
    monkeypatch.delenv("AGENT_PLATFORM_API_URL")
    assert cli.token_header() == {}
    assert cli.base_url().startswith("http://localhost:8000")


def test_cli_definition_run_approval_and_evaluation_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []

    def fake_request(method: str, path: str, **kwargs: Any) -> Any:
        calls.append((method, path, kwargs))
        return {"method": method, "path": path}

    monkeypatch.setattr(cli, "request", fake_request)
    cli.config_validate(Path("configs"), True)
    assert "incident-response-supervisor" in capsys.readouterr().out
    cli.agent_list(True)
    cli.agent_publish(Path("configs/agents/triage-agent.v1.yaml"), True)
    cli.workflow_list(True)
    cli.workflow_publish(Path("configs/workflows/incident-response-langgraph.v1.yaml"), True)

    input_file = tmp_path / "incident.json"
    input_file.write_text(
        json.dumps(
            {
                "service": "checkout-api",
                "environment": "staging",
                "description": "Latency regression after deployment",
            }
        ),
        encoding="utf-8",
    )
    cli.run_start("incident-response-supervisor", input_file, "strands", True)
    cli.run_get("run-1", True)
    cli.run_events("run-1", True)
    cli.run_cancel("run-1", True)
    cli.approval_list(True)
    cli.approval_decide("approval-1", True, "Evidence reviewed", True)
    cli.eval_run(Path("ignored.jsonl"), "langgraph", True)

    paths = [path for _, path, _ in calls]
    assert "/agents" in paths
    assert "/workflows" in paths
    assert "/runs" in paths
    assert "/approvals/approval-1/decision" in paths
    assert "/evaluations" in paths


def test_cli_dev_token_seed_and_full_demo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENT_PLATFORM_JWT_SECRET", "cli-secret-with-at-least-32-characters")
    cli.get_settings.cache_clear()
    cli.dev_token("alice", "demo", "operator,approver", True)
    assert "token" in capsys.readouterr().out

    published: list[str] = []

    def seed_request(method: str, path: str, **kwargs: Any) -> Any:
        del method, kwargs
        published.append(path)
        return {"created": True}

    monkeypatch.setattr(cli, "request", seed_request)
    cli.demo_seed(True)
    seeded = json.loads(capsys.readouterr().out)
    assert seeded["seeded"] == 8
    assert published.count("/agents") == 6

    framework_by_run: dict[str, str] = {}

    def demo_request(method: str, path: str, **kwargs: Any) -> Any:
        if method == "POST" and path == "/runs":
            framework = kwargs["json"]["framework"]
            run_id = f"run-{framework}"
            framework_by_run[run_id] = framework
            return {"links": {"self": f"/api/v1/runs/{run_id}"}}
        if method == "GET" and path.startswith("/runs/"):
            run_id = path.rsplit("/", 1)[-1]
            return {"run_id": run_id, "status": "waiting_for_approval"}
        if method == "GET" and path == "/approvals":
            return [
                {
                    "approval_id": f"approval-{run_id}",
                    "run_id": run_id,
                    "status": "pending",
                }
                for run_id in framework_by_run
            ]
        if method == "POST" and path.startswith("/approvals/"):
            run_id = path.removeprefix("/approvals/approval-").removesuffix("/decision")
            return {
                "run_id": run_id,
                "status": "succeeded",
                "result": {
                    "classification": {"severity": "SEV2"},
                    "likely_root_cause": {"summary": "pool saturation"},
                },
            }
        if method == "POST" and path == "/evaluations":
            return {"framework": kwargs["json"]["framework"], "pass_rate": 1.0}
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(cli, "request", demo_request)
    cli.demo_run(True)
    result = json.loads(capsys.readouterr().out)
    assert result["comparison"] == {"same_classification": True, "same_root_cause": True}
    assert set(result["evaluations"]) == {"langgraph", "strands"}
    cli.get_settings.cache_clear()
