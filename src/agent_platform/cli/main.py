from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer

from agent_platform.api.auth import issue_token
from agent_platform.config.loader import load_definition, validate_directory
from agent_platform.config.settings import get_settings

app = typer.Typer(help="Enterprise Agent Platform developer CLI", no_args_is_help=True)
config_app = typer.Typer(no_args_is_help=True)
agent_app = typer.Typer(no_args_is_help=True)
workflow_app = typer.Typer(no_args_is_help=True)
run_app = typer.Typer(no_args_is_help=True)
approval_app = typer.Typer(no_args_is_help=True)
eval_app = typer.Typer(no_args_is_help=True)
dev_app = typer.Typer(no_args_is_help=True)
demo_app = typer.Typer(no_args_is_help=True)
app.add_typer(config_app, name="config")
app.add_typer(agent_app, name="agent")
app.add_typer(workflow_app, name="workflow")
app.add_typer(run_app, name="run")
app.add_typer(approval_app, name="approval")
app.add_typer(eval_app, name="eval")
app.add_typer(dev_app, name="dev")
app.add_typer(demo_app, name="demo")


def base_url() -> str:
    return os.getenv("AGENT_PLATFORM_API_URL", "http://localhost:8000/api/v1").rstrip("/")


def token_header() -> dict[str, str]:
    token = os.getenv("AGENT_PLATFORM_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def output(value: Any, json_output: bool) -> None:
    if json_output:
        typer.echo(json.dumps(value, indent=2, default=str))
    else:
        typer.echo(json.dumps(value, indent=2, default=str))


def request(method: str, path: str, **kwargs: Any) -> Any:
    headers = token_header() | kwargs.pop("headers", {})
    with httpx.Client(base_url=base_url(), timeout=60, headers=headers) as client:
        response = client.request(method, path, **kwargs)
    if response.is_error:
        typer.echo(response.text, err=True)
        raise typer.Exit(1)
    return response.json()


@config_app.command("validate")
def config_validate(
    root: Path = Path("configs"), json_output: bool = typer.Option(False, "--json")
) -> None:
    results = validate_directory(root)
    output(
        [
            {"path": str(path), "name": definition.metadata.name, "hash": digest}
            for path, definition, digest in results
        ],
        json_output,
    )


@agent_app.command("list")
def agent_list(json_output: bool = typer.Option(False, "--json")) -> None:
    output(request("GET", "/agents"), json_output)


@agent_app.command("publish")
def agent_publish(path: Path, json_output: bool = typer.Option(False, "--json")) -> None:
    definition = load_definition(path)
    output(
        request("POST", "/agents", json=definition.model_dump(mode="json", by_alias=True)),
        json_output,
    )


@workflow_app.command("list")
def workflow_list(json_output: bool = typer.Option(False, "--json")) -> None:
    output(request("GET", "/workflows"), json_output)


@workflow_app.command("publish")
def workflow_publish(path: Path, json_output: bool = typer.Option(False, "--json")) -> None:
    definition = load_definition(path)
    output(
        request("POST", "/workflows", json=definition.model_dump(mode="json", by_alias=True)),
        json_output,
    )


@run_app.command("start")
def run_start(
    workflow: str,
    input_file: Annotated[Path, typer.Option("--input")],
    framework: str = "langgraph",
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    incident = json.loads(input_file.read_text(encoding="utf-8"))
    payload = {
        "workflow": workflow,
        "version": "1.0.0",
        "framework": framework,
        "execution_mode": "local",
        "input": incident,
    }
    output(request("POST", "/runs", json=payload), json_output)


@run_app.command("get")
def run_get(run_id: str, json_output: bool = typer.Option(False, "--json")) -> None:
    output(request("GET", f"/runs/{run_id}"), json_output)


@run_app.command("events")
def run_events(run_id: str, json_output: bool = typer.Option(False, "--json")) -> None:
    output(request("GET", f"/runs/{run_id}/events"), json_output)


@run_app.command("cancel")
def run_cancel(run_id: str, json_output: bool = typer.Option(False, "--json")) -> None:
    output(request("POST", f"/runs/{run_id}/cancel"), json_output)


@approval_app.command("list")
def approval_list(json_output: bool = typer.Option(False, "--json")) -> None:
    output(request("GET", "/approvals"), json_output)


@approval_app.command("decide")
def approval_decide(
    approval_id: str,
    approve: bool = typer.Option(False, "--approve/--reject"),
    reason: str = typer.Option(..., "--reason"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    output(
        request(
            "POST",
            f"/approvals/{approval_id}/decision",
            json={"approve": approve, "reason": reason},
        ),
        json_output,
    )


@eval_app.command("run")
def eval_run(
    dataset: Path = Path("evals/datasets/incident-response.jsonl"),
    framework: str = "langgraph",
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    del dataset
    output(request("POST", "/evaluations", json={"framework": framework}), json_output)


@dev_app.command("token")
def dev_token(
    user: str = "alice",
    tenant: str = "demo",
    roles: str = "operator,approver",
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    token = issue_token(get_settings(), user=user, tenant=tenant, roles=set(roles.split(",")))
    output({"token": token}, json_output)


@demo_app.command("seed")
def demo_seed(json_output: bool = typer.Option(False, "--json")) -> None:
    seeded: list[dict[str, Any]] = []
    for path in sorted(Path("configs/agents").glob("*.yaml")):
        definition = load_definition(path)
        seeded.append(
            request("POST", "/agents", json=definition.model_dump(mode="json", by_alias=True))
        )
    for path in sorted(Path("configs/workflows").glob("*.yaml")):
        definition = load_definition(path)
        seeded.append(
            request("POST", "/workflows", json=definition.model_dump(mode="json", by_alias=True))
        )
    output({"seeded": len(seeded)}, json_output)


@demo_app.command("run")
def demo_run(json_output: bool = typer.Option(False, "--json")) -> None:
    incident = {
        "service": "checkout-api",
        "environment": "production",
        "description": (
            "Checkout API latency rose above 2 seconds after deployment dep-2026-07-20-17."
        ),
    }
    results: dict[str, Any] = {}
    for framework in ("langgraph", "strands"):
        created = request(
            "POST",
            "/runs",
            headers={"Idempotency-Key": f"demo-{framework}"},
            json={
                "workflow": "incident-response-supervisor",
                "version": "1.0.0",
                "framework": framework,
                "execution_mode": "local",
                "input": incident,
            },
        )
        run = request("GET", created["links"]["self"].removeprefix("/api/v1"))
        if run["status"] == "waiting_for_approval":
            approvals = request("GET", "/approvals")
            approval = next(
                item
                for item in approvals
                if item["run_id"] == run["run_id"] and item["status"] == "pending"
            )
            run = request(
                "POST",
                f"/approvals/{approval['approval_id']}/decision",
                json={"approve": True, "reason": "Approved for deterministic demo"},
            )
        results[framework] = run
    comparison = {
        "same_classification": results["langgraph"]["result"]["classification"]
        == results["strands"]["result"]["classification"],
        "same_root_cause": results["langgraph"]["result"]["likely_root_cause"]["summary"]
        == results["strands"]["result"]["likely_root_cause"]["summary"],
    }
    evaluations = {
        framework: request("POST", "/evaluations", json={"framework": framework})
        for framework in ("langgraph", "strands")
    }
    output(
        {
            "runs": results,
            "comparison": comparison,
            "evaluations": evaluations,
            "trace_url": "http://localhost:16686",
        },
        json_output,
    )


if __name__ == "__main__":
    app()
