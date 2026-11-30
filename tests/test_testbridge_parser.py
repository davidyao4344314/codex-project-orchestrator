import base64

import pytest

from testbridge.parser import normalize, parse_junit
from testbridge.runner import REPORT_MARKER, ExecutionResult, extract_junit


def execution(xml=None, *, code=0, status="exited", selectors=None):
    return ExecutionResult(
        run_id="testbridge-fixture",
        snapshot_digest="sha256:fixture",
        image_id="sha256:" + "a" * 64,
        status=status,
        exit_code=code,
        duration_ms=123,
        junit_xml=xml,
        selectors=selectors or [],
    )


def suite(*cases):
    return "<testsuites><testsuite>" + "".join(cases) + "</testsuite></testsuites>"


def case(name, detail=""):
    return (
        f'<testcase file="test_notes.py" classname="test_notes" name="{name}" time="0.01">'
        f"{detail}</testcase>"
    )


def test_real_report_diagnosis_links_passing_prerequisites():
    xml = suite(
        case("test_save_creates_file"),
        case("test_file_contains_note"),
        case("test_reload_returns_note", '<failure message="AssertionError">traceback</failure>'),
    )
    mapping = {
        name: f"test_notes.py::test_{name}"
        for name in ("save_creates_file", "file_contains_note", "reload_returns_note")
    }
    result = normalize(execution(xml, code=1, selectors=list(mapping.values())), mapping)
    assert result.status == "failed"
    assert result.counts == {"passed": 2, "skipped": 0, "failed": 1, "error": 0}
    assert result.diagnosis.findings[0].rule_id == "notes.reload_after_verified_write"
    assert result.tests[-1].traceback == "traceback"
    assert result.tests[-1].duration_ms == 10


@pytest.mark.parametrize("phase", ["setup", "teardown", "collection"])
def test_errors_preserve_phase_and_block_pass(phase):
    xml = suite(case("test_x", f'<error message="failed on {phase}">trace</error>'))
    result = normalize(execution(xml, code=1))
    assert result.status == "error"
    assert result.tests[0].phase == phase
    assert result.counts["error"] == 1


def test_duplicate_case_teardown_keeps_both_phases():
    xml = suite(
        case("test_x", '<failure message="assertion">failure</failure>'),
        case("test_x", '<error message="failed on teardown">trace</error>'),
    )
    result = normalize(execution(xml, code=1))
    assert len(result.tests) == 2
    assert result.counts["error"] == 1
    assert result.counts["failed"] == 0


@pytest.mark.parametrize("xml", [None, "", "<broken>", suite(), "<!DOCTYPE root><testsuite/>"])
def test_missing_or_malformed_report_cannot_pass(xml):
    assert normalize(execution(xml)).status == "incomplete"


def test_skip_and_xfail_cannot_pass():
    result = normalize(execution(suite(case("test_x", '<skipped type="pytest.xfail"/>'))))
    assert result.status == "incomplete"
    assert result.tests[0].expected_failure


def test_selection_and_exit_status_are_required():
    xml = suite(case("test_x"))
    assert normalize(execution(xml, selectors=["test_notes.py::test_x"])).status == "passed"
    missing = normalize(execution(xml, selectors=["test_notes.py::test_y"]))
    assert missing.status == "incomplete"
    assert missing.diagnosis.status == "incomplete"
    assert missing.diagnosis.missing_check_ids == ["test_notes.py::test_y"]
    assert normalize(execution(xml, code=5)).status == "incomplete"
    assert normalize(execution(xml, code=None, status="timed_out")).status == "timed_out"
    assert (
        normalize(execution(xml, code=125, status="infrastructure_error")).status
        == "infrastructure_error"
    )


def test_report_transport_requires_complete_valid_frame():
    xml = suite(case("test_x"))
    output = "pytest output" + REPORT_MARKER + base64.b64encode(xml.encode()).decode() + "\n"
    assert extract_junit(output, False) == ("pytest output", xml)
    assert extract_junit(output, True)[1] is None
    assert extract_junit("pytest" + REPORT_MARKER + "bad!\n", False)[1] is None
    assert parse_junit(xml)[0].node_id == "test_notes.py::test_x"
