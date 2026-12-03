import json
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from codex_orchestrator import cycle_manager, session_manager, token_budget
from codex_orchestrator.cli import app
from codex_orchestrator.cycle_store import ArchivedDelivery, find_history
from codex_orchestrator.usage_report import usage_report


def record(path, project, role, raw, *, persistent=True, task_id=None, stage_id=None):
    turn = session_manager.begin_turn(
        path,
        project,
        role,
        "requested-model",
        "test-boundary",
        persistent=persistent,
        task_id=task_id,
        stage_id=stage_id,
    )
    turn.prepare("test prompt")
    turn.events.observe(
        {
            "type": "thread.started",
            "thread_id": turn.resume_id or str(uuid4()),
        }
    )
    event = {"type": "item.completed", "item": {"type": "command_execution", "id": "c1"}}
    turn.events.observe(event)
    turn.events.observe(event)  # Duplicate event IDs must not inflate the count.
    turn.events.observe({"type": "turn.completed", "usage": raw})
    turn.finish("completed")
    return turn


def test_usage_report_aggregates_current_and_archived_deliveries_without_inference(
    approved_session, monkeypatch
):
    source, state = approved_session
    project = source.parent
    cycle_manager.register(source)
    token_budget.configure(source, 1_000)
    first = record(
        source,
        project,
        "requirements",
        {"input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 20},
    )
    second = record(source, project, "requirements", {"input_tokens": 70, "output_tokens": 10})
    assert second.resume_id == first.events.thread
    new = source.with_name("correction.json")
    state.save(new, new=True)
    history_path, history = find_history(source)
    history.cycles[0].archived_deliveries.append(
        ArchivedDelivery(
            session_name=source.name,
            design_digest="test",
            merged_stages={},
        )
    )
    history.cycles[0].session_name = new.name
    history.save(history_path)
    new_design = new.with_suffix(".design.json")
    record(
        new_design,
        project,
        "worker:dev:backend:write",
        {"input_tokens": 200, "cached_input_tokens": 100, "output_tokens": 50},
        task_id="backend",
        stage_id="core",
    )
    record(new_design, project, "reviewer", {}, persistent=False, stage_id="core")
    report = usage_report(source, details=True)
    assert report["cycle"] == 1 and report["current_session"] == str(new)
    assert token_budget.status(new)["observed_tokens"] == 450
    assert token_budget.status(new)["limit"] == 1_000
    assert report["total"]["attempts"] == 4
    assert report["total"]["resume_attempts"] == 1
    assert report["total"]["token_totals"]["input_tokens"] == 370
    assert report["total"]["token_totals"]["cached_input_tokens"] == 160
    assert report["by_task"]["backend"]["token_totals"]["uncached_input_tokens"] == 100
    assert report["by_role"]["reviewer"]["token_totals"]["uncached_input_tokens"] is None
    assert report["total"]["token_totals"]["output_tokens"] == 80
    assert report["total"]["token_totals"]["total_tokens"] == 450
    assert report["total"]["token_coverage_turns"]["total_tokens"] == 3
    assert report["total"]["token_coverage_turns"]["cached_input_tokens"] == 2
    assert report["total"]["observed_tool_calls"] == 4
    assert report["total"]["observed_commands"] == 4
    assert report["total"]["tool_event_coverage_turns"] == 4
    assert report["by_role"]["reviewer"]["token_totals"]["input_tokens"] is None
    assert report["by_task"]["backend"]["token_totals"]["input_tokens"] == 200
    assert len(report["turns"]) == 4
    monkeypatch.setattr(
        "codex_orchestrator.codex.find_codex",
        lambda: (_ for _ in ()).throw(AssertionError("Unexpected Codex call")),
    )
    runner = CliRunner()
    result = runner.invoke(app, ["cycle", "usage", str(source), "--details"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["attempts"] == 4
    result = runner.invoke(app, ["cycle", "usage", str(source), "--summary"])
    assert result.exit_code == 0, result.output
    assert "TOTAL" in result.output and "450" in result.output and "3/4" in result.output
    result = runner.invoke(app, ["cycle", "sessions", str(source)])
    assert result.exit_code == 0, result.output
    bindings = json.loads(result.output)["sessions"]
    assert {b["role"] for b in bindings} == {"requirements", "worker:dev:backend:write"}
    assert next(b for b in bindings if b["role"] == "requirements")["current_delivery"] is False
    result = runner.invoke(app, ["cycle", "analyze", str(source), "--baseline-tokens", "600"])
    assert result.exit_code == 0, result.output
    analysis = json.loads(result.output)
    assert analysis["tasks_by_tokens"][0]["name"] == "backend"
    assert analysis["tasks_by_tokens"][0]["tokens"] == 250
    assert analysis["baseline_comparison"]["tokens"]["difference"] is None


def test_cycle_budget_blocks_new_turns_and_includes_partial_usage(approved_session, caplog):
    source, _ = approved_session
    cycle_manager.register(source)
    project = source.parent
    design = source.with_suffix(".design.json")
    token_budget.configure(source, 100)
    record(source, project, "requirements", {"input_tokens": 80})
    assert token_budget.status(design)["warning"]
    assert token_budget.status(design)["coverage"] == 0
    assert "lower bound" in token_budget.describe(token_budget.status(design))
    record(design, project, "worker", {"input_tokens": 15, "output_tokens": 10})
    assert "approaching limit" in caplog.text
    assert token_budget.status(source)["observed_tokens"] == 105
    assert token_budget.status(source)["exhausted"]
    receipts = session_manager.read_turns(design)
    with pytest.raises(ValueError, match="No new Codex turn started"):
        session_manager.begin_turn(design, project, "worker", None, "boundary")
    assert session_manager.read_turns(design) == receipts
    token_budget.configure(source, 200)
    record(design, project, "worker", {"input_tokens": 1, "output_tokens": 1})
    token_budget.configure(source, 0)
    assert token_budget.status(source) is None


def test_analyzer_compares_only_complete_token_usage(approved_session):
    from codex_orchestrator.workflow_analysis import analyze

    source, _ = approved_session
    record(source, source.parent, "intake", {"input_tokens": 20, "output_tokens": 10}, task_id="a")
    record(source, source.parent, "intake", {"input_tokens": 10, "output_tokens": 10}, task_id="a")
    report = analyze(usage_report(source), baseline_tokens=80)
    assert report["repeated_tasks"] == {"a": 2}
    assert report["baseline_comparison"]["tokens"]["difference"] == -30


def test_allocate_half_of_remaining_allowance(approved_session):
    source, _ = approved_session
    cycle_manager.register(source)
    record(source, source.parent, "requirements", {"input_tokens": 100, "output_tokens": 20})
    result = CliRunner().invoke(app, ["cycle", "budget", str(source), "--remaining-tokens", "1000"])
    assert result.exit_code == 0, result.output
    state = token_budget.status(source)
    assert state["limit"] == 620
    assert state["remaining_observed"] == 500
