"""Normalize bounded pytest JUnit evidence and retain the process outcome."""

import math
import re
import xml.etree.ElementTree as ET
from typing import Literal

from testbridge.contracts import CheckResult, Contract, Observations, TestReport
from testbridge.diagnose import diagnose
from testbridge.runner import MAX_JUNIT_BYTES, ExecutionResult


class TestCase(Contract):
    node_id: str
    phase: Literal["call", "setup", "teardown", "collection", "unknown"]
    outcome: Literal["passed", "failed", "error", "skipped"]
    message: str = ""
    traceback: str = ""
    duration_ms: int | None = None
    expected_failure: bool = False


class ExecutionReport(Contract):
    schema_version: Literal[1] = 1
    execution: ExecutionResult
    status: Literal["passed", "failed", "error", "incomplete", "timed_out", "infrastructure_error"]
    counts: dict[str, int]
    tests: list[TestCase]
    diagnostics: list[str]
    diagnosis: TestReport | None = None


def node_id(case: ET.Element) -> str:
    file = case.get("file", "")
    name = case.get("name", "")
    classname = case.get("classname", "")
    if not name:
        raise ValueError("JUnit testcase has no name.")
    if not file:
        return f"{classname}::{name}" if classname else name
    prefix = file.removesuffix(".py").replace("/", ".")
    suffix = classname.removeprefix(prefix + ".") if classname.startswith(prefix + ".") else ""
    return "::".join([file, *suffix.split(".")] + [name]) if suffix else f"{file}::{name}"


def parse_junit(xml: str) -> list[TestCase]:
    if len(xml.encode()) > MAX_JUNIT_BYTES or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise ValueError("JUnit XML exceeds limits or contains prohibited declarations.")
    root = ET.fromstring(xml)
    if root.tag not in {"testsuite", "testsuites"}:
        raise ValueError("Expected a JUnit testsuite document.")
    results = []
    for case in root.iter("testcase"):
        identity = node_id(case)
        seconds = float(case.get("time", "0"))
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Invalid testcase duration.")
        details = [child for child in case if child.tag in {"failure", "error", "skipped"}]
        if len(details) > 1:
            raise ValueError("Ambiguous testcase result.")
        detail = details[0] if details else None
        phase = "call"
        outcome = "passed"
        message = trace = ""
        xfail = False
        if detail is not None:
            message = detail.get("message", "")
            trace = detail.text or ""
            outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[detail.tag]
            if outcome == "error":
                lower = message.casefold()
                phase = next(
                    (phase for phase in ("setup", "teardown", "collection") if phase in lower),
                    "unknown",
                )
            xfail = detail.get("type") == "pytest.xfail"
        results.append(
            TestCase(
                node_id=identity,
                phase=phase,
                outcome=outcome,
                message=message,
                traceback=trace,
                duration_ms=round(seconds * 1000),
                expected_failure=xfail,
            )
        )
    return results


def validate_mapping(mapping: dict[str, str]) -> None:
    if len(set(mapping.values())) != len(mapping) or any(
        not re.fullmatch(r"[a-zA-Z0-9_-]+", key) for key in mapping
    ):
        raise ValueError("Check mappings need unique simple identifiers and unique node IDs.")


def normalize(execution: ExecutionResult, mapping: dict[str, str] | None = None) -> ExecutionReport:
    mapping = mapping or {}
    validate_mapping(mapping)
    diagnostics = []
    tests = []
    if execution.status == "exited" and execution.junit_xml is not None:
        try:
            tests = parse_junit(execution.junit_xml)
        except (ValueError, ET.ParseError, OverflowError) as exc:
            diagnostics.append(f"Invalid JUnit report: {exc}")
    elif execution.status == "exited":
        diagnostics.append("No complete JUnit report was captured.")
    if execution.output_truncated:
        diagnostics.append("Process output was truncated.")
    by_id: dict[str, list[TestCase]] = {}
    for test in tests:
        by_id.setdefault(test.node_id, []).append(test)
    missing_selectors = [
        selector
        for selector in execution.selectors
        if not any(
            node == selector
            or node.startswith((selector + "::", selector + "[", selector.rstrip("/") + "/"))
            or selector == "."
            for node in by_id
        )
    ]
    if missing_selectors:
        diagnostics.append("No test outcome matched: " + ", ".join(missing_selectors))
    priority = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}
    checks = []
    selector_ids = {selector: check_id for check_id, selector in mapping.items()}
    for node, outcomes in by_id.items():
        worst = max(outcomes, key=lambda result: priority[result.outcome])
        checks.append(
            CheckResult(
                id=selector_ids.get(node, node),
                outcome=worst.outcome,
                message=worst.message,
                traceback=worst.traceback,
                duration_ms=sum(result.duration_ms or 0 for result in outcomes),
            )
        )
    counts = {outcome: sum(check.outcome == outcome for check in checks) for outcome in priority}
    expected = list(
        dict.fromkeys(
            [
                *mapping,
                *(selector_ids.get(selector, selector) for selector in missing_selectors),
                *(check.id for check in checks),
            ]
        )
    )
    diagnosis = None
    if execution.snapshot_digest is not None:
        diagnosis = diagnose(
            Observations(
                run_id=execution.run_id,
                snapshot_digest=execution.snapshot_digest,
                source="execution",
                expected_check_ids=expected,
                checks=checks,
            )
        )
    if execution.status != "exited":
        status = execution.status
    elif execution.exit_code in {3, 4}:
        status = "infrastructure_error"
    elif not tests or execution.exit_code == 5 or execution.output_truncated:
        status = "incomplete"
    elif counts["error"] or execution.exit_code == 2:
        status = "error"
    elif counts["failed"] or execution.exit_code == 1:
        status = "failed"
    elif (
        missing_selectors
        or execution.exit_code != 0
        or diagnosis is None
        or diagnosis.status != "passed"
    ):
        status = "incomplete"
    else:
        status = "passed"
    if not tests:
        diagnostics.append("No individual test outcomes were verified.")
    return ExecutionReport(
        execution=execution,
        status=status,
        counts=counts,
        tests=tests,
        diagnostics=diagnostics,
        diagnosis=diagnosis,
    )
