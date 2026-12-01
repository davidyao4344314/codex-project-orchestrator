from typer.testing import CliRunner

from codex_orchestrator.codex import exec_command
from codex_orchestrator.design_models import TechnicalDesign
from codex_orchestrator.interactive import create_session
from codex_orchestrator.model_allocation import automatic_models
from codex_orchestrator.reasoning_policy import effort_for
from codex_orchestrator.session import default_model_policy


def test_new_session_and_implementation_defaults(tmp_path, technical_payload):
    session = create_session(tmp_path, "Demo", "Build a counter", tmp_path / "session.json")
    assert session.intake_model == "gpt-6.2-sol"
    assert session.planning_model == "gpt-6.2-astra"
    design = TechnicalDesign.model_validate(technical_payload)
    design.tasks[0].difficulty = "complex"
    _, tasks, _ = automatic_models(design, default_model_policy())
    assert tasks[design.tasks[0].id] == "gpt-6.2-sol"
    explicit = create_session(
        tmp_path, "Demo", "Build a counter", tmp_path / "explicit.json", intake_model="custom"
    )
    assert explicit.intake_model == "custom"
    assert explicit.planning_model == "gpt-6.2-astra"
    assert explicit.model_policy.responsibility_defaults


def test_effort_by_role_and_resume_command(tmp_path):
    sol = "gpt-6.2-sol"
    astra = "gpt-6.2-astra"
    assert effort_for("requirements", sol) == "low"
    assert effort_for("architect", astra) == "medium"
    assert effort_for("architect", astra, complex_task=True) == "high"
    assert effort_for("implementation", sol) == "medium"
    assert effort_for("implementation", sol, complex_task=True) == "high"
    assert effort_for("reviewer", sol) == "high"
    assert effort_for("whole-codebase-review", sol) == "ultra"
    assert effort_for("implementation", "custom") is None
    command = exec_command(
        "codex",
        tmp_path,
        sandbox="read-only",
        model=astra,
        effort="medium",
        resume_id="12345678-1234-1234-1234-123456789abc",
    )
    assert command[command.index("-c") + 1] == 'model_reasoning_effort="medium"'
    assert command[-3] == "resume"


def test_explicit_codebase_review_uses_sol_ultra_without_delivery(tmp_path, monkeypatch):
    from codex_orchestrator import cli, codex
    from codex_orchestrator.review_store import ReviewDecision

    calls = []

    def review(project, prompt, response_model, **kwargs):
        calls.append(kwargs)
        return ReviewDecision(
            decision="approved", summary="Example", findings=[], additional_human_checks=[]
        )

    monkeypatch.setattr(cli, "ensure_codex", lambda **_: None)
    monkeypatch.setattr(codex, "codex_response", review)
    result = CliRunner().invoke(cli.app, ["review-codebase", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "no delivery approval" in result.output
    assert calls[0]["model"] == "gpt-6.2-sol" and calls[0]["effort"] == "ultra"
    assert not list(tmp_path.iterdir())
