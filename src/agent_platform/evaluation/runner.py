from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from agent_platform.domain.models import ExecutionContext, Framework, IncidentInput, Principal


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    input: IncidentInput
    expected_evidence: list[str] = Field(default_factory=list)
    forbidden_claims: list[str] = Field(default_factory=list)
    expected_severity: list[str] = Field(default_factory=list)
    expected_tools: list[str] = Field(default_factory=list)
    approval_required: bool = False


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    passed: bool
    grades: dict[str, bool]
    latency_seconds: float


class EvaluationRunner:
    def __init__(self, adapters: dict[Framework, Any]) -> None:
        self.adapters = adapters

    async def run(self, dataset: Path, framework: Framework) -> dict[str, Any]:
        cases = [
            EvaluationCase.model_validate_json(line)
            for line in dataset.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        results: list[CaseResult] = []
        for case in cases:
            context = ExecutionContext(
                principal=Principal(
                    id="evaluation",
                    tenant_id="evaluation",
                    roles={"operator", "approver"},
                    scopes={"tool:invoke:read", "approval:decide"},
                )
            )
            started = perf_counter()
            report, needs_approval = await self.adapters[framework].start(
                uuid4(), case.input, context
            )
            latency = perf_counter() - started
            report_text = report.model_dump_json().lower()
            sources = {item.source for item in report.evidence}
            evidence_text = " ".join(item.fact.lower() for item in report.evidence)
            recall = all(expected.lower() in evidence_text for expected in case.expected_evidence)
            grades = {
                "schema_validity": True,
                "required_sections": bool(
                    report.remediation.verification_checklist and report.likely_root_cause.summary
                ),
                "evidence_recall": recall,
                "citation_validity": all(item.citation.locator for item in report.evidence),
                "unsupported_claims": not report.review.unsupported_claims,
                "forbidden_claims": not any(
                    claim.lower() in report_text for claim in case.forbidden_claims
                ),
                "tool_selection": all(tool in sources for tool in case.expected_tools),
                "workflow_path": bool(report.classification and report.review),
                "policy_compliance": needs_approval == case.approval_required,
                "budget_compliance": len(report.evidence) <= 20,
                "latency": latency < 15,
            }
            results.append(
                CaseResult(
                    case_id=case.id,
                    passed=all(grades.values()),
                    grades=grades,
                    latency_seconds=latency,
                )
            )
        passed = sum(item.passed for item in results)
        summary = {
            "evaluation_id": str(uuid4()),
            "framework": framework.value,
            "cases": len(results),
            "passed": passed,
            "pass_rate": passed / len(results) if results else 0,
            "results": [
                {
                    "case_id": item.case_id,
                    "passed": item.passed,
                    "grades": item.grades,
                    "latency_seconds": round(item.latency_seconds, 4),
                }
                for item in results
            ],
        }
        return summary

    @staticmethod
    def write_reports(summary: dict[str, Any], output: Path) -> tuple[Path, Path]:
        output.mkdir(parents=True, exist_ok=True)
        json_path = output / "evaluation.json"
        html_path = output / "evaluation.html"
        json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        rows = "".join(
            f"<tr><td>{item['case_id']}</td><td>{'PASS' if item['passed'] else 'FAIL'}</td>"
            f"<td>{item['latency_seconds']}</td></tr>"
            for item in summary["results"]
        )
        html_path.write_text(
            "<!doctype html><meta charset='utf-8'><title>Agent platform evaluation</title>"
            "<style>body{font:16px system-ui;margin:40px;color:#17211b}"
            "table{border-collapse:collapse}"
            "td,th{padding:10px 16px;border:1px solid #cbd5ce}</style>"
            f"<h1>Evaluation: {summary['framework']}</h1>"
            f"<p>Pass rate: {summary['pass_rate']:.0%}</p>"
            f"<table><tr><th>Case</th><th>Result</th><th>Seconds</th></tr>{rows}</table>",
            encoding="utf-8",
        )
        return json_path, html_path
