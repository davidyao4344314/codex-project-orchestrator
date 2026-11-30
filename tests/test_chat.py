from typer.testing import CliRunner

from codex_orchestrator.cli import app


def test_chat_saves_goal_and_resumes_without_model(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    directory = tmp_path / "plans"
    args = ["chat", str(project), "--directory", str(directory)]
    runner = CliRunner()
    first = runner.invoke(app, args, input="Build notes\nusage\n:save\n")
    assert first.exit_code == 0, first.output
    assert "Build notes" in first.output
    assert "Cycle usage" in first.output
    second = runner.invoke(app, args, input="status\n:save\n")
    assert second.exit_code == 0, second.output
    assert "Build notes" in second.output
    assert "intake" in second.output
