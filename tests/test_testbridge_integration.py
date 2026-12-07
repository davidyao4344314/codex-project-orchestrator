import os
from pathlib import Path

import pytest
from test_git_service import accepted as accepted
from test_stage_branch_services import project as project
from typer.testing import CliRunner

from codex_orchestrator import cycle_manager, git_service, stage_branches, testbridge_adapter
from codex_orchestrator.cli import app
from codex_orchestrator.design_models import DesignSession
from testbridge import history
from testbridge.runner import ExecutionResult

IMAGE = "sha256:" + "a" * 64
NODE = "counter.py::test_counter"


def fake_runner(*, passes, calls):
    def execute(snapshot, digest, image, selectors, timeout, *, run_id):
        calls.append(run_id)
        assert (snapshot / "counter.py").exists()
        detail = "" if passes[0] else '<failure message="counter mismatch">trace</failure>'
        return ExecutionResult(
            run_id=run_id,
            snapshot_digest=digest,
            image_id=image,
            status="exited",
            exit_code=0 if passes[0] else 1,
            duration_ms=10,
            selectors=selectors,
            junit_xml=(
                '<testsuite><testcase file="counter.py" name="test_counter">'
                + detail
                + "</testcase></testsuite>"
            ),
        )

    return execute


def test_required_gate_blocks_failed_report_and_reuses_receipt(project, monkeypatch):
    root, path = project
    source = Path(DesignSession.load(path).source_file)
    cycle_manager.register(source)
    git_service.git(root, "remote", "remove", "origin")
    calls = []
    passes = [False]
    monkeypatch.setattr(history, "execute_snapshot", fake_runner(passes=passes, calls=calls))
    runner = CliRunner()
    configured = runner.invoke(
        app,
        [
            "cycle",
            "testbridge",
            str(source),
            "--stage",
            "core",
            "--image",
            IMAGE,
            "--check",
            f"G1={NODE}",
            "--required",
        ],
    )
    assert configured.exit_code == 0, configured.output
    result = runner.invoke(app, ["cycle", "feature", str(source), "--stage", "core"])
    assert result.exit_code == 0, result.output
    assert "Run independent checks for the current candidate" in result.output
    assert "--stage core --run" in result.output
    assert calls == []
    assert not git_service.publication_path(path).exists()
    result = runner.invoke(app, ["cycle", "testbridge", str(source), "--stage", "core", "--run"])
    assert result.exit_code != 0
    assert "verification did not pass (failed)" in result.output
    result = runner.invoke(app, ["cycle", "feature", str(source), "--stage", "core"])
    assert result.exit_code == 0, result.output
    assert "Required independent checks failed" in result.output
    assert not git_service.publication_path(path).exists()
    state = DesignSession.load(path)
    with pytest.raises(ValueError, match="did not pass"):
        testbridge_adapter.require_pass(state, path, "core")
    assert testbridge_adapter.run_stage(path, "core").status == "failed"
    assert len(calls) == 1
    passes[0] = True
    assert testbridge_adapter.run_stage(path, "core", rerun=True).status == "passed"
    assert testbridge_adapter.require_pass(state, path, "core")
    assert len(calls) == 2
    original = (root / "counter.py").read_bytes()
    (root / "counter.py").write_text("print(999)\n")
    with pytest.raises(ValueError, match="stale"):
        testbridge_adapter.require_pass(state, path, "core")
    result = runner.invoke(app, ["cycle", "feature", str(source), "--stage", "core"])
    assert result.exit_code == 0, result.output
    assert "Run independent checks for the current candidate" in result.output
    assert len(calls) == 2
    (root / "counter.py").write_bytes(original)
    result = runner.invoke(
        app,
        ["chat", str(root), "--directory", str(source.parent)],
        input="continue\nTested counter\ny\n:save\n",
    )
    assert result.exit_code == 0, result.output
    assert "Independent TestBridge report" in result.output
    assert git_service.publication_path(path).exists(), result.output
    assert len(calls) == 2
    with pytest.raises(ValueError, match="frozen"):
        testbridge_adapter.run_stage(path, "core", rerun=True)
    stage_branches.merge_local(path, "core")
    stage_branches.prepare(path, "delivery")
    # Later stages may evolve the tree, while the ancestor receipt stays immutable.
    (root / "counter.py").write_text("print(123)\n")
    assert testbridge_adapter.require_saved_pass(state, path, "core")


def test_required_policy_missing_report_blocks_gate(accepted):
    root, path = accepted
    state = DesignSession.load(path)
    testbridge_adapter.configure(path, "core", IMAGE, {"G1": NODE}, 60, "required")
    with pytest.raises(ValueError, match="missing"):
        testbridge_adapter.require_pass(state, path, "core")
    with pytest.raises(ValueError, match="missing"):
        git_service.preview(path, "core")


def test_informational_policy_does_not_require_pass(accepted):
    _, path = accepted
    state = DesignSession.load(path)
    testbridge_adapter.configure(path, "core", IMAGE, {"G1": NODE}, 60, "informational")
    assert testbridge_adapter.require_pass(state, path, "core") is None


@pytest.mark.skipif(
    not os.environ.get("TESTBRIDGE_LIVE_IMAGE"), reason="explicit local Docker acceptance test"
)
def test_live_independent_stage_report(accepted):
    root, path = accepted
    test = root / "test_acceptance.py"
    test.write_text(
        "import runpy\n\n"
        "def test_counter(capsys):\n"
        "    runpy.run_path('counter.py')\n"
        "    assert capsys.readouterr().out.strip() == '5'\n"
    )
    git_service.git(root, "add", "test_acceptance.py")
    testbridge_adapter.configure(
        path,
        "core",
        os.environ["TESTBRIDGE_LIVE_IMAGE"],
        {"G1": "test_acceptance.py::test_counter"},
        30,
        "required",
    )
    result = testbridge_adapter.run_stage(path, "core")
    assert result.status == "passed", result.execution.output
    assert testbridge_adapter.require_pass(DesignSession.load(path), path, "core")
