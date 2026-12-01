import subprocess
import sys
import time

from test_worker_execution import FAKE_CODEX
from typer.testing import CliRunner

from codex_orchestrator import chat, cycle_manager, design, execution, git_service, review_agent
from codex_orchestrator.cli import app
from codex_orchestrator.design_models import DesignRevision, TechnicalDesign
from codex_orchestrator.review_store import ReviewDecision
from codex_orchestrator.run_store import runs


def test_board_through_approval_question_retry_and_delivery(
    approved_session, technical_payload, tmp_path, monkeypatch
):
    source, session = approved_session
    project = tmp_path / "counter-project"
    project.mkdir()
    session.project = str(project)
    session.save(source)
    git = git_service.git
    git(project, "init", "-b", "main")
    git(project, "config", "user.name", "Test")
    git(project, "config", "user.email", "test@example.invalid")
    git(project, "commit", "--allow-empty", "-m", "Initial project")
    remote = tmp_path / "remote.git"
    git(project, "init", "--bare", str(remote))
    git(project, "remote", "add", "origin", str(remote))
    monkeypatch.setattr(git_service, "validate_remote", lambda value: value)
    cycle_manager.register(source)
    state, path = design.prepare_design(
        source, None, architect_model=None, agent_model=None, combined_approval=True
    )
    state.revisions = [
        DesignRevision(
            design=TechnicalDesign.model_validate(technical_payload),
            elapsed_seconds=0,
            agent_models={"developer": "test-model"},
        )
    ]
    state.phase = "review"
    state.save(path)

    release = tmp_path / "release-worker"
    worker_script = tmp_path / "fake_worker.py"
    worker_script.write_text(
        FAKE_CODEX.replace(
            "mode = MODE",
            f"mode = 'blocked'\nimport time\n"
            f"deadline = time.monotonic() + 15\n"
            f"while not pathlib.Path({str(release)!r}).exists() and time.monotonic() < deadline:\n"
            "    time.sleep(0.02)",
        )
    )
    real_popen = subprocess.Popen
    launches = []

    def spawn(command, **kwargs):
        if command[0] == "test-codex":
            launches.append(command)
            command = [sys.executable, str(worker_script), *command[1:]]
        return real_popen(command, **kwargs)

    def unexpected_model(*_args, **_kwargs):
        raise AssertionError("Board commands must never request inference.")

    review_calls = []

    def approve_review(*_args, **_kwargs):
        review_calls.append(True)
        return ReviewDecision(
            decision="approved", summary="Reviewed", findings=[], additional_human_checks=[]
        )

    monkeypatch.setattr(chat, "interpret", unexpected_model)
    monkeypatch.setattr(design, "codex_response", unexpected_model)
    monkeypatch.setattr(review_agent, "codex_response", approve_review)
    monkeypatch.setattr(execution, "find_codex", lambda: "test-codex")
    monkeypatch.setattr(execution.subprocess, "Popen", spawn)

    def wait_for_worker(*_):
        release.touch()
        deadline = time.monotonic() + 10
        while execution.is_busy(project) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not execution.is_busy(project), "Fake worker did not finish."

    inputs = iter(["board", "board"])

    def check_while_running(*args):
        assert execution.is_busy(project)
        if (command := next(inputs, None)) is not None:
            return command
        wait_for_worker(*args)
        return None

    monkeypatch.setattr(chat, "active_input", check_while_running)
    runner = CliRunner()
    args = ["chat", str(project), "--directory", str(source.parent)]
    started = runner.invoke(app, args, input="continue\napprove\n:save\n")
    assert started.exit_code == 0, started.output
    assert started.output.count("Agent board · approved design revision 1") == 3
    assert "implement · Python developer · running" in started.output
    assert "implement needs input — Missing runtime" in started.output
    (first,) = runs(path)
    assert first.status == "blocked"
    assert len(launches) == 1 and not review_calls

    worker_script.write_text(FAKE_CODEX.replace("mode = MODE", "mode = 'completed'"))
    monkeypatch.setattr(chat, "active_input", wait_for_worker)
    resumed = runner.invoke(
        app,
        args,
        input=(
            "history implement\n"
            f"output implement {first.id}\n"
            "answer implement Use the existing Python runtime\n"
            "retry\nTested the counter\ny\n:save\n"
        ),
    )
    assert resumed.exit_code == 0, resumed.output
    assert "Saved attempts for 'implement'" in resumed.output
    assert "Blocker · Missing runtime" in resumed.output
    assert "Saved feedback for implement" in resumed.output
    assert resumed.output.count("Approve feature, commit and push?") == 1
    assert "Pushed" in resumed.output
    old, new = runs(path)
    assert old.id == first.id and new.status == "completed" and new.verified
    assert len(launches) == 2 and len(review_calls) == 1
    publication = git_service.GitPublication.load(git_service.publication_path(path))
    assert publication.pushed
    assert git(remote, "rev-parse", f"refs/heads/{publication.branch}") == publication.commit

    opened_threads = []
    monkeypatch.setattr(execution, "open_chat", opened_threads.append)
    inspected = runner.invoke(
        app,
        args,
        input=(
            f"board\nhistory implement\ncontext implement {first.id}\ncontext implement\n"
            f"chat implement {first.id}\nchat implement\n:save\n"
        ),
    )
    assert inspected.exit_code == 0, inspected.output
    assert inspected.output.count("Saved worker prompt") == 2
    assert inspected.output.index(f"run {old.id} · blocked") < inspected.output.index(
        f"run {new.id} · completed"
    )
    assert "Use the existing Python runtime" in inspected.output
    assert old.thread_id and new.thread_id
    assert opened_threads == [old.thread_id, new.thread_id]
    assert "Approve" not in inspected.output
    assert len(launches) == 2 and len(review_calls) == 1
