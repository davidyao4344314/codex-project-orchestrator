from types import SimpleNamespace

from test_git_service import accepted as accepted
from test_stage_branch_services import project as project
from typer.testing import CliRunner

from codex_orchestrator.cli import app


def test_chat_saves_goal_and_resumes_without_model(tmp_path, monkeypatch):
    from codex_orchestrator import chat

    def unexpected_model(*args):
        raise AssertionError(f"Unexpected model request: {args}")

    monkeypatch.setattr(chat, "interpret", unexpected_model)
    project = tmp_path / "project"
    project.mkdir()
    directory = tmp_path / "plans"
    args = ["chat", str(project), "--directory", str(directory)]
    runner = CliRunner()
    first = runner.invoke(app, args, input="Build notes\nusage\n:save\n")
    assert first.exit_code == 0, first.output
    assert "Build notes" in first.output
    assert "Cycle usage" in first.output
    second = runner.invoke(app, args, input="status\nboard\n:save\n")
    assert second.exit_code == 0, second.output
    assert "Build notes" in second.output
    assert "intake" in second.output
    assert "appears after plan approval" in second.output


def test_chat_dispatches_one_worker_without_waiting(monkeypatch, tmp_path):
    from codex_orchestrator import chat

    monkeypatch.setattr(
        chat.coordinator, "stage_schedule", lambda *_: SimpleNamespace(status="ready")
    )
    calls = []

    def start(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(task_id="notes", agent_id="backend")

    monkeypatch.setattr(chat.coordinator, "run_next", start)
    assert chat.advance_one(tmp_path, "core", tmp_path) is None
    assert len(calls) == 1


def test_resume_command_retries_interrupted_assignment_without_model_router(monkeypatch, tmp_path):
    from codex_orchestrator import chat

    root = tmp_path / "project"
    root.mkdir()
    calls = []
    monkeypatch.setattr(
        chat.recovery,
        "inspect_project",
        lambda *_: SimpleNamespace(
            status="retry_pending",
            next_action="Usage limit reached",
            task_id=None,
        ),
    )
    monkeypatch.setattr(
        chat, "continue_cycle", lambda source, timeout, *, retry: calls.append(retry)
    )

    def unexpected(*args):
        raise AssertionError("Resume must not invoke the model router")

    monkeypatch.setattr(chat, "interpret", unexpected)
    result = CliRunner().invoke(
        app,
        ["chat", str(root), "--directory", str(tmp_path / "plans")],
        input="Build notes\nresume\n:save\n",
    )
    assert result.exit_code == 0, result.output
    assert calls == [True]


def test_chat_proposal_requires_confirmation(monkeypatch, tmp_path):
    from codex_orchestrator import chat

    project = tmp_path / "project"
    project.mkdir()
    calls = []
    monkeypatch.setattr(
        chat,
        "interpret",
        lambda *_: chat.OrganizerProposal(action="continue", reply="Ready to plan."),
    )
    monkeypatch.setattr(chat, "continue_cycle", lambda *_args, **_kwargs: calls.append(True))
    result = CliRunner().invoke(
        app,
        ["chat", str(project), "--directory", str(tmp_path / "plans")],
        input="Build notes\nLet's work on this\nn\n:save\n",
    )
    assert result.exit_code == 0, result.output
    assert not calls


def test_chat_delivery_requires_commit_approval(project):
    from pathlib import Path

    from codex_orchestrator import cycle_manager, git_service
    from codex_orchestrator.design_models import DesignSession

    root, path = project
    source = Path(DesignSession.load(path).source_file)
    cycle_manager.register(source)
    git_service.git(root, "remote", "remove", "origin")
    result = CliRunner().invoke(
        app,
        ["chat", str(root), "--directory", str(source.parent)],
        input="continue\nTested counter\nn\n:save\n",
    )
    assert result.exit_code == 0, result.output
    assert not git_service.publication_path(path).exists()
