import json
import subprocess

import pytest

from testbridge import history
from testbridge.cli import main
from testbridge.parser import normalize
from testbridge.regression import compare
from testbridge.runner import ExecutionResult

IMAGE = "sha256:" + "a" * 64
NODE = "test_app.py::test_app"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
    (root / "test_app.py").write_text("def test_app():\n    assert True\n")
    subprocess.run(["git", "-C", str(root), "add", "test_app.py"], check=True, capture_output=True)
    return root


def fake_execution(snapshot, digest, image, selectors, timeout, *, run_id):
    failed = "False" in (snapshot / "test_app.py").read_text()
    detail = '<failure message="assertion">traceback</failure>' if failed else ""
    xml = (
        '<testsuite><testcase name="test_app" file="test_app.py" classname="test_app">'
        + detail
        + "</testcase></testsuite>"
    )
    return ExecutionResult(
        run_id=run_id,
        snapshot_digest=digest,
        image_id=image,
        status="exited",
        exit_code=int(failed),
        duration_ms=10,
        selectors=selectors,
        junit_xml=xml,
    )


def test_history_replay_and_regression(project, tmp_path, monkeypatch, capsys):
    db = tmp_path / "history.sqlite3"
    calls = []

    def execute(*args, **kwargs):
        calls.append(kwargs["run_id"])
        return fake_execution(*args, **kwargs)

    monkeypatch.setattr(history, "execute_snapshot", execute)
    first = history.run(db, project, IMAGE, [NODE], 10, {}, request_id="first")
    replay = history.run(db, project, IMAGE, [NODE], 10, {}, request_id="first")
    assert first == replay and len(calls) == 1
    (project / "test_app.py").write_text("def test_app():\n    assert False\n")
    with pytest.raises(ValueError, match="different execution inputs"):
        history.run(db, project, IMAGE, [NODE], 10, {}, request_id="first")
    second = history.run(
        db,
        project,
        IMAGE,
        [NODE],
        10,
        {},
        request_id="second",
        previous_run_id=first.execution.run_id,
    )
    assert second.status == "failed"
    assert second.execution.snapshot_digest != first.execution.snapshot_digest
    assert len(calls) == 2
    saved = history.report(db, second.execution.run_id)
    assert saved["previous_run_id"] == first.execution.run_id
    assert len(history.list_runs(db, project)) == 2
    assert main(["report", second.execution.run_id, "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["report"]["status"] == "failed"
    assert main(["compare", first.execution.run_id, second.execution.run_id, "--db", str(db)]) == 0
    comparison = json.loads(capsys.readouterr().out)
    assert comparison["regressions"] == [{"node_id": NODE, "before": "passed", "after": "failed"}]
    assert compare(second, first)["fixed"][0]["node_id"] == NODE


def test_running_request_blocks_duplicate_and_interruption_is_recorded(
    project, tmp_path, monkeypatch
):
    db = tmp_path / "history.sqlite3"

    def interrupted(*args, **kwargs):
        with pytest.raises(ValueError, match="no completed report"):
            history.run(db, project, IMAGE, [NODE], 10, {}, request_id="interrupted")
        raise KeyboardInterrupt

    monkeypatch.setattr(history, "execute_snapshot", interrupted)
    with pytest.raises(KeyboardInterrupt):
        history.run(db, project, IMAGE, [NODE], 10, {}, request_id="interrupted")
    row = history.list_runs(db)[0]
    assert row["status"] == "interrupted"
    assert history.report(db, row["run_id"])["report"] is None


def test_changed_selection_or_image_does_not_claim_missing_test_fixed():
    old = normalize(
        ExecutionResult(
            run_id="old",
            snapshot_digest="old",
            image_id=IMAGE,
            status="exited",
            exit_code=1,
            duration_ms=1,
            selectors=[NODE],
            junit_xml=(
                '<testsuite><testcase file="test_app.py" name="test_app">'
                "<failure/></testcase></testsuite>"
            ),
        )
    )
    new = normalize(
        ExecutionResult(
            run_id="new",
            snapshot_digest="new",
            image_id="sha256:" + "b" * 64,
            status="exited",
            exit_code=0,
            duration_ms=1,
            selectors=["test_other.py::test_other"],
            junit_xml='<testsuite><testcase file="test_other.py" name="test_other"/></testsuite>',
        )
    )
    result = compare(old, new)
    assert not result["comparable"]
    assert result["not_observed"] == [NODE]
    assert result["selectors_removed"] == [NODE]
    assert not result["fixed"] and not result["regressions"]
