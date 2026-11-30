"""Produce a reproducible report without executing a model or a test."""

from testbridge.contracts import Observations, TestReport
from testbridge.rules import RULES


def diagnose(observations: Observations) -> TestReport:
    observed = {check.id: check.outcome for check in observations.checks}
    missing = [check for check in observations.expected_check_ids if check not in observed]
    findings = [finding for rule in RULES if (finding := rule(observations)) is not None]
    diagnosed = {check for finding in findings for check in finding.failed_check_ids}
    if "error" in observed.values():
        status = "error"
    elif "failed" in observed.values():
        status = "failed"
    elif missing or not observed or any(outcome != "passed" for outcome in observed.values()):
        status = "incomplete"
    else:
        status = "passed"
    return TestReport(
        observations=observations,
        status=status,
        missing_check_ids=missing,
        findings=findings,
        undiagnosed_failed_check_ids=[
            check
            for check, outcome in observed.items()
            if outcome in {"failed", "error"} and check not in diagnosed
        ],
    )
