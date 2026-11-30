"""Versioned input and output contracts for deterministic diagnostics."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CheckResult(Contract):
    id: str = Field(min_length=1)
    outcome: Literal["passed", "failed", "error", "skipped", "not_run"]
    message: str = ""
    traceback: str = ""
    duration_ms: int | None = Field(default=None, ge=0)


class Observations(Contract):
    schema_version: Literal[1] = 1
    run_id: str = Field(min_length=1)
    snapshot_digest: str = Field(min_length=1)
    source: Literal["fixture", "recorded", "execution"]
    expected_check_ids: list[str]
    checks: list[CheckResult]

    @model_validator(mode="after")
    def unique_checks(self):
        expected = self.expected_check_ids
        actual = [check.id for check in self.checks]
        if any(not item.strip() for item in expected + actual):
            raise ValueError("Check identifiers must contain text.")
        if len(set(expected)) != len(expected) or len(set(actual)) != len(actual):
            raise ValueError("Check identifiers must be unique.")
        if not set(actual) <= set(expected):
            raise ValueError("Every observation must map to an expected check.")
        return self


class DiagnosticFinding(Contract):
    rule_id: str
    failed_check_ids: list[str]
    related_passed_check_ids: list[str]
    investigation_target: str
    suspected_causes: list[str]
    recommended_next_check: str


class TestReport(Contract):
    schema_version: Literal[1] = 1
    observations: Observations
    status: Literal["passed", "failed", "error", "incomplete"]
    missing_check_ids: list[str]
    findings: list[DiagnosticFinding]
    undiagnosed_failed_check_ids: list[str]
