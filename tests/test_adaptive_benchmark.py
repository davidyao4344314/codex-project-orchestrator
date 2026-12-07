import json
import sys

import pytest
from test_worker_execution import FAKE_CODEX
from typer.testing import CliRunner

from codex_orchestrator import adaptive_plan, execution, git_service, review_agent, review_store
from codex_orchestrator.adaptive_benchmark import benchmark
from codex_orchestrator.adaptive_router import RoutedScope
from codex_orchestrator.cli import app


@pytest.mark.parametrize("testing", ["worker-evidence", "testbridge"])
def test_v2_direct_delivery_and_benchmark_without_live_models(tmp_path, monkeypatch, testing):
    project = tmp_path / "project"
    project.mkdir()
    git_service.git(project, "init", "-b", "main")
    git_service.git(project, "config", "user.name", "Benchmark")
    git_service.git(project, "config", "user.email", "benchmark@example.invalid")
    git_service.git(project, "commit", "--allow-empty", "-m", "Initialize test benchmark")
    source = adaptive_plan.create(
        project,
        tmp_path / "plans",
        RoutedScope(
            goal="Add a counter",
            files=["counter.py"],
            checks=["Check counter"],
            testing=testing,
        ),
    )
    state, path = adaptive_plan.prepare(source)
    from codex_orchestrator.design import approve_design

    approve_design(state, path)
    if testing == "testbridge":
        from test_testbridge_integration import fake_runner

        from codex_orchestrator import testbridge_adapter
        from testbridge import history

        test_calls = []
        monkeypatch.setattr(
            history, "execute_snapshot", fake_runner(passes=[True], calls=test_calls)
        )
        testbridge_adapter.configure(
            path, "S1", "sha256:" + "0" * 64, {"G1": "counter.py::test_counter"}, 30, "required"
        )
    fake = tmp_path / "fake_worker.py"
    fake.write_text(FAKE_CODEX.replace("mode = MODE", "mode = 'completed'"))
    spawn = execution.subprocess.Popen
    calls = []

    def start(command, **kwargs):
        if command[0] == "fake-codex":
            calls.append("worker")
            return spawn([sys.executable, str(fake), *command[1:]], **kwargs)
        return spawn(command, **kwargs)

    def review(*args, **kwargs):
        calls.append("review")
        return review_store.ReviewDecision(
            decision="approved", summary="Fixture review", findings=[], additional_human_checks=[]
        )

    monkeypatch.setattr(execution, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(execution.subprocess, "Popen", start)
    monkeypatch.setattr(review_agent, "codex_response", review)
    runner = CliRunner()
    result = runner.invoke(app, ["v2", "deliver", str(source)], input="Tested fixture\ny\n")
    assert result.exit_code == 0, result.output
    if testing == "testbridge":
        assert "Run independent checks for the current candidate" in result.output
        assert calls == ["worker"]
        assert test_calls == []
        assert not git_service.publication_path(path).exists()
        result = runner.invoke(app, ["cycle", "testbridge", str(source), "--stage", "S1", "--run"])
        assert result.exit_code == 0, result.output
        assert calls == ["worker"]
        result = runner.invoke(app, ["v2", "deliver", str(source)], input="Tested fixture\ny\n")
        assert result.exit_code == 0, result.output
    assert calls == ["worker", "review"] and git_service.publication_path(path).exists()
    if testing == "testbridge":
        assert len(test_calls) == 1
    result = runner.invoke(app, ["v2", "deliver", str(source)], input="y\n")
    assert result.exit_code == 0, result.output
    assert (project / "counter.py").exists()
    assert calls == ["worker", "review"]
    result = runner.invoke(app, ["v2", "deliver", str(source)], input="Implemented counter\n")
    assert result.exit_code == 0, result.output

    log = tmp_path / "direct.jsonl"
    log.write_text(
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 20,
                },
            }
        )
    )
    metric = benchmark(source, direct_log=log)
    assert metric["route"] == "simple" and metric["direct"]["token_totals"]["total_tokens"] == 120
    assert metric["same_workload_attested"] is False and "goal" not in metric["v2"]
    assert metric["v2"]["cycle_completed"]
    next_source = adaptive_plan.start_next(
        source,
        RoutedScope(
            goal="Change counter",
            files=["counter.py"],
            checks=["Check output"],
            testing="worker-evidence",
        ),
    )
    next_state, _ = adaptive_plan.prepare(next_source)
    assert next_state.phase == "review" and calls == ["worker", "review"]


def test_acceptance_reports_require_same_tree_suite_and_test_count(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    source = adaptive_plan.create(project, tmp_path / "plans", RoutedScope(goal="Build a counter"))
    raw = {
        "starting_tree": "a" * 40,
        "suite_sha256": "b" * 64,
        "passed": 1,
        "failed": 0,
        "skipped": 0,
        "wall_seconds": 3,
        "interventions": 0,
    }
    file = tmp_path / "acceptance.json"
    file.write_text(json.dumps({"v2": raw, "direct": {**raw, "suite_sha256": "c" * 64}}))
    assert not benchmark(source, acceptance_file=file, same_workload=True)["acceptance_comparable"]
    file.write_text(json.dumps({"v2": raw, "direct": raw}))
    assert benchmark(source, acceptance_file=file, same_workload=True)["acceptance_comparable"]
