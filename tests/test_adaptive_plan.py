import pytest

from codex_orchestrator import adaptive_plan, design, interactive
from codex_orchestrator.adaptive_router import RoutedScope
from codex_orchestrator.session import PlanningSession


def no_model(*args, **kwargs):
    pytest.fail("Unexpected planning model call")


def test_simple_scope_uses_one_local_assignment(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(interactive, "ensure_codex", no_model)
    monkeypatch.setattr(design, "generate_design", no_model)
    source = adaptive_plan.create(
        project,
        tmp_path / "plans",
        RoutedScope(
            goal="Implement counter",
            files=["counter.py", "test_counter.py"],
            checks=["python -m pytest -q test_counter.py"],
        ),
    )
    state, path = adaptive_plan.prepare(source)
    assert state.phase == "review" and len(state.revisions) == 1
    (task,) = state.revisions[-1].design.tasks
    assert task.owned_paths == ["counter.py", "test_counter.py"]
    assert state.revisions[-1].elapsed_seconds == 0
    design.approve_design(state, path)
    assert PlanningSession.load(source).phase == "approved"
    assert adaptive_plan.prepare(source)[0].phase == "approved"


def test_unbounded_scope_selects_compact_sol(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    source = adaptive_plan.create(project, tmp_path / "plans", RoutedScope(goal="Build a counter"))
    state = PlanningSession.load(source)
    assert state.phase == "planning"
    assert state.planning_route == "compact"
    assert state.planning_model == state.model_policy.standard


def test_expanded_file_ownership_blocks_approval(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    source = adaptive_plan.create(
        project,
        tmp_path / "plans",
        RoutedScope(
            goal="Implement counter",
            files=["counter.py"],
            checks=["Run counter test"],
        ),
    )
    state, path = adaptive_plan.prepare(source)
    state.revisions[-1].design.tasks[0].owned_paths.append("extra.py")
    state.save(path)
    with pytest.raises(ValueError, match="expands"):
        design.approve_design(state, path)


def test_v2_cli_prepares_direct_and_displays_handoffs(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from codex_orchestrator.cli import app

    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(interactive, "ensure_codex", no_model)
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "v2",
            "new",
            str(project),
            "--directory",
            str(tmp_path / "plans"),
            "--goal",
            "Build counter",
            "--file",
            "counter.py",
            "--check",
            "Counter works",
        ],
    )
    assert result.exit_code == 0, result.output
    source = next(p for p in (tmp_path / "plans").glob("session-*.json") if p.name.count(".") == 1)
    result = runner.invoke(app, ["v2", "plan", str(source)], input="y\n")
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["v2", "status", str(source)])
    assert result.exit_code == 0 and "counter.py" in result.output


def test_medium_combined_plan_has_one_planning_call(
    approved_session, technical_payload, monkeypatch
):
    from test_persistent_planning import fake_cli

    _, prior = approved_session
    project = approved_session[0].parent / "medium"
    project.mkdir()
    source = adaptive_plan.create(
        project,
        project.parent / "plans",
        RoutedScope(
            goal=prior.brief.goal,
            requirements=prior.brief.requirements,
        ),
    )
    calls = fake_cli(
        monkeypatch, [{"question": None, "standard_reason": None, "design": technical_payload}]
    )
    monkeypatch.setattr(interactive, "ensure_codex", lambda: None)
    state, path = adaptive_plan.prepare(source)
    assert state.phase == "review" and len(calls) == 1
    design.approve_design(state, path)
    assert PlanningSession.load(source).phase == "approved" and len(calls) == 1


def test_complex_route_has_one_architect_call(approved_session, technical_payload, monkeypatch):
    from test_persistent_planning import fake_cli
    from typer.testing import CliRunner

    from codex_orchestrator.cli import app

    _, prior = approved_session
    project = approved_session[0].parent / "complex"
    project.mkdir()
    source = adaptive_plan.create(
        project,
        project.parent / "plans",
        RoutedScope(
            goal=prior.brief.goal,
            requirements=prior.brief.requirements,
            requested="complex",
        ),
    )
    calls = fake_cli(
        monkeypatch,
        [{"question": None, "requires_requirement_change": False, "design": technical_payload}],
    )
    monkeypatch.setattr(design, "ensure_codex", lambda: None)
    result = CliRunner().invoke(app, ["v2", "plan", str(source)], input="approve\n")
    assert result.exit_code == 0, result.output
    assert len(calls) == 1 and PlanningSession.load(source).phase == "approved"
