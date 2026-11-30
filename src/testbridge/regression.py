"""Compare observed outcomes by stable pytest node ID."""

from testbridge.parser import ExecutionReport

PRIORITY = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}


def outcomes(report: ExecutionReport) -> dict[str, str]:
    result = {}
    for test in report.tests:
        if test.node_id not in result or PRIORITY[test.outcome] > PRIORITY[result[test.node_id]]:
            result[test.node_id] = test.outcome
    return result


def compare(before: ExecutionReport, after: ExecutionReport) -> dict:
    old, new = outcomes(before), outcomes(after)
    common = sorted(old.keys() & new.keys())
    before_selectors = set(before.execution.selectors)
    after_selectors = set(after.execution.selectors)
    comparable = (
        before.execution.image_id == after.execution.image_id
        and before.status in {"passed", "failed", "error"}
        and after.status in {"passed", "failed", "error"}
    )
    changes = [
        {"node_id": key, "before": old[key], "after": new[key]}
        for key in common
        if old[key] != new[key]
    ]
    return {
        "baseline_run_id": before.execution.run_id,
        "current_run_id": after.execution.run_id,
        "baseline_snapshot": before.execution.snapshot_digest,
        "current_snapshot": after.execution.snapshot_digest,
        "comparable": comparable,
        "image_changed": before.execution.image_id != after.execution.image_id,
        "selectors_added": sorted(after_selectors - before_selectors),
        "selectors_removed": sorted(before_selectors - after_selectors),
        "newly_observed": sorted(new.keys() - old.keys()),
        "not_observed": sorted(old.keys() - new.keys()),
        "outcome_changes": changes,
        "regressions": [
            item
            for item in changes
            if comparable and item["before"] == "passed" and item["after"] in {"failed", "error"}
        ],
        "fixed": [
            item
            for item in changes
            if comparable and item["before"] in {"failed", "error"} and item["after"] == "passed"
        ],
        "duration_difference_ms": after.execution.duration_ms - before.execution.duration_ms,
        "note": "Only common observed tests are compared. Missing or skipped tests are not fixes.",
    }
